"""Cross-platform memory subsystem (Win32/Linux/macOS + DIMM/ECC/BW) and storage physics probe."""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from .models import as_list, run_command_safe, safe_float, safe_int, safe_str, safe_which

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


def _parse_darwin_memory(memsize_out: str, vm_stat_out: str, swap_out: str = "") -> dict[str, Any]:
    """Parse macOS sysctl hw.memsize + vm_stat + vm.swapusage into normalized memory stats."""
    total = safe_int(memsize_out)
    if not total or total <= 0:
        return {}

    page_size = 4096
    m_ps = re.search(r"page size of (\d+) bytes", vm_stat_out)
    if m_ps:
        page_size = int(m_ps.group(1))

    pages: dict[str, int] = {}
    for line in vm_stat_out.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        num = safe_int(v.strip().rstrip("."))
        if num is not None:
            pages[k.strip().lower()] = num

    avail_pages = pages.get("pages free", 0) + pages.get("pages inactive", 0) + pages.get("pages speculative", 0)
    avail = min(total, avail_pages * page_size) if pages else None

    swap_total_gib = None
    swap_free_gib = None
    m_sw_tot = re.search(r"total\s*=\s*([0-9.]+)([MG])", swap_out, re.IGNORECASE)
    m_sw_free = re.search(r"free\s*=\s*([0-9.]+)([MG])", swap_out, re.IGNORECASE)
    if m_sw_tot:
        val = safe_float(m_sw_tot.group(1)) or 0.0
        swap_total_gib = round(val if m_sw_tot.group(2).upper() == "G" else val / 1024.0, 2)
    if m_sw_free:
        val = safe_float(m_sw_free.group(1)) or 0.0
        swap_free_gib = round(val if m_sw_free.group(2).upper() == "G" else val / 1024.0, 2)

    gib = 1024**3
    return {
        "total_bytes": total,
        "available_bytes": avail,
        "total_gib": round(total / gib, 2),
        "available_gib": round(avail / gib, 2) if avail is not None else None,
        "used_gib": round((total - avail) / gib, 2) if avail is not None else None,
        "memory_load_pct": round(((total - avail) / total) * 100, 1) if avail is not None else None,
        "pagefile_total_gib": swap_total_gib,
        "pagefile_available_gib": swap_free_gib,
    }


def _darwin_memory_status(timeout: int = 5) -> dict[str, Any]:
    if sys.platform != "darwin":
        return {}
    sysctl = safe_which("sysctl")
    vm_stat = safe_which("vm_stat")
    if not sysctl:
        return {}
    rc_m, out_m, _ = run_command_safe([sysctl, "-n", "hw.memsize"], timeout=timeout)
    if rc_m != 0 or not out_m.strip():
        return {}
    out_vm = ""
    if vm_stat:
        rc_v, v_txt, _ = run_command_safe([vm_stat], timeout=timeout)
        if rc_v == 0:
            out_vm = v_txt
    _, out_sw, _ = run_command_safe([sysctl, "-n", "vm.swapusage"], timeout=timeout)
    return _parse_darwin_memory(out_m, out_vm, out_sw)


def _infer_channel_token(locator: str | None, bank_label: str | None) -> str | None:
    """Infer an explicit memory channel identifier without misinterpreting per-slot BANK 0..3 labels."""
    text = f"{locator or ''} {bank_label or ''}"
    # Explicit "ChannelA", "Channel B", "CHANNEL 0"
    m_ch = re.search(r"\bchannel[\s_-]*([a-z0-9]+)\b", text, re.IGNORECASE)
    if m_ch:
        return m_ch.group(1).upper()
    # Explicit "CH_A", "CH-B"
    m_short = re.search(r"\bch[\s_-]*([a-h])\b", text, re.IGNORECASE)
    if m_short:
        return m_short.group(1).upper()
    # Standard OEM slot naming: "DIMM_A1", "P0-DIMMC1", "DIMM B2"
    m_dimm = re.search(r"\b(?:p\d+[\s_-]*)?dimm[\s_-]*([a-h])\d+\b", text, re.IGNORECASE)
    if m_dimm:
        return m_dimm.group(1).upper()
    # Concise letter+slot locator: "A1", "B2" (locator only, to avoid false matches in bank labels)
    if locator:
        m_slot = re.match(r"^\s*([A-H])\d+\s*$", locator)
        if m_slot:
            return m_slot.group(1).upper()
    return None


def probe_memory(cim_bundle: dict[str, Any] | None = None, *, timeout: int = 5) -> dict[str, Any]:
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
    elif sys.platform == "darwin":
        status = _darwin_memory_status(timeout=timeout)
        if status:
            result.update(status)
            result["sources"].append("darwin:sysctl+vm_stat")

    if cim_bundle:
        raw_dimms = as_list(cim_bundle.get("memory_dimms"))
        dimms: list[dict[str, Any]] = []
        channels: set[str] = set()
        speeds: list[int] = []
        ddr_types: set[str] = set()
        ecc_flags: list[bool] = []
        data_widths: list[int] = []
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
            if data_w and data_w > 0:
                data_widths.append(data_w)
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

            ch_count: int | None
            if channels:
                ch_count = len(channels)
            elif len(dimms) == 1:
                ch_count = 1
            elif len(dimms) in {2, 4}:
                ch_count = 2
            else:
                ch_count = None
            result["estimated_channels"] = ch_count

            if ch_count and result["configured_speed_mts"]:
                bus_bits = min(data_widths) if data_widths else 64
                bytes_per_channel = max(1.0, bus_bits / 8.0)
                bw = ch_count * bytes_per_channel * result["configured_speed_mts"] / 1000.0
                result["estimated_peak_bandwidth_gbs"] = round(bw, 1)

    return result


def _parse_lsblk_json(raw_json: str) -> list[dict[str, Any]]:
    """Parse lsblk -J -b -d -o NAME,MODEL,SIZE,ROTA,TRAN output into normalized physical disks."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []
    disks: list[dict[str, Any]] = []
    for dev in as_list(data.get("blockdevices") if isinstance(data, dict) else None):
        if not isinstance(dev, dict):
            continue
        name = safe_str(dev.get("name")) or ""
        if not name or name.startswith(("loop", "ram", "zram", "sr", "dm-")):
            continue
        size_b = safe_int(dev.get("size"))
        rota = dev.get("rota")
        is_rotational = rota in (True, 1, "1", "true", "True")
        tran_raw = (safe_str(dev.get("tran")) or "").lower()
        if tran_raw == "nvme" or name.startswith("nvme"):
            bus = "NVMe"
            media = "SSD"
        elif tran_raw == "sata":
            bus = "SATA"
            media = "HDD" if is_rotational else "SSD"
        elif tran_raw == "usb":
            bus = "USB"
            media = "HDD" if is_rotational else "SSD"
        elif tran_raw in {"sas", "scsi", "iscsi", "fc"}:
            bus = tran_raw.upper()
            media = "HDD" if is_rotational else "SSD"
        else:
            bus = tran_raw.upper() if tran_raw else "Unknown"
            media = "HDD" if is_rotational else "SSD"
        disks.append(
            {
                "name": safe_str(dev.get("model")) or name,
                "media_type": media,
                "bus_type": bus,
                "size_gib": round(size_b / (1024**3), 1) if size_b else None,
                "health": "Unknown",
            }
        )
    return disks


def _probe_linux_sysblock(sys_block_root: Path = Path("/sys/block")) -> list[dict[str, Any]]:
    if not sys_block_root.is_dir():
        return []
    disks: list[dict[str, Any]] = []
    for entry in sorted(sys_block_root.iterdir()):
        name = entry.name
        if name.startswith(("loop", "ram", "zram", "sr", "dm-")):
            continue
        size_sectors = None
        rotational = None
        model = None
        try:
            size_txt = (entry / "size").read_text(encoding="utf-8", errors="replace").strip()
            size_sectors = safe_int(size_txt)
        except OSError:
            pass
        try:
            rot_txt = (entry / "queue" / "rotational").read_text(encoding="utf-8", errors="replace").strip()
            rotational = safe_int(rot_txt)
        except OSError:
            pass
        try:
            model = safe_str((entry / "device" / "model").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            pass

        if name.startswith("nvme"):
            bus = "NVMe"
            media = "SSD"
        else:
            bus = "Unknown"
            media = "HDD" if rotational == 1 else ("SSD" if rotational == 0 else "Unspecified")

        size_gib = round((size_sectors * 512) / (1024**3), 1) if size_sectors else None
        disks.append(
            {
                "name": model or name,
                "media_type": media,
                "bus_type": bus,
                "size_gib": size_gib,
                "health": "Unknown",
            }
        )
    return disks


def _parse_darwin_storage_json(raw_json: str) -> list[dict[str, Any]]:
    """Parse macOS system_profiler SPNVMeDataType SPSerialATADataType -json into physical disks."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []

    disks: list[dict[str, Any]] = []
    for key, default_bus in (("SPNVMeDataType", "NVMe"), ("SPSerialATADataType", "SATA")):
        for ctrl in as_list(data.get(key)):
            if not isinstance(ctrl, dict):
                continue
            for item in as_list(ctrl.get("_items")):
                if not isinstance(item, dict):
                    continue
                size_b = safe_int(item.get("size_in_bytes"))
                medium = (safe_str(item.get("spnvme_medium_type")) or safe_str(item.get("spsata_medium_type")) or "").lower()
                if default_bus == "NVMe" or "solid state" in medium or "ssd" in medium:
                    media = "SSD"
                elif "rotational" in medium or "hdd" in medium:
                    media = "HDD"
                else:
                    media = "SSD" if default_bus == "NVMe" else "Unspecified"
                disks.append(
                    {
                        "name": safe_str(item.get("device_model")) or safe_str(item.get("_name")) or default_bus,
                        "media_type": media,
                        "bus_type": default_bus,
                        "size_gib": round(size_b / (1024**3), 1) if size_b else None,
                        "health": safe_str(item.get("smart_status")) or "Unknown",
                    }
                )
    return disks


def probe_storage(cim_bundle: dict[str, Any] | None = None, *, timeout: int = 8) -> dict[str, Any]:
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
    elif sys.platform.startswith("linux"):
        lsblk = safe_which("lsblk")
        linux_disks: list[dict[str, Any]] = []
        if lsblk:
            rc, out, _ = run_command_safe(
                [lsblk, "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TRAN"],
                timeout=timeout,
            )
            if rc == 0 and out.strip():
                linux_disks = _parse_lsblk_json(out)
                if linux_disks:
                    result["sources"].append("cli:lsblk")
        if not linux_disks:
            linux_disks = _probe_linux_sysblock()
            if linux_disks:
                result["sources"].append("sysfs:/sys/block")
        result["physical_disks"] = linux_disks
    elif sys.platform == "darwin":
        sp = safe_which("system_profiler")
        if sp:
            rc, out, _ = run_command_safe(
                [sp, "SPNVMeDataType", "SPSerialATADataType", "-json"],
                timeout=timeout,
            )
            if rc == 0 and out.strip():
                mac_disks = _parse_darwin_storage_json(out)
                if mac_disks:
                    result["physical_disks"] = mac_disks
                    result["sources"].append("darwin:system_profiler")

    for d in result["physical_disks"]:
        if d.get("bus_type") == "NVMe":
            result["has_nvme"] = True
        if d.get("media_type") == "SSD":
            result["has_ssd"] = True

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
