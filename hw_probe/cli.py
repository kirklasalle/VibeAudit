"""Headless CLI, Markdown/JSON renderer, protocol loader, and unified vibe-audit entrypoint."""

from __future__ import annotations

import argparse
import importlib.resources
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TextIO

from .compute_advisor import build_compute_advisory
from .models import (
    PACKAGE_VERSION,
    SCHEMA_VERSION,
    as_list,
    run_powershell_json,
    safe_str,
    safe_which,
    sanitize_sys_path,
)
from .probes_cpu import probe_cpu
from .probes_gpu import probe_gpus
from .probes_memory_storage import probe_memory, probe_storage
from .probes_peripherals import probe_peripherals
from .probes_runtimes import probe_runtimes
from .redaction import REDACTED_TOKEN, redact_text, sanitize_profile

_WINDOWS_BATCH_CIM_SCRIPT = (
    "$errs = @(); "
    "function SafeCim([scriptblock]$sb, [string]$label) { "
    "try { return @(& $sb) } catch { $script:errs += ($label + ': ' + $_.Exception.Message); return @() } }; "
    "@{ "
    "processors = (SafeCim { Get-CimInstance Win32_Processor -ErrorAction Stop | "
    "Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed,"
    "L2CacheSize,L3CacheSize,Architecture,DataWidth } 'Win32_Processor'); "
    "computer = (SafeCim { Get-CimInstance Win32_ComputerSystem -ErrorAction Stop | "
    "Select-Object Manufacturer,Model,HypervisorPresent,NumberOfProcessors,NumberOfLogicalProcessors } 'Win32_ComputerSystem'); "
    "video_controllers = (SafeCim { Get-CimInstance Win32_VideoController -ErrorAction Stop | "
    "Select-Object Name,AdapterRAM,DriverVersion,VideoProcessor } 'Win32_VideoController'); "
    "npu_candidates = (SafeCim { Get-CimInstance Win32_PnPEntity -Filter "
    "\"PNPClass='ComputeAccelerator' OR Name LIKE '%NPU%' OR Name LIKE '%Neural%' OR Name LIKE '%AI Boost%' "
    "OR Name LIKE '%XDNA%' OR Name LIKE '%Movidius%' OR Name LIKE '%Coral%'\" -ErrorAction Stop | "
    "Select-Object Name,PNPClass,Status } 'Win32_PnPEntity:NPU'); "
    "memory_dimms = (SafeCim { Get-CimInstance Win32_PhysicalMemory -ErrorAction Stop | "
    "Select-Object Manufacturer,Capacity,Speed,ConfiguredClockSpeed,MemoryType,SMBIOSMemoryType,"
    "DeviceLocator,BankLabel,DataWidth,TotalWidth } 'Win32_PhysicalMemory'); "
    "physical_disks = (SafeCim { Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_PhysicalDisk "
    "-ErrorAction Stop | Select-Object FriendlyName,MediaType,BusType,Size,HealthStatus } 'MSFT_PhysicalDisk'); "
    "logical_disks = (SafeCim { Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -ErrorAction Stop | "
    "Select-Object DeviceID,FileSystem,Size,FreeSpace } 'Win32_LogicalDisk'); "
    "cim_errors = $errs "
    "} | ConvertTo-Json -Depth 4 -Compress"
)


def _positive_int(value: str) -> int:
    try:
        ival = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected positive integer, got {value!r}") from exc
    if ival <= 0:
        raise argparse.ArgumentTypeError(f"Timeout must be > 0, got {ival}")
    return ival


def load_audit_protocol() -> str:
    """Load the canonical VibeAudit interactive due-diligence protocol Markdown."""
    # 1. Installed package resource (wheel / sdist install)
    try:
        res = importlib.resources.files("hw_probe._prompts").joinpath("INTERACTIVE_DUE_DILIGENCE_AUDIT.md")
        if res.is_file():
            return res.read_text(encoding="utf-8")
    except (ImportError, FileNotFoundError, ModuleNotFoundError, OSError):
        pass

    # 2. Standalone git-clone layout fallback
    repo_prompt = Path(__file__).resolve().parents[1] / "prompts" / "INTERACTIVE_DUE_DILIGENCE_AUDIT.md"
    if repo_prompt.is_file():
        return repo_prompt.read_text(encoding="utf-8")

    raise FileNotFoundError("Could not locate INTERACTIVE_DUE_DILIGENCE_AUDIT.md in package resources or prompts/.")


def collect_all_errors(profile: dict[str, Any]) -> list[str]:
    """Aggregate all top-level and nested subsystem probe error messages."""
    errs: list[str] = []
    for key in ("errors",):
        for item in as_list(profile.get(key)):
            msg = safe_str(item)
            if msg:
                errs.append(msg)
    for section in ("cpu", "gpu", "peripherals"):
        sub = profile.get(section)
        if isinstance(sub, dict):
            for item in as_list(sub.get("errors")):
                msg = safe_str(item)
                if msg:
                    errs.append(f"{section}: {msg}")
    return errs


def collect_hardware_profile(
    *,
    include_peripherals: bool = False,
    redact: bool = True,
    timeout: int = 15,
) -> dict[str, Any]:
    """Collect a unified, read-only host hardware, runtime & compute-advisory profile."""
    if timeout <= 0:
        raise ValueError(f"timeout must be a positive integer, got {timeout}")

    cim_bundle: dict[str, Any] | None = None
    batch_errors: list[str] = []

    if sys.platform == "win32":
        data, err = run_powershell_json(_WINDOWS_BATCH_CIM_SCRIPT, timeout=timeout)
        if err:
            batch_errors.append(err)
        if isinstance(data, dict):
            cim_bundle = data
            for cim_err in as_list(data.get("cim_errors")):
                msg = safe_str(cim_err)
                if msg:
                    batch_errors.append(msg)

    profile: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "redacted": redact,
        "cpu": probe_cpu(cim_bundle=cim_bundle, timeout=timeout),
        "gpu": probe_gpus(cim_bundle=cim_bundle, timeout=timeout),
        "memory": probe_memory(cim_bundle=cim_bundle, timeout=timeout),
        "storage": probe_storage(cim_bundle=cim_bundle, timeout=timeout),
        "runtimes": probe_runtimes(timeout=timeout),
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
    py_info = rt.get("python") or {}

    lines = [
        "# Host Compute & Hardware Envelope Report",
        "",
        f"- **Schema:** `v{profile.get('schema_version')}` | **Collected (UTC):** `{profile.get('collected_at_utc')}`"
        f" | **Redacted:** `{profile.get('redacted')}`",
        f"- **OS:** `{(rt.get('os') or {}).get('platform')}` | **Python:** `{py_info.get('version')}`"
        f" (`{py_info.get('pointer_bits')}-bit`)",
        "",
        "## CPU & Topology",
        f"- **Model:** {cpu.get('name') or 'Unknown'} (`{cpu.get('architecture')}`)",
        f"- **Cores / Threads:** {cpu.get('physical_cores')} physical / {cpu.get('logical_processors')} logical"
        f" | **Max Clock:** {cpu.get('max_clock_mhz')} MHz",
        f"- **Caches:** L2 `{cpu.get('l2_cache_kb')} KB` | L3 `{cpu.get('l3_cache_kb')} KB`"
        f" | **Hypervisor Present:** `{cpu.get('hypervisor_present')}`",
        f"- **ISA Highlights:** `SSE4.2={isa.get('sse4_2')}` | `AVX={isa.get('avx')}`"
        f" | `AVX2={isa.get('avx2')}` | `AVX-512F={isa.get('avx512f')}`"
        f" | `NEON={isa.get('arm_neon', isa.get('neon'))}`",
        "",
        "## GPU, Accelerators & Precision Matrix",
    ]

    if g_env.get("primary_gpu"):
        vram_label = "Unified Memory Budget" if g_env.get("unified_memory") else "True VRAM (64-bit)"
        lines.extend(
            [
                f"- **Primary GPU:** {g_env.get('primary_gpu')} (`{g_env.get('vendor')}`)",
                f"- **{vram_label}:** `{g_env.get('vram_total_mib')} MiB` total"
                f" | Safe active budget: `{g_env.get('vram_safe_active_mib')} MiB`"
                f" (reserve `{g_env.get('wddm_reserve_mib')} MiB`)",
                f"- **Architecture:** `{g_env.get('architecture')}` (`{g_env.get('sm')}`)"
                f" | **Tensor Cores:** `{g_env.get('tensor_cores')}`"
                f" | **FP16 Fast:** `{g_env.get('fp16_fast')}`"
                f" | **BF16:** `{g_env.get('bf16_native')}`"
                f" | **FP8:** `{g_env.get('fp8_native')}`"
                f" | **FA2:** `{g_env.get('flash_attention_2')}`"
                f" | **FA3:** `{g_env.get('flash_attention_3')}`"
                f" | **FA4-Capable:** `{g_env.get('flash_attention_4_capable')}`",
                f"- **WMI 4 GB Cap Bug Detected:** `{gpu.get('wmi_4gb_cap_bug_detected')}`"
                f" | **Driver Max CUDA:** `{gpu.get('driver_max_cuda')}`"
                f" | **ROCm:** `{gpu.get('rocm_available')}`"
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
    llama_rts = rt.get("local_llama_runtimes") or []
    llama_summary = ", ".join(f"`{r.get('name')}`" for r in llama_rts) if llama_rts else "None"
    pkg_summary = ", ".join(f"`{k}=={v}`" for k, v in pkgs.items()) if pkgs else "None"
    lines.extend(
        [
            "",
            "## Runtimes & Toolchains",
            f"- **CLI Tools:** {', '.join(installed_tools) if installed_tools else 'None'}",
            f"- **Local llama.cpp Runtimes:** {llama_summary}",
            f"- **Python AI/Quantum/HW Packages:** {pkg_summary}",
            "",
            "## Compute-Tier & IBM Quantum QPU Ceilings",
            f"- **Host Classification:** {((adv.get('tiers') or {}).get('local_cpu_gpu') or {}).get('status')}",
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
        hid_note = " (truncated)" if per.get("hid_truncated") else ""
        lines.extend(
            [
                "",
                "## Attached Peripherals (Opt-In)",
                f"- NICs: `{len(per.get('network_adapters') or [])}` | USB Controllers: "
                f"`{len(per.get('usb_controllers') or [])}` | USB Hubs: `{len(per.get('usb_hubs') or [])}` | "
                f"Serial/COM: `{len(per.get('serial_ports') or [])}` | Cameras: `{len(per.get('cameras') or [])}` | "
                f"HID: `{len(per.get('hid_devices') or [])}`{hid_note}",
            ]
        )

    all_errors = collect_all_errors(profile)
    if all_errors:
        lines.extend(["", "## Probe Warnings & Errors"])
        for err_msg in all_errors:
            lines.append(f"- {err_msg}")

    return "\n".join(lines) + "\n"


def _add_probe_arguments(parser: argparse.ArgumentParser) -> None:
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="Emit strict RFC 8259 JSON output (default).")
    fmt.add_argument("--markdown", action="store_true", help="Emit audit-ready Markdown summary.")
    parser.add_argument("--out", help="Write output to file path instead of stdout.")
    parser.add_argument("--peripherals", action="store_true", help="Include motherboard/BIOS/NIC/USB/COM/camera/HID.")
    parser.add_argument("--no-redact", action="store_true", help="Disable default serial/MAC/UUID/home/secret redaction.")
    parser.add_argument("--timeout", type=_positive_int, default=15, help="Per-probe subprocess timeout in seconds (>0).")
    parser.add_argument("--strict", action="store_true", help="Exit with code 2 if any subsystem probe reported errors.")


def _execute_probe_args(args: argparse.Namespace) -> int:
    profile = collect_hardware_profile(
        include_peripherals=args.peripherals,
        redact=not args.no_redact,
        timeout=args.timeout,
    )
    output = render_markdown(profile) if args.markdown else json.dumps(profile, indent=2, allow_nan=False) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    if args.strict and collect_all_errors(profile):
        return 2
    return 0


def _run_doctor() -> int:
    checks: list[tuple[str, bool, str]] = []

    # 1. Protocol asset availability
    try:
        proto = load_audit_protocol()
        checks.append(("protocol_asset", len(proto) > 1000, f"loaded ({len(proto)} chars)"))
    except Exception as exc:  # noqa: BLE001
        checks.append(("protocol_asset", False, str(exc)))

    # 2. CWD binary-hijack resistance self-check in an isolated temp dir
    hijack_blocked = False
    with tempfile.TemporaryDirectory() as td:
        bait = Path(td) / ("__vibeaudit_bait__.bat" if sys.platform == "win32" else "__vibeaudit_bait__")
        bait.write_text("@echo bait\n", encoding="utf-8")
        if sys.platform != "win32":
            bait.chmod(0o755)
        orig = os.getcwd()
        try:
            os.chdir(td)
            hijack_blocked = safe_which("__vibeaudit_bait__") is None
        finally:
            os.chdir(orig)
    checks.append(("cwd_binary_isolation", hijack_blocked, "safe_which ignores CWD executables"))

    # 3. DLP redaction self-check (multi-line PEM + embedded MAC + hf_ token)
    pem_sample = "-----BEGIN RSA PRIVATE KEY-----\nSECRET_BODY_LINE\n-----END RSA PRIVATE KEY-----"
    red_pem = redact_text(pem_sample)
    red_mac = redact_text("NIC (00:1A:2B:3C:4D:5E) down")
    red_hf = redact_text("hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456")
    dlp_ok = (
        "SECRET_BODY_LINE" not in red_pem
        and "00:1A:2B:3C:4D:5E" not in red_mac
        and "hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456" not in red_hf
        and REDACTED_TOKEN in red_pem
    )
    checks.append(("dlp_redaction", dlp_ok, "PEM body, embedded MAC & token scrubbing verified"))

    # 4. Live hardware probe & strict JSON compliance
    try:
        prof = collect_hardware_profile(include_peripherals=False, redact=True, timeout=15)
        json.dumps(prof, allow_nan=False)
        ptr_bits = (prof.get("runtimes") or {}).get("python", {}).get("pointer_bits")
        errs = collect_all_errors(prof)
        checks.append(
            (
                "live_host_probe",
                not errs,
                f"schema v{prof.get('schema_version')}, Python {ptr_bits}-bit, errors={len(errs)}",
            )
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(("live_host_probe", False, str(exc)))

    all_ok = all(ok for _, ok, _ in checks)
    sys.stdout.write(f"VibeAudit Doctor (v{PACKAGE_VERSION}, schema v{SCHEMA_VERSION})\n")
    for name, ok, detail in checks:
        mark = "PASS" if ok else "FAIL"
        sys.stdout.write(f"  [{mark}] {name}: {detail}\n")
    return 0 if all_ok else 1


def run_interactive_start(
    *,
    run_probe: bool = True,
    include_peripherals: bool = False,
    timeout: int = 15,
    out_path: str | None = None,
    input_fn: Callable[[str], str] = input,
    output_stream: TextIO | None = None,
) -> dict[str, Any]:
    """Run the immediate Stage 0.0 VibeEngineering vs. VibeCoding opening gate and interactive kickoff wizard."""
    stream = output_stream if output_stream is not None else sys.stdout

    def ask(prompt: str, default: str = "") -> str:
        try:
            raw = input_fn(prompt).strip()
        except EOFError:
            return default
        return raw if raw else default

    stream.write(f"\n=== VibeAudit Interactive Mode (v{PACKAGE_VERSION}) ===\n\n")
    stream.write("Before we begin, how would you like to work together today?\n")
    stream.write("  [1] VibeEngineering — Talk shop like a pro (direct technical Mode 1/2/3A/3B intake)\n")
    stream.write("  [2] VibeCoding      — Guided brainstorm & scaffold (plain-English goal discovery)\n\n")
    track_ans = ask("Choose track [1/2] (default: 1): ", "1").lower()
    is_vibecoding = track_ans in {"2", "vibecoding", "coding", "vibe", "scaffold", "brainstorm"}
    track = "VibeCoding" if is_vibecoding else "VibeEngineering"

    goal = ""
    acute_target = ""

    if not is_vibecoding:
        stream.write("\n--- Track A: VibeEngineering (Pro Intake) ---\n")
        mode_raw = ask("Q1 Audit Mode [1=Full Agnostic, 2=Goal-Factored, 3A=Acute, 3B=Acute+Goal] (default: 1): ", "1")
        mode = mode_raw.upper() if mode_raw.upper() in {"1", "2", "3A", "3B"} else "1"
        if mode in {"2", "3B"}:
            goal = ask("   Project Goal(s) & constraints (leave blank to defer to Stage 1.5): ", "defer goal to Stage 1.5")
        if mode in {"3A", "3B"}:
            acute_target = ask("   Acute Target(s) (files, modules, symbols, diff, or dimension): ", "")
        compute = ask("Q2 Compute Envelope [local / hybrid] (default: hybrid): ", "hybrid").lower()
        trust = ask("Q3 Trust Posture [untrusted / trusted] (default: untrusted): ", "untrusted").lower()
        confidentiality = ask("   Confidentiality [private / public] (default: private): ", "private").lower()
    else:
        stream.write("\n--- Track B: VibeCoding (Guided Brainstorm & Scaffold) ---\n")
        vision = ask("1. What are you building (or trying to fix), and what does 'working great' look like? ", "")
        scope_ans = ask("2. Full project checkup [full] or zoom into one feature/file [spot]? (default: full): ", "full").lower()
        is_spot = scope_ans.startswith("s") or scope_ans == "3"
        if is_spot:
            acute_target = ask("   Which feature, file, or bug should we zoom into? ", "")
            mode = "3B" if vision else "3A"
        else:
            mode = "2" if vision else "1"
        goal = vision or "Clarify architecture, catch critical bugs/security risks, and produce a clean next-step scaffold"

        where_ans = ask("3. Where should it run? [1=My computer, 2=Free cloud GPU (Colab), 3=Public online] (default: 1): ", "1")
        compute_map = {"1": "local", "2": "hybrid (local + Colab/Kaggle)", "3": "hybrid (production / public)"}
        compute = compute_map.get(where_ans, "hybrid")

        own_code = ask("4. Did you write/generate all of this code yourself? [yes/no] (default: no): ", "no").lower()
        trust = "trusted" if own_code in {"y", "yes"} else "untrusted"
        priv_ans = ask("5. Keep it private or share publicly? [private/public] (default: private): ", "private").lower()
        confidentiality = "public" if priv_ans.startswith("pub") else "private"

    probe_md = ""
    if run_probe:
        stream.write("\nRunning Phase 0 read-only hardware probe...\n")
        profile = collect_hardware_profile(
            include_peripherals=include_peripherals,
            redact=True,
            timeout=timeout,
        )
        probe_md = render_markdown(profile)

    brief_lines = [
        f"# VibeAudit Stage 0 Kickoff Brief (v{PACKAGE_VERSION})",
        "",
        f"- **Track:** `{track}`",
        f"- **Audit Mode:** `Mode {mode}`",
        f"- **Declared Goal:** {goal if goal else 'None (Pure Agnostic Baseline)'}",
    ]
    if acute_target:
        brief_lines.append(f"- **Acute Target (+1-Hop Boundary):** `{acute_target}`")
    brief_lines.extend(
        [
            f"- **Compute Envelope:** `{compute}`",
            f"- **Trust Posture:** `{trust}`",
            f"- **Confidentiality:** `{confidentiality}`",
            "",
            "## Next Step",
            "Provide this kickoff brief alongside `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` "
            "(or `vibe-audit prompt`) to start **Stage 1** immediately with zero ambiguity.",
        ]
    )
    if is_vibecoding:
        brief_lines.extend(
            [
                "",
                "## VibeCoding Scaffold Commitment",
                "- Runs the **exact same immutable Principal-Engineer Agnostic baseline** underneath.",
                "- Translates every finding into plain English at **Stage 1.5** and **Stage 2**.",
                "- Delivers an ordered, copy-paste-ready **Build & Fix Scaffold Playbook** in Section 10.",
            ]
        )
    if probe_md:
        brief_lines.extend(["", "---", "", probe_md.strip()])

    brief_text = "\n".join(brief_lines) + "\n"
    if out_path:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(brief_text, encoding="utf-8")
        stream.write(f"\nSaved kickoff brief to {dest}\n")
    else:
        stream.write("\n" + brief_text)

    return {
        "track": track,
        "mode": mode,
        "goal": goal,
        "acute_target": acute_target,
        "compute_envelope": compute,
        "trust": trust,
        "confidentiality": confidentiality,
        "brief": brief_text,
    }


def main(argv: list[str] | None = None) -> int:
    """Direct entrypoint for `probe.py` and `vibe-audit-probe`."""
    sanitize_sys_path(keep_dirs=(Path(__file__).resolve().parents[1],))
    parser = argparse.ArgumentParser(
        description="VibeAudit — read-only headless host hardware, accelerator & compute-tier profiler.",
    )
    _add_probe_arguments(parser)
    args = parser.parse_args(argv)
    return _execute_probe_args(args)


def vibe_audit_main(argv: list[str] | None = None) -> int:
    """Unified standalone CLI entrypoint for `vibe-audit`."""
    sanitize_sys_path(keep_dirs=(Path(__file__).resolve().parents[1],))
    parser = argparse.ArgumentParser(
        prog="vibe-audit",
        description="VibeAudit — standalone 3-mode interactive due-diligence audit suite & hardware profiler.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"VibeAudit v{PACKAGE_VERSION} (schema v{SCHEMA_VERSION})",
    )
    sub = parser.add_subparsers(dest="command")

    p_start = sub.add_parser(
        "start",
        help="Interactive kickoff wizard: asks VibeEngineering vs. VibeCoding first and builds a Stage 0 brief.",
    )
    p_start.add_argument("--no-probe", action="store_true", help="Skip Phase 0 live hardware probe during kickoff.")
    p_start.add_argument("--peripherals", action="store_true", help="Include opt-in peripherals in the Phase 0 probe.")
    p_start.add_argument("--timeout", type=_positive_int, default=15, help="Per-probe subprocess timeout in seconds (>0).")
    p_start.add_argument("--out", help="Write the generated Stage 0 Kickoff Brief Markdown to a file path.")

    p_probe = sub.add_parser("probe", help="Run the read-only headless host hardware & compute-tier probe.")
    _add_probe_arguments(p_probe)

    p_prompt = sub.add_parser("prompt", help="Print or export the 3-mode interactive due-diligence audit protocol.")
    p_prompt.add_argument("--out", help="Write the audit protocol Markdown to a file path instead of stdout.")

    sub.add_parser("doctor", help="Run read-only security, redaction, protocol, and host-probe self-diagnostics.")

    args = parser.parse_args(argv)
    if args.command == "start":
        run_interactive_start(
            run_probe=not args.no_probe,
            include_peripherals=args.peripherals,
            timeout=args.timeout,
            out_path=args.out,
        )
        return 0
    if args.command == "probe":
        return _execute_probe_args(args)
    if args.command == "prompt":
        text = load_audit_protocol()
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    if args.command == "doctor":
        return _run_doctor()

    parser.print_help()
    return 0
