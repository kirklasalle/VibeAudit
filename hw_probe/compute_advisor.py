"""Deterministic compute-envelope sizing & escalation advisor (Local, Colab, Cloud, IBM QPU)."""

from __future__ import annotations

import math
from typing import Any

# Reserve 1024 MiB on single-GPU Windows desktops for WDDM compositor & display stability.
DEFAULT_WDDM_RESERVE_MIB = 1024
RAM_SAFE_FRACTION = 0.75


def max_statevector_qubits(available_bytes: int | None, bytes_per_amplitude: int) -> int:
    """Return max dense quantum statevector qubit count fitting in available_bytes."""
    if not available_bytes or available_bytes < bytes_per_amplitude:
        return 0
    return int(math.floor(math.log2(available_bytes / bytes_per_amplitude)))


def _select_primary_gpu(gpu_info: dict[str, Any], ram_total_bytes: int = 0) -> dict[str, Any] | None:
    nvidia = gpu_info.get("nvidia_gpus") or []
    amd_rocm = gpu_info.get("amd_gpus") or []
    apple = gpu_info.get("apple_gpus") or []
    dxgi = [a for a in (gpu_info.get("dxgi_adapters") or []) if not a.get("is_software")]

    if nvidia:
        best_nv = max(nvidia, key=lambda g: g.get("vram_total_mib") or 0)
        dxgi_vram = None
        nv_name = (best_nv.get("name") or "").lower()
        for a in dxgi:
            aname = (a.get("name") or "").lower()
            if nv_name and (nv_name in aname or aname in nv_name):
                dxgi_vram = a.get("dedicated_vram_mib")
                break
        total_mib = best_nv.get("vram_total_mib") or dxgi_vram or 0
        free_mib = best_nv.get("vram_free_mib")
        return {
            "name": best_nv.get("name"),
            "vendor": "NVIDIA",
            "vram_total_mib": total_mib,
            "dxgi_vram_mib": dxgi_vram,
            "vram_free_mib": free_mib,
            "unified_memory": False,
            "capabilities": best_nv.get("capabilities") or {},
            "pcie_gen_max": best_nv.get("pcie_gen_max"),
            "pcie_width_max": best_nv.get("pcie_width_max"),
            "power_limit_w": best_nv.get("power_limit_w"),
            "driver_max_cuda": best_nv.get("driver_max_cuda") or gpu_info.get("driver_max_cuda"),
        }

    if amd_rocm:
        best_amd = max(amd_rocm, key=lambda g: g.get("vram_total_mib") or 0)
        return {
            "name": best_amd.get("name"),
            "vendor": "AMD",
            "vram_total_mib": best_amd.get("vram_total_mib") or 0,
            "dxgi_vram_mib": None,
            "vram_free_mib": best_amd.get("vram_free_mib"),
            "unified_memory": False,
            "capabilities": None,
            "pcie_gen_max": None,
            "pcie_width_max": None,
            "power_limit_w": None,
            "driver_max_cuda": None,
        }

    if apple:
        best_mac = apple[0]
        is_unified = bool(best_mac.get("unified_memory"))
        # macOS allows ~75% of unified memory for Metal/MPS allocations when dedicated VRAM is absent.
        vram_mib = best_mac.get("vram_total_mib")
        if not vram_mib and is_unified and ram_total_bytes:
            vram_mib = int((ram_total_bytes * RAM_SAFE_FRACTION) // (1024 * 1024))
        return {
            "name": best_mac.get("name"),
            "vendor": best_mac.get("vendor") or "Apple",
            "vram_total_mib": vram_mib or 0,
            "dxgi_vram_mib": None,
            "vram_free_mib": None,
            "unified_memory": is_unified,
            "capabilities": None,
            "pcie_gen_max": None,
            "pcie_width_max": None,
            "power_limit_w": None,
            "driver_max_cuda": None,
        }

    if dxgi:
        best_dx = max(dxgi, key=lambda a: a.get("dedicated_vram_mib") or 0)
        return {
            "name": best_dx.get("name"),
            "vendor": best_dx.get("vendor"),
            "vram_total_mib": best_dx.get("dedicated_vram_mib") or 0,
            "dxgi_vram_mib": best_dx.get("dedicated_vram_mib") or 0,
            "vram_free_mib": None,
            "unified_memory": False,
            "capabilities": None,
            "pcie_gen_max": None,
            "pcie_width_max": None,
            "power_limit_w": None,
            "driver_max_cuda": None,
        }

    return None


def _derive_local_status(primary_gpu: dict[str, Any] | None, gpu_total_mib: int, gpu_caps: dict[str, Any] | None) -> str:
    if not primary_gpu:
        return "CPU-only host; suitable for audits, builds, classical workloads & CPU-bound simulations"
    if primary_gpu.get("unified_memory"):
        return "Apple Silicon unified-memory workstation; suitable for Metal/MLX inference & local development"
    if gpu_total_mib >= 49152:
        return "High-capacity local GPU workstation/server; suitable for large-model inference, fine-tuning & large simulations"
    if gpu_total_mib >= 16384:
        if gpu_caps is None or gpu_caps.get("tensor_cores"):
            return "Capable local ML/compute workstation; suitable for 7B-32B quantized inference, LoRA fine-tuning & medium simulations"
        return "High-VRAM legacy GPU workstation; suitable for FP32 compute, audits & moderate inference"
    if gpu_total_mib >= 8192:
        return "Mid-range local GPU workstation; suitable for dev, audits, 7B-8B quantized inference & small fine-tunes"
    return "Entry-tier local GPU workstation; suitable for lightweight dev, audits, <=3B-4B quantized inference & small sims"


def build_compute_advisory(profile: dict[str, Any]) -> dict[str, Any]:
    """Derive quantified local ceilings and escalation thresholds across Local/Colab/Cloud/IBM QPU."""
    cpu = profile.get("cpu") or {}
    mem = profile.get("memory") or {}
    storage = profile.get("storage") or {}
    gpu_info = profile.get("gpu") or {}
    runtimes = profile.get("runtimes") or {}
    os_system = (runtimes.get("os") or {}).get("system") or ""

    isa = cpu.get("isa_flags") or {}
    phys_cores = cpu.get("physical_cores") or 0
    logical_threads = cpu.get("logical_processors") or 0
    ram_total_bytes = mem.get("total_bytes") or 0
    ram_avail_bytes = mem.get("available_bytes") or ram_total_bytes
    safe_ram_total_bytes = int(ram_total_bytes * RAM_SAFE_FRACTION)
    safe_ram_avail_bytes = int(ram_avail_bytes * RAM_SAFE_FRACTION)

    sv_ram_c128_max = max_statevector_qubits(safe_ram_total_bytes, 16)
    sv_ram_c64_max = max_statevector_qubits(safe_ram_total_bytes, 8)
    sv_ram_c128_live = max_statevector_qubits(safe_ram_avail_bytes, 16)

    primary_gpu = _select_primary_gpu(gpu_info, ram_total_bytes=ram_total_bytes)
    gpu_total_mib = primary_gpu["vram_total_mib"] if primary_gpu else 0
    gpu_caps: dict[str, Any] | None = primary_gpu.get("capabilities") if primary_gpu else None
    is_nvidia = bool(primary_gpu and primary_gpu.get("vendor") == "NVIDIA" and isinstance(gpu_caps, dict))

    reserve_mib = DEFAULT_WDDM_RESERVE_MIB if (os_system == "Windows" and gpu_total_mib > 0) else 0
    gpu_safe_active_mib = max(0, gpu_total_mib - reserve_mib)
    gpu_safe_bytes = gpu_safe_active_mib * 1024 * 1024

    sv_gpu_c128 = max_statevector_qubits(gpu_safe_bytes, 16)
    sv_gpu_c64 = max_statevector_qubits(gpu_safe_bytes, 8)

    local_constraints: list[str] = []
    if primary_gpu:
        if gpu_total_mib <= 4096:
            local_constraints.append(
                f"Low VRAM ceiling ({gpu_total_mib} MiB total; ~{gpu_safe_active_mib} MiB safe active after reserve)."
            )
        if is_nvidia and gpu_caps is not None:
            if not gpu_caps.get("tensor_cores"):
                local_constraints.append(
                    f"No Tensor Cores ({gpu_caps.get('architecture', 'legacy')} / {gpu_caps.get('sm')}); "
                    "no native BF16/FP8 or FlashAttention-2."
                )
            elif not gpu_caps.get("bf16_native"):
                local_constraints.append(
                    f"No native BF16/FlashAttention-2 ({gpu_caps.get('architecture')} / {gpu_caps.get('sm')})."
                )
    else:
        local_constraints.append("No discrete GPU detected; workloads are CPU-only.")

    if isa and ("avx512f" in isa) and not isa.get("avx512f"):
        local_constraints.append("No AVX-512 support on host CPU (AVX2=" + str(bool(isa.get("avx2"))) + ").")
    if (storage.get("physical_disks") or []) and not storage.get("has_nvme"):
        local_constraints.append("No NVMe storage detected; large model/checkpoint paging limited by SATA/USB I/O.")

    # Vendor-aware escalation triggers: never misclassify high-VRAM non-NVIDIA GPUs (e.g. MI300X, Apple Max/Ultra)
    # solely because CUDA SM flags are unavailable.
    if not primary_gpu:
        needs_modern_gpu = True
        needs_bf16_cloud = True
    elif is_nvidia and gpu_caps is not None:
        needs_modern_gpu = (gpu_total_mib < 16384) or (not gpu_caps.get("tensor_cores"))
        needs_bf16_cloud = (gpu_total_mib < 24576) or (not gpu_caps.get("bf16_native"))
    else:
        needs_modern_gpu = gpu_total_mib < 16384
        needs_bf16_cloud = gpu_total_mib < 24576

    pkgs = runtimes.get("python_packages") or {}
    qiskit_installed = bool(pkgs.get("qiskit") or pkgs.get("qiskit_ibm_runtime"))
    next_gpu_qubit = sv_gpu_c128 + 1 if sv_gpu_c128 > 0 else 28

    tiers = {
        "local_cpu_gpu": {
            "status": _derive_local_status(primary_gpu, gpu_total_mib, gpu_caps),
            "best_for": [
                f"CPU workloads fitting within {phys_cores} physical / {logical_threads} logical cores "
                f"and ~{round(safe_ram_avail_bytes / (1024**3), 1)} GiB safe free RAM",
                f"GPU inference/compute within ~{gpu_safe_active_mib} MiB safe VRAM"
                if primary_gpu
                else "Pure CPU workloads only (no discrete GPU)",
                f"Exact classical quantum statevector simulation up to {sv_ram_c128_max} qubits (complex128 RAM) "
                f"or {sv_gpu_c128} qubits (complex128 GPU)"
                if primary_gpu
                else f"Exact classical quantum statevector simulation up to {sv_ram_c128_max} qubits (complex128 RAM)",
            ],
            "constraints": local_constraints,
        },
        "colab_kaggle_gpu": {
            "recommended_when": [
                "Model/batch VRAM exceeds local safe ceiling "
                f"(>{gpu_safe_active_mib} MiB) up to 16 GB (T4 sm_75) or 24 GB (L4 sm_89)",
                "Fast prototyping requiring Tensor Cores (FP16/INT8 on T4; BF16/FP8/FA2 on L4)",
                "Short interactive runs (<4-8 hours) without persistent production SLA",
            ],
            "escalation_likely_for_modern_ml": needs_modern_gpu,
        },
        "paid_cloud_gpu": {
            "recommended_when": [
                "VRAM >24 GB (L40S 48 GB, A100 80 GB sm_80, H100 80 GB sm_90, B200)",
                "Sustained BF16/FP8 training, fine-tuning, FlashAttention-2/3/4, or NVLink multi-GPU",
                f"GPU statevector/tensor-network simulations at {next_gpu_qubit}+ qubits "
                "(e.g., 30-34 qubits via cuStateVec/A100-H100)",
            ],
            "escalation_likely_for_bf16_training": needs_bf16_cloud,
        },
        "paid_cloud_cpu_high_ram": {
            "recommended_when": [
                f"Working set exceeds host RAM (>{mem.get('total_gib') or 0} GiB)",
                "Wide parallel CPU builds, Monte Carlo, or MPS/tensor-network solvers needing 32-128+ cores "
                "or AVX-512/AMX",
            ],
        },
        "ibm_quantum_qpu": {
            "qiskit_stack_detected": qiskit_installed,
            "local_classical_statevector_ceiling": {
                "ram_complex128_qubits_total_75pct": sv_ram_c128_max,
                "ram_complex64_qubits_total_75pct": sv_ram_c64_max,
                "ram_complex128_qubits_live_avail_75pct": sv_ram_c128_live,
                "gpu_complex128_qubits_safe_vram": sv_gpu_c128,
                "gpu_complex64_qubits_safe_vram": sv_gpu_c64,
            },
            "classical_simulators_dominate_when": [
                f"Non-Clifford circuits <= {sv_ram_c128_max} qubits (exact dense statevector fits in local RAM)",
                "Clifford-dominated circuits (stabilizer simulation scales polynomially to 1000+ qubits)",
                "Shallow or low-entanglement circuits tractable with MPS/tensor-network simulators",
            ],
            "qpu_justified_when": [
                "Hardware noise characterization, readout/gate calibration, or error-mitigation validation",
                "Native heavy-hex coupling transpilation & circuit-depth benchmarking on "
                "IBM Eagle/Heron/Nighthawk QPUs",
                "High-entanglement non-Clifford circuits (~35-50+ qubits) beyond exact classical memory ceilings",
            ],
            "pre_spend_audit_checklist": [
                "Verify 2-qubit gate count & transpiled depth vs. device coherence and EPLG error budget",
                "Check qubit-ordering endianness (Qiskit little-endian) against mathematical spec",
                "Account for error-mitigation shot multiplier (TREX / ZNE / PEC) in QPU-second cost",
                "Prefer Qiskit Runtime SamplerV2/EstimatorV2 batching and set explicit QPU execution budgets",
            ],
        },
    }

    return {
        "local_cpu_envelope": {
            "physical_cores": phys_cores or None,
            "logical_processors": logical_threads or None,
            "avx2": isa.get("avx2") if "avx2" in isa else None,
            "avx512f": isa.get("avx512f") if "avx512f" in isa else None,
            "estimated_peak_ram_bw_gbs": mem.get("estimated_peak_bandwidth_gbs"),
            "safe_ram_avail_gib": round(safe_ram_avail_bytes / (1024**3), 2) if safe_ram_avail_bytes else None,
        },
        "local_gpu_envelope": {
            "primary_gpu": primary_gpu["name"] if primary_gpu else None,
            "vendor": primary_gpu["vendor"] if primary_gpu else None,
            "unified_memory": primary_gpu["unified_memory"] if primary_gpu else False,
            "vram_total_mib": gpu_total_mib if primary_gpu else None,
            "vram_safe_active_mib": gpu_safe_active_mib if primary_gpu else None,
            "wddm_reserve_mib": reserve_mib,
            "sm": gpu_caps.get("sm") if is_nvidia and gpu_caps else None,
            "architecture": gpu_caps.get("architecture") if is_nvidia and gpu_caps else None,
            "tensor_cores": bool(gpu_caps.get("tensor_cores")) if is_nvidia and gpu_caps else None,
            "fp16_fast": bool(gpu_caps.get("fp16_fast")) if is_nvidia and gpu_caps else None,
            "bf16_native": bool(gpu_caps.get("bf16_native")) if is_nvidia and gpu_caps else None,
            "fp8_native": bool(gpu_caps.get("fp8_native")) if is_nvidia and gpu_caps else None,
            "flash_attention_2": bool(gpu_caps.get("flash_attention_2")) if is_nvidia and gpu_caps else None,
            "flash_attention_3": bool(gpu_caps.get("flash_attention_3")) if is_nvidia and gpu_caps else None,
            "flash_attention_4_capable": bool(gpu_caps.get("flash_attention_4_capable"))
            if is_nvidia and gpu_caps
            else None,
        },
        "tiers": tiers,
    }
