"""Memory subsystem (GlobalMemoryStatusEx + DIMM/channel/ECC/bandwidth) and storage physics probe."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import sys
from typing import Any

from .models import as_list, safe_int, safe_str

_SMBIOS_MEM_TYPE: dict[int, str] = {
    20: "DDR",
    21: "DDR2",
    22: "DDR2 FB-DIMM",
    24: "DDR3",
    26: "DDR4",
    27: "LPDDR",
    28: "LPDDR2",
    29: "LPDDR3",
    30: "LPDDR4",
    34: "DDR5",
    35: "LPDDR5",
}

_DISK_MEDIA_TYPE: dict[int, str] = {
    0: "Unspecified",
    3: "HDD",
    4: "SSD",
    5: "SCM",
}

_DISK_BUS_TYPE: dict[int, str] = {
    0: "Unknown",
    1: "SCSI",
    2: "ATAPI",
    3: "ATA",
    4: "1394",
    5: "SSA",
    6: "FibreChannel",
    7: "USB",
    8: "RAID",
    9: "iSCSI",
    10: "SAS",
    11: "SATA",
    12: "SD",
    13: "MMC",
    14: "Virtual",
    15: "FileBackedVirtual",
    16: "Spaces",
    17: "NVMe",
    18: "SCM",
    19: "UFS",
}

_DISK_HEALTH: dict[int, str] = {
    0: "Healthy",
    1: "Warning",
    2: "Unhealthy",
    5: "Unknown",
}


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


def _win32_memory_status() -> dict[str, Any]:
    if sys.platform != "win32":
        return {}
    stat = _MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
    try:
        kernel32 = ctypes.WinDLL("kernel32")
        ok = kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        if not ok:
            return {}
        gib = 1024**3
        return {
            "total_bytes": int(stat.ullTotalPhys),
            "available_bytes": int(stat.ullAvailPhys),
            "total_gib": round(int(stat.ullTotalPhys) / gib, 2),
            "available_gib": round(int(stat.ullAvailPhys) / gib, 2),
            "used_gib": round((int(stat.ullTotalPhys) - int(stat.ullAvailPhys)) / gib, 2),
            "memory_load_pct": int(stat.dwMemoryLoad),
            "pagefile_total_gib": round(int(stat.ullTotalPageFile) / gib, 2),
            "pagefile_available_gib": round(int(stat.ullAvailPageFile) / gib, 2),
        }
    except OSError:
        return {}


def _linux_memory_status() -> dict[str, Any]:
    mem: dict[str, int] = {}
    try:
        with open("/proc/meminfo", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2:
                    key = parts[0].rstrip(":")
                    val = safe_int(parts[1])
                    if val is not None:
                        mem[key] = val * 1024
    except OSError:
        return {}
    total = mem.get("MemTotal")
    avail = mem.get("MemAvailable", mem.get("MemFree"))
    if not total:
        return {}
    gib = 1024**3
    return {
        "total_bytes": total,
        "available_bytes": avail,
        "total_gib": round(total / gib, 2),
        "available_gib": round(avail / gib, 2) if avail is not None else None,
        "used_gib": round((total - avail) / gib, 2) if avail is not None else None,
        "memory_load_pct": round(((total - avail) / total) * 100, 1) if avail is not None else None,
        "pagefile_total_gib": round(mem.get("SwapTotal", 0) / gib, 2),
        "pagefile_available_gib": round(mem.get("SwapFree", 0) / gib, 2),
    }


def _infer_channel_token(locator: str | None, bank_label: str | None) -> str | None:
    text = f"{locator or ''} {bank_label or ''}"
    m = re.search(r"channel\s*([a-z0-9]+)", text, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    m_node = re.search(r"bank\s*([a-z0-9]+)", text, re.IGNORECASE)
    if m_node:
        return m_node.group(1).upper()
    return None


def probe_memory(cim_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect RAM capacity, availability, DIMM layout, DDR generation, ECC, channels, and peak bandwidth."""
    result: dict[str, Any] = {
        "total_bytes": None,
        "available_bytes": None,
        "total_gib": None,
        "available_gib": None,
        "used_gib": None,
        "memory_load_pct": None,
        "pagefile_total_gib": None,
        "pagefile_available_gib": None,
        "ddr_generation": None,
        "configured_speed_mts": None,
        "estimated_channels": None,
        "estimated_peak_bandwidth_gbs": None,
        "ecc_detected": None,
        "dimms": [],
        "sources": [],
    }

    if sys.platform == "win32":
        status = _win32_memory_status()
        if status:
            result.update(status)
            result["sources"].append("win32:GlobalMemoryStatusEx")
    elif sys.platform.startswith("linux"):
        status = _linux_memory_status()
        if status:
            result.update(status)
            result["sources"].append("/proc/meminfo")

    if cim_bundle:
        raw_dimms = as_list(cim_bundle.get("memory_dimms"))
        dimms: list[dict[str, Any]] = []
        channels: set[str] = set()
        speeds: list[int] = []
        ddr_types: set[str] = set()
        ecc_flags: list[bool] = []
        for d in raw_dimms:
            cap_bytes = safe_int(d.get("Capacity"))
            speed = safe_int(d.get("ConfiguredClockSpeed")) or safe_int(d.get("Speed"))
            smbios = safe_int(d.get("SMBIOSMemoryType")) or safe_int(d.get("MemoryType"))
            ddr = _SMBIOS_MEM_TYPE.get(smbios, f"Type-{smbios}" if smbios is not None else "Unknown")
            data_w = safe_int(d.get("DataWidth"))
            total_w = safe_int(d.get("TotalWidth"))
            is_ecc = bool(data_w and total_w and total_w > data_w)
            locator = safe_str(d.get("DeviceLocator"))
            bank = safe_str(d.get("BankLabel"))
            ch = _infer_channel_token(locator, bank)
            if ch:
                channels.add(ch)
            if speed:
                speeds.append(speed)
            if ddr != "Unknown":
                ddr_types.add(ddr)
            if data_w and total_w:
                ecc_flags.append(is_ecc)

            dimms.append(
                {
                    "manufacturer": safe_str(d.get("Manufacturer")),
                    "capacity_gib": round(cap_bytes / (1024**3), 2) if cap_bytes else None,
                    "speed_mts": speed,
                    "ddr_type": ddr,
                    "locator": locator,
                    "data_width_bits": data_w,
                    "total_width_bits": total_w,
                    "ecc": is_ecc if (data_w and total_w) else None,
                }
            )

        if dimms:
            result["dimms"] = dimms
            result["sources"].append("cim:Win32_PhysicalMemory")
            if ddr_types:
                result["ddr_generation"] = ", ".join(sorted(ddr_types))
            if speeds:
                result["configured_speed_mts"] = min(speeds)
            if ecc_flags:
                result["ecc_detected"] = any(ecc_flags)
            ch_count = len(channels) if channels else (2 if len(dimms) in {2, 4} else 1)
            result["estimated_channels"] = ch_count
            if result["configured_speed_mts"]:
                # Peak theoretical bandwidth = channels * 8 bytes (64-bit bus) * MT/s / 1000
                bw = ch_count * 8 * result["configured_speed_mts"] / 1000.0
                result["estimated_peak_bandwidth_gbs"] = round(bw, 1)

    return result


def probe_storage(cim_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect physical storage media/bus physics (NVMe/SATA/HDD/USB) and logical volume headroom."""
    result: dict[str, Any] = {
        "physical_disks": [],
        "volumes": [],
        "has_nvme": False,
        "has_ssd": False,
        "sources": [],
    }

    if cim_bundle:
        disks = as_list(cim_bundle.get("physical_disks"))
        for d in disks:
            media_code = safe_int(d.get("MediaType"))
            bus_code = safe_int(d.get("BusType"))
            health_code = safe_int(d.get("HealthStatus"))
            size_bytes = safe_int(d.get("Size"))
            media = _DISK_MEDIA_TYPE.get(media_code, f"Code-{media_code}" if media_code is not None else "Unknown")
            bus = _DISK_BUS_TYPE.get(bus_code, f"Code-{bus_code}" if bus_code is not None else "Unknown")
            health = _DISK_HEALTH.get(health_code, f"Code-{health_code}" if health_code is not None else "Unknown")
            if bus == "NVMe":
                result["has_nvme"] = True
            if media == "SSD":
                result["has_ssd"] = True
            result["physical_disks"].append(
                {
                    "name": safe_str(d.get("FriendlyName")),
                    "media_type": media,
                    "bus_type": bus,
                    "size_gib": round(size_bytes / (1024**3), 1) if size_bytes else None,
                    "health": health,
                }
            )
        if disks:
            result["sources"].append("cim:MSFT_PhysicalDisk")

        vols = as_list(cim_bundle.get("logical_disks"))
        gib = 1024**3
        for v in vols:
            size_b = safe_int(v.get("Size"))
            free_b = safe_int(v.get("FreeSpace"))
            drive = safe_str(v.get("DeviceID"))
            if not drive or not size_b:
                continue
            result["volumes"].append(
                {
                    "mount": drive,
                    "filesystem": safe_str(v.get("FileSystem")),
                    "total_gib": round(size_b / gib, 1),
                    "free_gib": round(free_b / gib, 1) if free_b is not None else None,
                    "used_pct": round(((size_b - free_b) / size_b) * 100, 1) if free_b is not None else None,
                }
            )
        if vols:
            result["sources"].append("cim:Win32_LogicalDisk")

    if not result["volumes"]:
        gib = 1024**3
        candidates = [os.getcwd()]
        if sys.platform != "win32":
            candidates.append("/")
        seen: set[str] = set()
        for path in candidates:
            root = os.path.splitdrive(path)[0] + os.sep if sys.platform == "win32" else path
            if root in seen:
                continue
            seen.add(root)
            try:
                usage = shutil.disk_usage(root)
                result["volumes"].append(
                    {
                        "mount": root,
                        "filesystem": None,
                        "total_gib": round(usage.total / gib, 1),
                        "free_gib": round(usage.free / gib, 1),
                        "used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else None,
                    }
                )
            except OSError:
                continue
        if result["volumes"]:
            result["sources"].append("stdlib:shutil.disk_usage")

    return result
