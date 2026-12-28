"""Headless CLI and Markdown/JSON renderer for hw_probe."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .compute_advisor import build_compute_advisory
from .models import SCHEMA_VERSION, run_powershell_json
from .probes_cpu import probe_cpu
from .probes_gpu import probe_gpus
from .probes_memory_storage import probe_memory, probe_storage
from .probes_peripherals import probe_peripherals
from .probes_runtimes import probe_runtimes
from .redaction import sanitize_profile

_WINDOWS_BATCH_CIM_SCRIPT = (
    "@{ "
    "processors = @(Get-CimInstance Win32_Processor | "
    "Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed,"
    "L2CacheSize,L3CacheSize,Architecture,DataWidth); "
    "computer = (Get-CimInstance Win32_ComputerSystem | "
    "Select-Object Manufacturer,Model,HypervisorPresent,NumberOfProcessors,NumberOfLogicalProcessors); "
    "video_controllers = @(Get-CimInstance Win32_VideoController | "
    "Select-Object Name,AdapterRAM,DriverVersion,VideoProcessor); "
    "npu_candidates = @(Get-CimInstance Win32_PnPEntity -Filter "
    "\"PNPClass='ComputeAccelerator' OR Name LIKE '%NPU%' OR Name LIKE '%Neural%' OR Name LIKE '%AI Boost%' "
    "OR Name LIKE '%XDNA%' OR Name LIKE '%Movidius%' OR Name LIKE '%Coral%'\" | "
    "Select-Object Name,PNPClass,Status); "
    "memory_dimms = @(Get-CimInstance Win32_PhysicalMemory | "
    "Select-Object Manufacturer,Capacity,Speed,ConfiguredClockSpeed,MemoryType,SMBIOSMemoryType,"
    "DeviceLocator,BankLabel,DataWidth,TotalWidth); "
    "physical_disks = @(Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_PhysicalDisk | "
    "Select-Object FriendlyName,MediaType,BusType,Size,HealthStatus); "
    "logical_disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | "
    "Select-Object DeviceID,FileSystem,Size,FreeSpace) "
    "} | ConvertTo-Json -Depth 4 -Compress"
)


def collect_hardware_profile(
    *,
    include_peripherals: bool = False,
    redact: bool = True,
    timeout: int = 15,
) -> dict[str, Any]:
    """Collect a unified, read-only host hardware, runtime & compute-advisory profile."""
    cim_bundle: dict[str, Any] | None = None
    batch_errors: list[str] = []

    if sys.platform == "win32":
        data, err = run_powershell_json(_WINDOWS_BATCH_CIM_SCRIPT, timeout=timeout)
        if err:
            batch_errors.append(err)
        if isinstance(data, dict):
            cim_bundle = data

    profile: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "redacted": redact,
        "cpu": probe_cpu(cim_bundle=cim_bundle, timeout=timeout),
        "gpu": probe_gpus(cim_bundle=cim_bundle, timeout=min(timeout, 10)),
        "memory": probe_memory(cim_bundle=cim_bundle),
        "storage": probe_storage(cim_bundle=cim_bundle),
        "runtimes": probe_runtimes(),
        "errors": batch_errors,
    }

    if include_peripherals:
        profile["peripherals"] = probe_peripherals(timeout=timeout)

    profile["compute_advisory"] = build_compute_advisory(profile)
    return sanitize_profile(profile, redact=redact)


def render_markdown(profile: dict[str, Any]) -> str:
    """Render a concise, audit-ready Markdown summary of the collected hardware profile."""
    cpu = profile.get("cpu") or {}
    mem = profile.get("memory") or {}
    gpu = profile.get("gpu") or {}
    storage = profile.get("storage") or {}
    rt = profile.get("runtimes") or {}
    adv = profile.get("compute_advisory") or {}
    g_env = adv.get("local_gpu_envelope") or {}
    qpu = (adv.get("tiers") or {}).get("ibm_quantum_qpu") or {}
    sv = qpu.get("local_classical_statevector_ceiling") or {}
    isa = cpu.get("isa_flags") or {}

    lines = [
        "# Host Compute & Hardware Envelope Report",
        "",
        f"- **Schema:** `v{profile.get('schema_version')}` | **Collected (UTC):** `{profile.get('collected_at_utc')}`"
        f" | **Redacted:** `{profile.get('redacted')}`",
        f"- **OS:** `{(rt.get('os') or {}).get('platform')}` | **Python:** `{(rt.get('python') or {}).get('version')}`",
        "",
        "## CPU & Topology",
        f"- **Model:** {cpu.get('name') or 'Unknown'} (`{cpu.get('architecture')}`)",
        f"- **Cores / Threads:** {cpu.get('physical_cores')} physical / {cpu.get('logical_processors')} logical"
        f" | **Max Clock:** {cpu.get('max_clock_mhz')} MHz",
        f"- **Caches:** L2 `{cpu.get('l2_cache_kb')} KB` | L3 `{cpu.get('l3_cache_kb')} KB`"
        f" | **Hypervisor Present:** `{cpu.get('hypervisor_present')}`",
        f"- **ISA Highlights:** `SSE4.2={isa.get('sse4_2')}` | `AVX={isa.get('avx')}`"
        f" | `AVX2={isa.get('avx2')}` | `AVX-512F={isa.get('avx512f')}`",
        "",
        "## GPU, Accelerators & Precision Matrix",
    ]

    if g_env.get("primary_gpu"):
        lines.extend(
            [
                f"- **Primary GPU:** {g_env.get('primary_gpu')} (`{g_env.get('vendor')}`)",
                f"- **True VRAM (64-bit):** `{g_env.get('vram_total_mib')} MiB` total"
                f" | Safe active budget: `{g_env.get('vram_safe_active_mib')} MiB`"
                f" (reserve `{g_env.get('wddm_reserve_mib')} MiB`)",
                f"- **Architecture:** `{g_env.get('architecture')}` (`{g_env.get('sm')}`)"
                f" | **Tensor Cores:** `{g_env.get('tensor_cores')}`"
                f" | **FP16 Fast:** `{g_env.get('fp16_fast')}`"
                f" | **BF16:** `{g_env.get('bf16_native')}`"
                f" | **FP8:** `{g_env.get('fp8_native')}`"
                f" | **FA2:** `{g_env.get('flash_attention_2')}`"
                f" | **FA3:** `{g_env.get('flash_attention_3')}`",
                f"- **WMI 4 GB Cap Bug Detected:** `{gpu.get('wmi_4gb_cap_bug_detected')}`"
                f" | **Driver Max CUDA:** `{gpu.get('driver_max_cuda')}`"
                f" | **Vulkan:** `{(gpu.get('vulkan') or {}).get('instance_version')}`",
            ]
        )
    else:
        lines.append("- **Primary GPU:** None detected (CPU-only host)")

    npus = gpu.get("npus") or []
    lines.append(f"- **NPUs / Compute Accelerators:** {len(npus)} detected")

    lines.extend(
        [
            "",
            "## Memory Subsystem",
            f"- **RAM:** `{mem.get('total_gib')} GiB` total | `{mem.get('available_gib')} GiB` available"
            f" | Load: `{mem.get('memory_load_pct')}%`",
            f"- **Layout:** `{mem.get('ddr_generation')}` @ `{mem.get('configured_speed_mts')} MT/s`"
            f" | Channels (est.): `{mem.get('estimated_channels')}`"
            f" | Peak BW (est.): `{mem.get('estimated_peak_bandwidth_gbs')} GB/s`"
            f" | ECC: `{mem.get('ecc_detected')}`",
            "",
            "## Storage Physics",
        ]
    )
    for d in storage.get("physical_disks") or []:
        lines.append(
            f"- `{d.get('name')}` — **{d.get('media_type')}** via `{d.get('bus_type')}`"
            f" ({d.get('size_gib')} GiB, Health: `{d.get('health')}`)"
        )
    vols = storage.get("volumes") or []
    if vols:
        vol_str = " | ".join(f"`{v.get('mount')}` {v.get('free_gib')}/{v.get('total_gib')} GiB free" for v in vols)
        lines.append(f"- **Volumes:** {vol_str}")

    tools = rt.get("cli_tools") or {}
    installed_tools = [
        f"`{k}`" + (f" ({v['version']})" if v.get("version") else "")
        for k, v in tools.items()
        if v.get("installed")
    ]
    pkgs = rt.get("python_packages") or {}
    lines.extend(
        [
            "",
            "## Runtimes & Toolchains",
            f"- **CLI Tools:** {', '.join(installed_tools) if installed_tools else 'None'}",
            f"- **Python AI/Quantum/HW Packages:** "
            f"{', '.join(f'`{k}=={v}`' for k, v in pkgs.items()) if pkgs else 'None'}",
            "",
            "## Compute-Tier & IBM Quantum QPU Ceilings",
            f"- **Local Classical Statevector Ceiling (75% RAM):** "
            f"`{sv.get('ram_complex128_qubits_total_75pct')}` qubits (`complex128`) / "
            f"`{sv.get('ram_complex64_qubits_total_75pct')}` qubits (`complex64`)",
            f"- **Local GPU Statevector Ceiling (safe VRAM):** "
            f"`{sv.get('gpu_complex128_qubits_safe_vram')}` qubits (`complex128`) / "
            f"`{sv.get('gpu_complex64_qubits_safe_vram')}` qubits (`complex64`)",
            f"- **Colab / Kaggle Escalation Likely (modern ML):** "
            f"`{((adv.get('tiers') or {}).get('colab_kaggle_gpu') or {}).get('escalation_likely_for_modern_ml')}`",
            f"- **Paid Cloud GPU Escalation Likely (BF16 training):** "
            f"`{((adv.get('tiers') or {}).get('paid_cloud_gpu') or {}).get('escalation_likely_for_bf16_training')}`",
        ]
    )

    constraints = ((adv.get("tiers") or {}).get("local_cpu_gpu") or {}).get("constraints") or []
    if constraints:
        lines.append("- **Key Local Constraints:**")
        for c in constraints:
            lines.append(f"  - {c}")

    if "peripherals" in profile:
        per = profile["peripherals"]
        lines.extend(
            [
                "",
                "## Attached Peripherals (Opt-In)",
                f"- NICs: `{len(per.get('network_adapters') or [])}` | USB Controllers: "
                f"`{len(per.get('usb_controllers') or [])}` | USB Hubs: `{len(per.get('usb_hubs') or [])}` | "
                f"Serial/COM: `{len(per.get('serial_ports') or [])}` | Cameras: `{len(per.get('cameras') or [])}` | "
                f"HID: `{len(per.get('hid_devices') or [])}`",
            ]
        )

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="VibeAudit — read-only headless host hardware, accelerator & compute-tier profiler.",
    )
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="Emit JSON output (default).")
    fmt.add_argument("--markdown", action="store_true", help="Emit audit-ready Markdown summary.")
    parser.add_argument("--out", help="Write output to file path instead of stdout.")
    parser.add_argument("--peripherals", action="store_true", help="Include motherboard/BIOS/NIC/USB/COM/camera/HID.")
    parser.add_argument("--no-redact", action="store_true", help="Disable default serial/MAC/UUID/home redaction.")
    parser.add_argument("--timeout", type=int, default=15, help="Per-probe subprocess timeout in seconds.")

    args = parser.parse_args(argv)
    profile = collect_hardware_profile(
        include_peripherals=args.peripherals,
        redact=not args.no_redact,
        timeout=args.timeout,
    )

    output = render_markdown(profile) if args.markdown else json.dumps(profile, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    return 0
