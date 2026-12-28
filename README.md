<p align="center">
  <img src="assets/vibeaudit-banner.jpg" alt="VibeAudit — 3-Mode Due-Diligence, Security & Compute-Fit Audit Suite" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/kirklasalle/VibeAudit/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/release-v1.1.0-22D3EE?style=flat-square" alt="Release v1.1.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-6366F1?style=flat-square" alt="Apache-2.0 License" /></a>
  <img src="https://img.shields.io/badge/python-%E2%89%A53.10-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/dependencies-zero%20stdlib-10B981?style=flat-square" alt="Zero Dependencies" />
  <a href="https://github.com/kirklasalle/VibeAudit/wiki"><img src="https://img.shields.io/badge/docs-Wiki-0EA5E9?style=flat-square" alt="Wiki" /></a>
  <a href="https://github.com/kirklasalle/VibeAudit/discussions"><img src="https://img.shields.io/badge/community-Discussions-8B5CF6?style=flat-square" alt="Discussions" /></a>
</p>

# VibeAudit

Standalone **3-mode Principal-Engineer due-diligence, security, architecture, and hardware/compute-fit audit suite** — pairing an **interactive multi-stage audit protocol** with a **zero-dependency, hardened headless hardware & compute-tier profiler** (`vibe-audit` / `hw_probe` / `probe.py`).

- **Documentation:** [GitHub Wiki](https://github.com/kirklasalle/VibeAudit/wiki) *(source in [`docs/wiki/`](docs/wiki/))*
- **Community & Roadmap:** [GitHub Discussions](https://github.com/kirklasalle/VibeAudit/discussions)
- **Releases & Changelog:** [Releases](https://github.com/kirklasalle/VibeAudit/releases) · [CHANGELOG.md](CHANGELOG.md)
- **Security & Contributing:** [SECURITY.md](SECURITY.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [Apache-2.0 LICENSE](LICENSE)

## Layout

| Path | Purpose |
|---|---|
| `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` | **VibeAudit Interactive Due-Diligence & Compute-Fit Audit Protocol (v1.0)** — 3 composable modes (*Full Agnostic*, *Full Agnostic + Goal-Factored*, *Acute Surgical 1-Hop `3A`/`3B`*), Stage 0 Intake, Stage 1.5 Author Q&A & Pivot Gate, and Full 10-Section / Acute 6-Section deliverables. |
| `probe.py` | Zero-install top-level CLI entrypoint for the headless hardware & compute-tier probe. |
| `hw_probe/` | Pure-stdlib Python ≥3.10 hardened detection package (`cli.py`, `models.py`, `redaction.py`, `probes_cpu.py`, `probes_gpu.py`, `probes_memory_storage.py`, `probes_peripherals.py`, `probes_runtimes.py`, `compute_advisor.py`). |
| `tests/test_hw_probe.py` | Zero-dependency `unittest` suite covering security/CWD-hijack isolation, DLP redaction, CUDA SM decoding, cross-platform parsers, compute advisory math, CLI flags, and live host smoke tests. |
| `pyproject.toml` | Zero-dependency PEP 621 package bundling `hw_probe` + `prompts/` with `vibe-audit` and `vibe-audit-probe` CLI entrypoints. |
| `docs/wiki/` | Complete 8-page GitHub Wiki source plus 1-command deploy scripts (`deploy-wiki.ps1`, `deploy-wiki.sh`). |
| `.github/workflows/` | Cross-platform CI matrix (`Windows`, `Linux`, `macOS` × Python `3.10`–`3.14`) and Wiki sync automation. |
| `reports/` | Optional output directory for saved reports and probe snapshots (ignored by Git). |

## Quick Start

### 1. Run Zero-Install (Python ≥3.10 Standard Library Only)

```bash
# Audit-ready Markdown summary
python probe.py --markdown

# Strict RFC 8259 JSON (default; serial/MAC/UUID/PEM/token/home redaction ON)
python probe.py --json

# Include opt-in peripherals (motherboard, BIOS, NICs, USB, COM/serial, cameras, HID)
python probe.py --json --peripherals

# Fail with exit code 2 if any subsystem probe reports errors (CI/automation)
python probe.py --json --strict

# Save output to a file
python probe.py --json --out reports/host_profile.json
```

### 2. Install as Standalone CLI (`vibe-audit`)

```bash
pip install -e .

# Launch interactive kickoff (immediately asks: VibeEngineering vs. VibeCoding)
vibe-audit start

# Run host hardware & compute-tier probe
vibe-audit probe --markdown

# Print or export the bundled 3-mode interactive audit protocol
vibe-audit prompt
vibe-audit prompt --out audit_protocol.md

# Run built-in security, redaction, protocol & host-probe diagnostics
vibe-audit doctor
```

Set `LLAMA_CPP_DIR` if you want `hw_probe` to inspect a non-`PATH` local `llama.cpp` directory alongside `PATH` discovery.

### 3. Run the 3-Mode Interactive Due-Diligence Audit

Provide `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` (or output from `vibe-audit prompt` / `vibe-audit start`) when auditing a target repository. **Every interactive session opens immediately with one first question:**

- **`VibeEngineering` *(Talk Shop Like a Pro)*:** Direct technical Stage 0 intake (Modes `1`/`2`/`3A`/`3B`, compute/GPU/QPU envelopes, trust posture, 1-hop boundaries) with Principal-Engineer density.
- **`VibeCoding` *(Guided Brainstorm & Scaffold)*:** Friendly, plain-English goal discovery and translation into concrete engineering criteria, plain-English takeaways on every finding, and an actionable **Build & Fix Scaffold Playbook** — backed by the **exact same immutable Agnostic audit engine underneath**.

**Objective Agnostic discovery is always the immutable baseline.**

- **Mode 1 — Full Agnostic *(Default)*:** Whole-project, zero-bias first-principles due diligence.
- **Mode 2 — Full Agnostic + Biased (Goal-Factored):** Completes the immutable Agnostic Baseline first, then applies declared Project Goal(s) as a segregated **Goal-Factoring Overlay** (Dual Verdicts + Verdict Delta, `GOAL-BLOCKER / DEGRADER / NEUTRAL / ACCELERATOR` tags, and *Goal-Critical Path* vs. *General Engineering Hygiene* roadmap).
- **Mode 3 — Acute Surgical (`3A` Agnostic / `3B` Goal-Factored):** 100%-exhaustive line-by-line deep dive on specific files, modules, symbols, PR diffs, dimensions, or hypotheses plus a mandatory **1-hop boundary map**.

**Interactive Stages:** **Stage 0.0** (`VibeEngineering` vs. `VibeCoding` Opening Gate) → **Stage 0** (Adaptive Intake) → **Stage 1** (Phase 0 Host Probe + Deep Multi-Layer Audit + R&D Novelty Register) → **Stage 1.5** (Author Q&A & Pivot Gate: Finalize / Inject Goal / Acute Zoom-In) → **Stage 2** (Re-Verification & Full 10-Section or Acute 6-Section Deliverable).

### 4. Run Tests

```bash
# Zero-dependency standard library runner
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v

# Or with pytest (if installed)
PYTHONDONTWRITEBYTECODE=1 pytest
```

## Cross-Platform Capability Matrix

| Capability | Windows | Linux | macOS |
|---|---|---|---|
| CPU topology, caches & ISA flags | Win32 `IsProcessorFeaturePresent` + CIM (`AVX2`, `AVX-512F`, `ARM NEON=19`, `SVE`) | `/proc/cpuinfo` (`asimd`→`neon`, `AVX2`/`AVX-512`/`AMX`) + `lscpu -J` (`LC_ALL=C`) | `sysctl` (cores, L2/L3, clock, HV, x86/Apple ARM ISA) |
| GPU & true 64-bit VRAM | 64-bit DXGI 1.1 (`ctypes`, flags WMI 4 GiB cap bug) + `nvidia-smi` + Vulkan + NPU | `nvidia-smi` + AMD `rocm-smi`/`amd-smi` + Vulkan | `system_profiler SPDisplaysDataType` (Apple Silicon unified memory + discrete) |
| Memory capacity & swap | `GlobalMemoryStatusEx` + CIM DIMMs/DDR/ECC/BW | `/proc/meminfo` | `sysctl hw.memsize` + `vm_stat` + `vm.swapusage` |
| Physical storage (`NVMe`/`SSD`/`HDD`) | CIM `MSFT_PhysicalDisk` + `Win32_LogicalDisk` | `lsblk -J` + `/sys/block` fallback + `shutil.disk_usage` | `system_profiler SPNVMeDataType/SPSerialATADataType` + `shutil.disk_usage` |
| Opt-in `--peripherals` | CIM (baseboard, BIOS, NICs, audio, USB, COM, cameras) + optional `hidapi` | `lsusb` + optional `hidapi` | `system_profiler SPUSBDataType` + optional `hidapi` |
| Security & DLP Redaction | Hardened (`safe_which`, System32 PowerShell, temp `cwd`, `sys.path` guard, full PEM/MAC/token DLP) | Hardened (`safe_which`, temp `cwd`, `sys.path` guard, full PEM/MAC/token DLP) | Hardened (`safe_which`, temp `cwd`, `sys.path` guard, full PEM/MAC/token DLP) |
| Compute-Tier & IBM QPU Advisor | Full (Local, Colab/Kaggle, Paid Cloud GPU/CPU, IBM QPU statevector math) | Full | Full (including Apple unified-memory awareness) |
