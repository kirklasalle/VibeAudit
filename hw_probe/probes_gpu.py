"""Cross-platform 64-bit DXGI VRAM, NVIDIA SM/CUDA, AMD ROCm, Apple Silicon, Vulkan & NPU probe."""

from __future__ import annotations

import csv
import ctypes
import ctypes.wintypes as wt
import io
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .models import as_list, run_command_safe, safe_float, safe_int, safe_str, safe_which

_DXGI_ERROR_NOT_FOUND = 0x887A0002

_VENDOR_MAP: dict[int, str] = {
    0x10DE: "NVIDIA",
    0x1002: "AMD",
    0x8086: "Intel",
    0x1414: "Microsoft",
    0x5143: "Qualcomm",
    0x106B: "Apple",
}

_NPU_REGEX = re.compile(
    r"\b(?:npu|xdna|movidius|coral|hexagon)\b|neural\s+processing|computeaccelerator|ai\s+boost|edge\s+tpu",
    re.IGNORECASE,
)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _LUID(ctypes.Structure):
    _fields_ = [
        ("LowPart", wt.DWORD),
        ("HighPart", wt.LONG),
    ]


class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [
        ("Description", ctypes.c_wchar * 128),
        ("VendorId", wt.UINT),
        ("DeviceId", wt.UINT),
        ("SubSysId", wt.UINT),
        ("Revision", wt.UINT),
        ("DedicatedVideoMemory", ctypes.c_size_t),
        ("DedicatedSystemMemory", ctypes.c_size_t),
        ("SharedSystemMemory", ctypes.c_size_t),
        ("AdapterLuid", _LUID),
        ("Flags", wt.UINT),
    ]


def decode_cuda_compute_capability(cap_str: str | None) -> dict[str, Any]:
    """Map an NVIDIA CUDA compute capability (e.g. '6.1', '9.0', '12.0') to architecture & matrix features."""
    base: dict[str, Any] = {
        "compute_cap": safe_str(cap_str),
        "sm": None,
        "architecture": "Unknown",
        "tensor_cores": False,
        "tensor_core_gen": 0,
        "fp16_fast": False,
        "bf16_native": False,
        "tf32_native": False,
        "fp8_native": False,
        "fp4_native": False,
        "flash_attention_2": False,
        "flash_attention_3": False,
        "flash_attention_4_capable": False,
        "notes": [],
    }
    if not cap_str:
        return base

    m = re.match(r"^\s*(\d+)\.(\d+)\s*$", str(cap_str))
    if not m:
        return base

    major, minor = int(m.group(1)), int(m.group(2))
    ver = (major, minor)
    base["sm"] = f"sm_{major}{minor}"

    if ver < (5, 0):
        base["architecture"] = "Legacy (pre-Maxwell)"
        base["notes"].append("Pre-Maxwell GPU; unsupported by modern CUDA/PyTorch toolchains.")
    elif major == 5:
        base["architecture"] = "Maxwell"
        base["notes"].append("No Tensor Cores; FP16 compute crippled; no native BF16/FP8/FlashAttention-2.")
    elif ver == (6, 0):
        base["architecture"] = "Pascal (GP100)"
        base["fp16_fast"] = True
        base["notes"].append("No Tensor Cores; fast FP16 (2x FP32), no native BF16/FP8/FlashAttention-2.")
    elif major == 6:
        base["architecture"] = "Pascal"
        base["notes"].append(
            "No Tensor Cores; FP16 runs at 1/64 FP32 rate on sm_61; no native BF16/FP8; FlashAttention-2 unsupported."
        )
    elif major == 7 and minor < 5:
        base["architecture"] = "Volta"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 1
        base["fp16_fast"] = True
        base["notes"].append("Tensor Cores Gen1 (FP16); no native BF16/TF32/FP8 or FlashAttention-2.")
    elif ver == (7, 5):
        base["architecture"] = "Turing"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 2
        base["fp16_fast"] = True
        base["notes"].append(
            "Tensor Cores Gen2 (FP16/INT8/INT4); no native BF16/TF32/FP8; FlashAttention-2 requires >=sm_80."
        )
    elif ver in {(8, 0), (8, 6), (8, 7)}:
        base["architecture"] = "Ampere"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 3
        base["fp16_fast"] = True
        base["bf16_native"] = True
        base["tf32_native"] = True
        base["flash_attention_2"] = True
        base["notes"].append("Ampere Tensor Cores Gen3: native BF16/TF32/FP16 and FlashAttention-2 supported.")
    elif ver == (8, 9):
        base["architecture"] = "Ada Lovelace"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 4
        base["fp16_fast"] = True
        base["bf16_native"] = True
        base["tf32_native"] = True
        base["fp8_native"] = True
        base["flash_attention_2"] = True
        base["notes"].append("Ada Tensor Cores Gen4: native FP8/BF16/TF32/FP16 and FlashAttention-2 supported.")
    elif ver == (9, 0):
        base["architecture"] = "Hopper"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 4
        base["fp16_fast"] = True
        base["bf16_native"] = True
        base["tf32_native"] = True
        base["fp8_native"] = True
        base["flash_attention_2"] = True
        base["flash_attention_3"] = True
        base["notes"].append("Hopper Tensor Cores Gen4 (sm_90): FP8 Transformer Engine and FlashAttention-3 supported.")
    elif major >= 10:
        base["architecture"] = "Blackwell"
        base["tensor_cores"] = True
        base["tensor_core_gen"] = 5
        base["fp16_fast"] = True
        base["bf16_native"] = True
        base["tf32_native"] = True
        base["fp8_native"] = True
        base["fp4_native"] = True
        base["flash_attention_2"] = True
        base["flash_attention_3"] = False
        base["flash_attention_4_capable"] = True
        base["notes"].append(
            "Blackwell Tensor Cores Gen5: native FP4/FP8/BF16/TF32/FP16; raw Hopper FlashAttention-3 (sm_90a) "
            "is unsupported—use Blackwell cuDNN/FlashAttention-4/CuTeDSL kernels."
        )
    else:
        base["architecture"] = f"Unknown (sm_{major}{minor})"
        base["notes"].append(f"Unrecognized CUDA compute capability {major}.{minor}; matrix features left conservative.")

    return base


def probe_dxgi_adapters() -> tuple[list[dict[str, Any]], str | None]:
    """Query DXGI 1.1 via pure ctypes to obtain true 64-bit VRAM across NVIDIA/AMD/Intel on 64-bit Windows."""
    if sys.platform != "win32":
        return [], None

    ptr_bits = ctypes.sizeof(ctypes.c_void_p) * 8
    warn_msg: str | None = None
    if ptr_bits < 64:
        warn_msg = (
            f"Running {ptr_bits}-bit Python on Windows; DXGI DedicatedVideoMemory (SIZE_T) is capped at 4 GiB. "
            "Use 64-bit Python for accurate >4 GiB DXGI VRAM detection."
        )

    adapters: list[dict[str, Any]] = []
    factory = ctypes.c_void_p()
    release_factory = None
    try:
        dxgi = ctypes.WinDLL("dxgi")
        iid = _GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))
        dxgi.CreateDXGIFactory1.argtypes = [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        dxgi.CreateDXGIFactory1.restype = ctypes.c_long
        hr = dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory))
        if hr != 0 or not factory.value:
            return [], f"CreateDXGIFactory1 failed: 0x{hr & 0xFFFFFFFF:08x}"

        vtbl = ctypes.cast(
            ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p)).contents,
            ctypes.POINTER(ctypes.c_void_p),
        )
        release_factory = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(vtbl[2])
        enum_adapters1 = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p))(
            vtbl[12]
        )

        idx = 0
        while idx < 32:
            adapter = ctypes.c_void_p()
            hr_enum = enum_adapters1(factory, idx, ctypes.byref(adapter))
            hr_u32 = hr_enum & 0xFFFFFFFF
            if hr_u32 == _DXGI_ERROR_NOT_FOUND:
                break
            if hr_enum != 0 or not adapter.value:
                enum_err = f"EnumAdapters1({idx}) failed: 0x{hr_u32:08x}"
                warn_msg = f"{warn_msg}; {enum_err}" if warn_msg else enum_err
                break
            release_adapter = None
            try:
                avtbl = ctypes.cast(
                    ctypes.cast(adapter, ctypes.POINTER(ctypes.c_void_p)).contents, ctypes.POINTER(ctypes.c_void_p)
                )
                release_adapter = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(avtbl[2])
                get_desc1 = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_DXGI_ADAPTER_DESC1))(
                    avtbl[10]
                )
                desc = _DXGI_ADAPTER_DESC1()
                if get_desc1(adapter, ctypes.byref(desc)) == 0:
                    vendor_id = int(desc.VendorId)
                    flags = int(desc.Flags)
                    is_software = bool(flags & 2)  # DXGI_ADAPTER_FLAG_SOFTWARE
                    adapters.append(
                        {
                            "index": idx,
                            "name": desc.Description.strip(),
                            "vendor_id": f"0x{vendor_id:04x}",
                            "vendor": _VENDOR_MAP.get(vendor_id, f"0x{vendor_id:04x}"),
                            "device_id": f"0x{int(desc.DeviceId):04x}",
                            "dedicated_vram_mib": int(desc.DedicatedVideoMemory) // (1024 * 1024),
                            "dedicated_system_mib": int(desc.DedicatedSystemMemory) // (1024 * 1024),
                            "shared_system_mib": int(desc.SharedSystemMemory) // (1024 * 1024),
                            "is_software": is_software,
                            "dxgi_flags": flags,
                        }
                    )
            finally:
                if release_adapter is not None and adapter.value:
                    release_adapter(adapter)
            idx += 1
        return adapters, warn_msg
    except OSError as exc:
        return [], f"DXGI load error: {exc}"
    finally:
        if release_factory is not None and factory.value:
            release_factory(factory)


def _probe_nvidia_smi(timeout: int = 10) -> tuple[list[dict[str, Any]], str | None, str | None]:
    nvidia_smi = safe_which("nvidia-smi")
    if not nvidia_smi:
        return [], None, None

    fields = (
        "index,name,pci.bus_id,memory.total,memory.used,memory.free,driver_version,"
        "compute_cap,pcie.link.gen.max,pcie.link.gen.current,pcie.link.width.max,"
        "pcie.link.width.current,power.limit,power.draw,temperature.gpu,utilization.gpu"
    )
    # Run query and header concurrently so CUDA version discovery adds zero wall-clock latency.
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_query = pool.submit(
            run_command_safe,
            [nvidia_smi, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            timeout,
        )
        fut_hdr = pool.submit(run_command_safe, [nvidia_smi], timeout)
        rc, stdout, stderr = fut_query.result()
        rc_hdr, hdr_out, _ = fut_hdr.result()

    if rc != 0 or not stdout.strip():
        return [], None, stderr.strip() or f"nvidia-smi exited with code {rc}"

    driver_cuda_max: str | None = None
    if rc_hdr == 0 and hdr_out:
        m = re.search(r"CUDA Version:\s*([0-9]+\.[0-9]+)", hdr_out)
        if m:
            driver_cuda_max = m.group(1)

    gpus: list[dict[str, Any]] = []
    malformed = 0
    for row in csv.reader(io.StringIO(stdout.strip())):
        parts = [p.strip() for p in row]
        if len(parts) < 16:
            malformed += 1
            continue
        cap = safe_str(parts[7])
        gpus.append(
            {
                "index": safe_int(parts[0]),
                "name": safe_str(parts[1]),
                "pci_bus_id": safe_str(parts[2]),
                "vram_total_mib": safe_int(parts[3]),
                "vram_used_mib": safe_int(parts[4]),
                "vram_free_mib": safe_int(parts[5]),
                "driver_version": safe_str(parts[6]),
                "driver_max_cuda": driver_cuda_max,
                "pcie_gen_max": safe_int(parts[8]),
                "pcie_gen_current": safe_int(parts[9]),
                "pcie_width_max": safe_int(parts[10]),
                "pcie_width_current": safe_int(parts[11]),
                "power_limit_w": safe_float(parts[12]),
                "power_draw_w": safe_float(parts[13]),
                "temperature_c": safe_int(parts[14]),
                "utilization_pct": safe_int(parts[15]),
                "capabilities": decode_cuda_compute_capability(cap),
            }
        )
    err_note = f"nvidia-smi returned {malformed} malformed CSV row(s)" if malformed else None
    return gpus, driver_cuda_max, err_note


def _parse_rocm_smi_json(raw_json: str) -> list[dict[str, Any]]:
    """Parse rocm-smi --showproductname --showmeminfo vram --json output into normalized AMD GPU records."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    gpus: list[dict[str, Any]] = []
    for idx, (card_key, card_val) in enumerate(sorted(data.items())):
        if not isinstance(card_val, dict):
            continue
        name = (
            safe_str(card_val.get("Card series"))
            or safe_str(card_val.get("Card Series"))
            or safe_str(card_val.get("Card model"))
            or safe_str(card_val.get("Card Model"))
            or safe_str(card_key)
        )
        vram_total_b = safe_int(card_val.get("VRAM Total Memory (B)"))
        vram_used_b = safe_int(card_val.get("VRAM Total Used Memory (B)"))
        total_mib = vram_total_b // (1024 * 1024) if vram_total_b else None
        used_mib = vram_used_b // (1024 * 1024) if vram_used_b is not None else None
        free_mib = (total_mib - used_mib) if (total_mib is not None and used_mib is not None) else None
        gpus.append(
            {
                "index": idx,
                "name": name,
                "vendor": "AMD",
                "vram_total_mib": total_mib,
                "vram_used_mib": used_mib,
                "vram_free_mib": free_mib,
                "rocm": True,
            }
        )
    return gpus


def _probe_amd_rocm(timeout: int = 8) -> tuple[list[dict[str, Any]], bool]:
    amd_smi = safe_which("amd-smi")
    rocm_smi = safe_which("rocm-smi")
    available = bool(amd_smi or rocm_smi)
    if not available:
        return [], False

    if rocm_smi:
        rc, out, _ = run_command_safe(
            [rocm_smi, "--showproductname", "--showmeminfo", "vram", "--json"],
            timeout=timeout,
        )
        if rc == 0 and out.strip():
            parsed = _parse_rocm_smi_json(out)
            if parsed:
                return parsed, True

    if amd_smi:
        rc, out, _ = run_command_safe([amd_smi, "static", "--json"], timeout=timeout)
        if rc == 0 and out.strip():
            try:
                data = json.loads(out)
                items = data.get("gpu_data") if isinstance(data, dict) else data
                gpus: list[dict[str, Any]] = []
                for idx, item in enumerate(as_list(items)):
                    if not isinstance(item, dict):
                        continue
                    asic = item.get("asic") or {}
                    vram = item.get("vram") or {}
                    vram_size = vram.get("size")
                    vram_mib = safe_int(vram_size.get("value") if isinstance(vram_size, dict) else vram_size)
                    gpus.append(
                        {
                            "index": safe_int(item.get("gpu")) if item.get("gpu") is not None else idx,
                            "name": safe_str(asic.get("market_name")) or "AMD ROCm GPU",
                            "vendor": "AMD",
                            "vram_total_mib": vram_mib,
                            "vram_used_mib": None,
                            "vram_free_mib": None,
                            "rocm": True,
                        }
                    )
                if gpus:
                    return gpus, True
            except (json.JSONDecodeError, AttributeError):
                pass
    return [], True


def _parse_darwin_displays_json(raw_json: str) -> list[dict[str, Any]]:
    """Parse macOS system_profiler SPDisplaysDataType -json output into normalized GPU records."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        return []
    items = as_list(data.get("SPDisplaysDataType") if isinstance(data, dict) else None)
    gpus: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = safe_str(item.get("sppci_model")) or safe_str(item.get("_name")) or "macOS GPU"
        vendor_raw = safe_str(item.get("spdisplays_vendor")) or ""
        is_apple = ("apple" in vendor_raw.lower()) or ("apple" in name.lower())
        vendor = "Apple" if is_apple else (vendor_raw or "Unknown")
        vram_str = (
            safe_str(item.get("spdisplays_vram"))
            or safe_str(item.get("spdisplays_vram_shared"))
            or ""
        )
        vram_mib: int | None = None
        m_gb = re.search(r"(\d+(?:\.\d+)?)\s*GB", vram_str, re.IGNORECASE)
        m_mb = re.search(r"(\d+(?:\.\d+)?)\s*MB", vram_str, re.IGNORECASE)
        if m_gb:
            vram_mib = int(float(m_gb.group(1)) * 1024)
        elif m_mb:
            vram_mib = int(float(m_mb.group(1)))
        gpus.append(
            {
                "index": idx,
                "name": name,
                "vendor": vendor,
                "vram_total_mib": vram_mib,
                "unified_memory": is_apple,
                "metal_family": safe_str(item.get("spdisplays_mtlgpufamilysupport")),
                "cores": safe_int(item.get("sppci_cores")),
            }
        )
    return gpus


def _probe_darwin_gpus(timeout: int = 8) -> list[dict[str, Any]]:
    if sys.platform != "darwin":
        return []
    sp = safe_which("system_profiler")
    if not sp:
        return []
    rc, out, _ = run_command_safe([sp, "SPDisplaysDataType", "-json"], timeout=timeout)
    if rc == 0 and out.strip():
        return _parse_darwin_displays_json(out)
    return []


def _probe_vulkan(timeout: int = 8) -> dict[str, Any]:
    vulkaninfo = safe_which("vulkaninfo")
    if not vulkaninfo:
        return {"available": False, "instance_version": None, "devices": []}
    rc, stdout, _ = run_command_safe([vulkaninfo, "--summary"], timeout=timeout)
    if rc != 0 or not stdout:
        return {"available": True, "instance_version": None, "devices": []}

    inst_ver = None
    m_ver = re.search(r"Vulkan Instance Version:\s*([0-9.]+)", stdout)
    if m_ver:
        inst_ver = m_ver.group(1)

    devices: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in stdout.splitlines():
        stripped = line.strip()
        if re.match(r"^GPU\d+:$", stripped):
            if cur:
                devices.append(cur)
            cur = {"id": stripped.rstrip(":")}
        elif cur is not None and "=" in stripped:
            k, v = [p.strip() for p in stripped.split("=", 1)]
            if k in {"apiVersion", "driverVersion", "vendorID", "deviceID", "deviceType", "deviceName"}:
                cur[k] = v
    if cur:
        devices.append(cur)
    return {"available": True, "instance_version": inst_ver, "devices": devices}


def _detect_npus(pnp_entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for ent in pnp_entities:
        name = safe_str(ent.get("Name")) or ""
        pnp_class = safe_str(ent.get("PNPClass")) or ""
        combined = f"{name} {pnp_class}"
        if _NPU_REGEX.search(combined):
            found.append(
                {
                    "name": name,
                    "pnp_class": pnp_class,
                    "status": safe_str(ent.get("Status")),
                }
            )
    return found


def detect_wmi_4gb_cap_bug(
    dxgi_adapters: list[dict[str, Any]],
    wmi_video: list[dict[str, Any]],
) -> bool:
    """Return True if any non-software GPU has >4096 MiB in DXGI while WMI AdapterRAM caps <=4096 MiB."""
    for adapter in dxgi_adapters:
        if adapter.get("is_software"):
            continue
        dxgi_mib = safe_int(adapter.get("dedicated_vram_mib")) or 0
        if dxgi_mib <= 4096:
            continue
        aname = (adapter.get("name") or "").lower()
        for wdev in wmi_video:
            wname = (safe_str(wdev.get("Name")) or "").lower()
            wram = safe_int(wdev.get("AdapterRAM"))
            if wram is None:
                continue
            wmi_mib = wram // (1024 * 1024)
            if (aname and (aname in wname or wname in aname)) and wmi_mib <= 4096:
                return True
    return False


def probe_gpus(cim_bundle: dict[str, Any] | None = None, *, timeout: int = 15) -> dict[str, Any]:
    """Collect DXGI 64-bit adapters, NVIDIA telemetry, AMD ROCm, Apple Silicon, Vulkan, NPUs & WMI cap check."""
    result: dict[str, Any] = {
        "dxgi_adapters": [],
        "nvidia_gpus": [],
        "amd_gpus": [],
        "apple_gpus": [],
        "driver_max_cuda": None,
        "wmi_video_controllers": [],
        "wmi_4gb_cap_bug_detected": False,
        "vulkan": {"available": False, "instance_version": None, "devices": []},
        "npus": [],
        "rocm_available": False,
        "sources": [],
        "errors": [],
    }

    dxgi_adapters, dxgi_err = probe_dxgi_adapters()
    if dxgi_err:
        result["errors"].append(dxgi_err)
    if dxgi_adapters:
        result["dxgi_adapters"] = dxgi_adapters
        result["sources"].append("win32:dxgi_1.1")

    nvidia_gpus, max_cuda, nv_err = _probe_nvidia_smi(timeout=timeout)
    if nv_err:
        result["errors"].append(nv_err)
    if nvidia_gpus:
        result["nvidia_gpus"] = nvidia_gpus
        result["driver_max_cuda"] = max_cuda
        result["sources"].append("cli:nvidia-smi")

    amd_gpus, rocm_avail = _probe_amd_rocm(timeout=timeout)
    result["rocm_available"] = rocm_avail
    if amd_gpus:
        result["amd_gpus"] = amd_gpus
        result["sources"].append("cli:rocm-smi")

    apple_gpus = _probe_darwin_gpus(timeout=timeout)
    if apple_gpus:
        result["apple_gpus"] = apple_gpus
        result["sources"].append("darwin:system_profiler")

    vulkan = _probe_vulkan(timeout=timeout)
    result["vulkan"] = vulkan
    if vulkan["available"]:
        result["sources"].append("cli:vulkaninfo")

    if cim_bundle:
        wmi_video = [
            {
                "name": safe_str(v.get("Name")),
                "adapter_ram_mib_wmi32": (safe_int(v.get("AdapterRAM")) or 0) // (1024 * 1024)
                if safe_int(v.get("AdapterRAM")) is not None
                else None,
                "driver_version": safe_str(v.get("DriverVersion")),
                "video_processor": safe_str(v.get("VideoProcessor")),
            }
            for v in as_list(cim_bundle.get("video_controllers"))
        ]
        result["wmi_video_controllers"] = wmi_video
        result["wmi_4gb_cap_bug_detected"] = detect_wmi_4gb_cap_bug(
            dxgi_adapters, as_list(cim_bundle.get("video_controllers"))
        )
        result["npus"] = _detect_npus(as_list(cim_bundle.get("npu_candidates")))
        result["sources"].append("cim:Win32_VideoController")

    return result
