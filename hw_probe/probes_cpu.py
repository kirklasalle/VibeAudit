"""Cross-platform CPU topology, cache, virtualization, and ISA/SIMD capability detection."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import sys
from typing import Any

from .models import as_list, run_command_safe, run_powershell_json, safe_import_optional, safe_int, safe_str

# Windows kernel32 IsProcessorFeaturePresent feature IDs (Microsoft Learn / winnt.h)
_WIN32_PF_FEATURES: dict[str, int] = {
    "rdtsc": 8,
    "pae": 9,
    "sse2": 10,
    "nx": 12,
    "sse3": 13,
    "cmpxchg16b": 14,
    "arm_neon": 19,  # PF_ARM_NEON_INSTRUCTIONS_AVAILABLE
    "arm_v8": 29,  # PF_ARM_V8_INSTRUCTIONS_AVAILABLE
    "ssse3": 36,
    "sse4_1": 37,
    "sse4_2": 38,
    "avx": 39,
    "avx2": 40,
    "avx512f": 41,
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
    cpuinfo = safe_import_optional("cpuinfo")
    if cpuinfo is None:
        return None, []
    try:
        info = cpuinfo.get_cpu_info()
        return info, sorted(str(f) for f in info.get("flags", []))
    except Exception:  # noqa: BLE001
        return None, []


def _parse_linux_cpuinfo_text(text: str) -> dict[str, Any]:
    """Parse /proc/cpuinfo text into CPU name and normalized ISA flags (including ARM64 asimd -> neon)."""
    result: dict[str, Any] = {"name": None, "isa_flags": {}}
    flags: set[str] = set()
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = [p.strip() for p in line.split(":", 1)]
        if k in {"model name", "Hardware", "Model"} and not result["name"]:
            result["name"] = v
        elif k in {"flags", "Features"} and not flags:
            flags.update(tok.lower() for tok in v.split())

    feature_aliases: dict[str, tuple[str, ...]] = {
        "sse3": ("sse3", "pni"),
        "ssse3": ("ssse3",),
        "sse4_1": ("sse4_1",),
        "sse4_2": ("sse4_2",),
        "avx": ("avx",),
        "avx2": ("avx2",),
        "avx512f": ("avx512f",),
        "avx512_bf16": ("avx512_bf16",),
        "fma": ("fma",),
        "vnni": ("avx512_vnni", "avx_vnni", "vnni"),
        "amx_tile": ("amx_tile",),
        "neon": ("neon", "asimd"),
        "sve": ("sve",),
    }
    for feat, aliases in feature_aliases.items():
        result["isa_flags"][feat] = any(a in flags for a in aliases)
    return result


def _parse_linux_cpuinfo() -> dict[str, Any]:
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as fh:
            return _parse_linux_cpuinfo_text(fh.read())
    except OSError:
        return {"name": None, "isa_flags": {}}


def _parse_darwin_sysctl(values: dict[str, str]) -> dict[str, Any]:
    """Normalize macOS sysctl outputs into CPU metadata and ISA flags."""
    info: dict[str, Any] = {
        "name": safe_str(values.get("machdep.cpu.brand_string")),
        "physical_cores": safe_int(values.get("hw.physicalcpu")),
        "logical_processors": safe_int(values.get("hw.logicalcpu")),
        "l2_cache_kb": None,
        "l3_cache_kb": None,
        "max_clock_mhz": None,
        "hypervisor_present": None,
        "isa_flags": {},
    }
    l2_bytes = safe_int(values.get("hw.l2cachesize"))
    l3_bytes = safe_int(values.get("hw.l3cachesize"))
    freq_hz = safe_int(values.get("hw.cpufrequency_max"))
    hv = safe_int(values.get("kern.hv_vmm_present"))
    if l2_bytes:
        info["l2_cache_kb"] = l2_bytes // 1024
    if l3_bytes:
        info["l3_cache_kb"] = l3_bytes // 1024
    if freq_hz:
        info["max_clock_mhz"] = freq_hz // 1_000_000
    if hv is not None:
        info["hypervisor_present"] = bool(hv)

    x86_tokens = set(
        (values.get("machdep.cpu.features", "") + " " + values.get("machdep.cpu.leaf7_features", "")).upper().split()
    )
    isa: dict[str, bool] = {}
    if x86_tokens:
        isa["sse4_2"] = "SSE4.2" in x86_tokens
        isa["avx"] = "AVX1.0" in x86_tokens
        isa["avx2"] = "AVX2" in x86_tokens
        isa["avx512f"] = "AVX512F" in x86_tokens
        isa["fma"] = "FMA" in x86_tokens

    arm_neon = safe_int(values.get("hw.optional.neon")) or safe_int(values.get("hw.optional.AdvSIMD"))
    if arm_neon is not None:
        isa["arm_neon"] = bool(arm_neon)
    elif values.get("hw.optional.arm.FEAT_FP16") == "1" or platform.machine().lower() in {"arm64", "aarch64"}:
        isa["arm_neon"] = True
    for key, label in (
        ("hw.optional.arm.FEAT_BF16", "arm_bf16"),
        ("hw.optional.arm.FEAT_DotProd", "arm_dotprod"),
        ("hw.optional.arm.FEAT_I8MM", "arm_i8mm"),
        ("hw.optional.avx2_0", "avx2"),
        ("hw.optional.avx512f", "avx512f"),
    ):
        val = safe_int(values.get(key))
        if val is not None:
            isa[label] = bool(val)

    info["isa_flags"] = isa
    return info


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
            l2s = [safe_int(p.get("L2CacheSize")) for p in procs]
            l3s = [safe_int(p.get("L3CacheSize")) for p in procs]
            clocks = [safe_int(p.get("MaxClockSpeed")) for p in procs]
            info["physical_cores"] = sum(v for v in phys if v is not None) or None
            info["logical_processors"] = sum(v for v in logi if v is not None) or logical_fallback
            info["max_clock_mhz"] = max((v for v in clocks if v is not None), default=None)
            info["l2_cache_kb"] = sum(v for v in l2s if v is not None) or None
            info["l3_cache_kb"] = sum(v for v in l3s if v is not None) or None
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

        rc, out, _ = run_command_safe(
            ["lscpu", "-J"],
            timeout=min(timeout, 5),
            env_overrides={"LC_ALL": "C", "LANG": "C"},
        )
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
        keys = (
            "machdep.cpu.brand_string",
            "hw.physicalcpu",
            "hw.logicalcpu",
            "hw.l2cachesize",
            "hw.l3cachesize",
            "hw.cpufrequency_max",
            "kern.hv_vmm_present",
            "machdep.cpu.features",
            "machdep.cpu.leaf7_features",
            "hw.optional.neon",
            "hw.optional.AdvSIMD",
            "hw.optional.arm.FEAT_FP16",
            "hw.optional.arm.FEAT_BF16",
            "hw.optional.arm.FEAT_DotProd",
            "hw.optional.arm.FEAT_I8MM",
            "hw.optional.avx2_0",
            "hw.optional.avx512f",
        )
        vals: dict[str, str] = {}
        rc, out, _ = run_command_safe(["sysctl", "-i", *keys], timeout=min(timeout, 5))
        if rc == 0 and out.strip():
            for line in out.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    vals[k.strip()] = v.strip()
        parsed_mac = _parse_darwin_sysctl(vals)
        for field in (
            "name",
            "physical_cores",
            "logical_processors",
            "l2_cache_kb",
            "l3_cache_kb",
            "max_clock_mhz",
            "hypervisor_present",
        ):
            if parsed_mac.get(field) is not None:
                info[field] = parsed_mac[field]
        info["isa_flags"].update(parsed_mac.get("isa_flags") or {})
        info["sources"].append("sysctl")

    ci, ci_flags = _optional_cpuinfo_flags()
    if ci:
        info["sources"].append("py-cpuinfo")
        if not info["name"]:
            info["name"] = safe_str(ci.get("brand_raw"))
        for feat in ("sse4_2", "avx", "avx2", "avx512f", "fma", "avx512_vnni", "avx_vnni", "amx_tile", "aes"):
            if feat in ci_flags:
                info["isa_flags"][feat] = True

    if info["physical_cores"] is None:
        psutil = safe_import_optional("psutil")
        if psutil is not None:
            try:
                info["physical_cores"] = psutil.cpu_count(logical=False)
                info["logical_processors"] = psutil.cpu_count(logical=True) or info["logical_processors"]
                info["sources"].append("psutil")
            except Exception as exc:  # noqa: BLE001
                info["errors"].append(f"psutil fallback failed: {exc}")

    return info
