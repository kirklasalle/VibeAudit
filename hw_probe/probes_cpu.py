"""CPU topology, cache, virtualization, and ISA/SIMD capability detection."""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import platform
import sys
from typing import Any

from .models import as_list, run_command_safe, run_powershell_json, safe_int, safe_str

# Windows kernel32 IsProcessorFeaturePresent feature IDs (winnt.h)
_WIN32_PF_FEATURES: dict[str, int] = {
    "rdtsc": 8,
    "pae": 9,
    "sse2": 10,
    "nx": 12,
    "sse3": 13,
    "cmpxchg16b": 14,
    "ssse3": 36,
    "sse4_1": 37,
    "sse4_2": 38,
    "avx": 39,
    "avx2": 40,
    "avx512f": 41,
    "arm_neon": 29,
    "arm64_sve": 46,
}

_WIN32_ARCH_MAP: dict[int, str] = {
    0: "x86",
    1: "MIPS",
    2: "Alpha",
    3: "PowerPC",
    5: "ARM",
    6: "IA64",
    9: "x86_64",
    12: "ARM64",
}


def _probe_win32_isa_flags() -> dict[str, bool]:
    flags: dict[str, bool] = {}
    if sys.platform != "win32":
        return flags
    try:
        kernel32 = ctypes.WinDLL("kernel32")
        fn = kernel32.IsProcessorFeaturePresent
        fn.argtypes = [ctypes.c_uint32]
        fn.restype = ctypes.c_int
        for name, pf_id in _WIN32_PF_FEATURES.items():
            flags[name] = bool(fn(pf_id))
    except OSError:
        return {}
    return flags


def _optional_cpuinfo_flags() -> tuple[dict[str, Any] | None, list[str]]:
    if importlib.util.find_spec("cpuinfo") is None:
        return None, []
    try:
        import cpuinfo  # type: ignore[import-not-found]

        info = cpuinfo.get_cpu_info()
        return info, sorted(str(f) for f in info.get("flags", []))
    except Exception:  # noqa: BLE001
        return None, []


def _parse_linux_cpuinfo() -> dict[str, Any]:
    result: dict[str, Any] = {"name": None, "isa_flags": {}, "flags_sample": []}
    flags: set[str] = set()
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                if k == "model name" and not result["name"]:
                    result["name"] = v
                elif k in {"flags", "Features"} and not flags:
                    flags.update(tok.lower() for tok in v.split())
    except OSError:
        return result

    for feat in (
        "sse3",
        "ssse3",
        "sse4_1",
        "sse4_2",
        "avx",
        "avx2",
        "avx512f",
        "fma",
        "vnni",
        "amx_tile",
        "neon",
        "sve",
    ):
        alt = "avx512_vnni" if feat == "vnni" else feat
        result["isa_flags"][feat] = (feat in flags) or (alt in flags)
    result["flags_sample"] = sorted(flags)[:40]
    return result


def probe_cpu(cim_bundle: dict[str, Any] | None = None, *, timeout: int = 15) -> dict[str, Any]:
    """Collect CPU model, core/thread topology, caches, ISA/SIMD flags, and hypervisor state."""
    logical_fallback = os.cpu_count()
    info: dict[str, Any] = {
        "name": platform.processor() or None,
        "architecture": platform.machine() or None,
        "physical_cores": None,
        "logical_processors": logical_fallback,
        "sockets": 1,
        "max_clock_mhz": None,
        "l2_cache_kb": None,
        "l3_cache_kb": None,
        "hypervisor_present": None,
        "system_manufacturer": None,
        "system_model": None,
        "isa_flags": {},
        "sources": [],
        "errors": [],
    }

    if sys.platform == "win32":
        bundle = cim_bundle
        if bundle is None:
            script = (
                "@{ processors = @(Get-CimInstance Win32_Processor | "
                "Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed,"
                "L2CacheSize,L3CacheSize,Architecture,DataWidth); "
                "computer = (Get-CimInstance Win32_ComputerSystem | "
                "Select-Object Manufacturer,Model,HypervisorPresent,NumberOfProcessors,NumberOfLogicalProcessors) } | "
                "ConvertTo-Json -Depth 4 -Compress"
            )
            data, err = run_powershell_json(script, timeout=timeout)
            if err:
                info["errors"].append(err)
            bundle = data if isinstance(data, dict) else {}

        procs = as_list(bundle.get("processors"))
        if procs:
            p0 = procs[0]
            info["sockets"] = len(procs)
            info["name"] = safe_str(p0.get("Name")) or info["name"]
            arch_code = safe_int(p0.get("Architecture"))
            if arch_code is not None and arch_code in _WIN32_ARCH_MAP:
                info["architecture"] = _WIN32_ARCH_MAP[arch_code]
            phys = [safe_int(p.get("NumberOfCores")) for p in procs]
            logi = [safe_int(p.get("NumberOfLogicalProcessors")) for p in procs]
            info["physical_cores"] = sum(v for v in phys if v is not None) or None
            info["logical_processors"] = sum(v for v in logi if v is not None) or logical_fallback
            info["max_clock_mhz"] = safe_int(p0.get("MaxClockSpeed"))
            info["l2_cache_kb"] = safe_int(p0.get("L2CacheSize"))
            info["l3_cache_kb"] = safe_int(p0.get("L3CacheSize"))
            info["sources"].append("cim:Win32_Processor")

        comp = bundle.get("computer")
        if isinstance(comp, list) and comp:
            comp = comp[0]
        if isinstance(comp, dict):
            info["hypervisor_present"] = comp.get("HypervisorPresent")
            info["system_manufacturer"] = safe_str(comp.get("Manufacturer"))
            info["system_model"] = safe_str(comp.get("Model"))
            info["sources"].append("cim:Win32_ComputerSystem")

        isa = _probe_win32_isa_flags()
        if isa:
            info["isa_flags"].update(isa)
            info["sources"].append("win32:IsProcessorFeaturePresent")
    elif sys.platform.startswith("linux"):
        linux_info = _parse_linux_cpuinfo()
        if linux_info["name"]:
            info["name"] = linux_info["name"]
        info["isa_flags"].update(linux_info["isa_flags"])
        info["sources"].append("/proc/cpuinfo")

        rc, out, _ = run_command_safe(["lscpu", "-J"], timeout=5)
        if rc == 0 and out.strip():
            try:
                parsed = json.loads(out)
                kv = {str(x.get("field", "")).rstrip(":"): str(x.get("data", "")) for x in parsed.get("lscpu", [])}
                cores_per_socket = safe_int(kv.get("Core(s) per socket"))
                sockets = safe_int(kv.get("Socket(s)")) or 1
                info["sockets"] = sockets
                if cores_per_socket is not None:
                    info["physical_cores"] = cores_per_socket * sockets
                info["logical_processors"] = safe_int(kv.get("CPU(s)")) or info["logical_processors"]
                if kv.get("Hypervisor vendor"):
                    info["hypervisor_present"] = True
                info["sources"].append("lscpu")
            except (json.JSONDecodeError, AttributeError):
                pass
    elif sys.platform == "darwin":
        for key, target in (
            ("machdep.cpu.brand_string", "name"),
            ("hw.physicalcpu", "physical_cores"),
            ("hw.logicalcpu", "logical_processors"),
        ):
            rc, out, _ = run_command_safe(["sysctl", "-n", key], timeout=5)
            if rc == 0 and out.strip():
                info[target] = safe_str(out) if target == "name" else safe_int(out)
        info["sources"].append("sysctl")

    ci, ci_flags = _optional_cpuinfo_flags()
    if ci:
        info["sources"].append("py-cpuinfo")
        if not info["name"]:
            info["name"] = safe_str(ci.get("brand_raw"))
        for feat in ("sse4_2", "avx", "avx2", "avx512f", "fma", "avx512_vnni", "avx_vnni", "amx_tile", "aes"):
            if feat in ci_flags:
                info["isa_flags"][feat] = True

    if info["physical_cores"] is None and importlib.util.find_spec("psutil") is not None:
        try:
            import psutil  # type: ignore[import-not-found]

            info["physical_cores"] = psutil.cpu_count(logical=False)
            info["logical_processors"] = psutil.cpu_count(logical=True) or info["logical_processors"]
            info["sources"].append("psutil")
        except Exception as exc:  # noqa: BLE001
            info["errors"].append(f"psutil fallback failed: {exc}")

    return info
