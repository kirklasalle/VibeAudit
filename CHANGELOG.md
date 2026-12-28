# Changelog

All notable changes to **VibeAudit** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and VibeAudit adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] — 2026-12-28

### Added
- **Immediate Stage 0.0 Opening Gate (`VibeEngineering` vs. `VibeCoding`):**
  - Every interactive audit session now opens immediately with a single first question letting the user choose between **`VibeEngineering`** *(talk shop like a pro — direct technical Q1–Q4 intake)* and **`VibeCoding`** *(guided plain-English brainstorming, goal translation, jargon-free finding takeaways, and an actionable Build & Fix Scaffold Playbook in Section 10)* while preserving the **100% identical immutable Agnostic audit engine underneath**.
- **Interactive CLI Kickoff Wizard (`vibe-audit start`):**
  - Asks `VibeEngineering` vs. `VibeCoding` immediately in the terminal, branches into the matching intake flow, optionally runs the Phase 0 read-only hardware probe (`--no-probe` to skip), and outputs or writes (`--out`) a ready-to-run Stage 0 Kickoff Brief.
- **Clean Package vs. Schema Version Separation:**
  - Separated `PACKAGE_VERSION` (`1.1.0`) from hardware profile JSON `SCHEMA_VERSION` (`1.0.0`, 100% backward-compatible).
- **Automated Regression Tests:** Added end-to-end tests verifying the Stage 0.0 protocol opening gate and both `VibeEngineering` and `VibeCoding` CLI kickoff tracks.

## [1.0.0] — 2026-12-28

### Added
- **3-Mode Interactive Due-Diligence & Compute-Fit Audit Protocol (`prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md`):**
  - **Mode 1 — Full Agnostic *(Default)*:** Immutable first-principles baseline audit across correctness, adversarial security (`[KNOWN]` and `[EMERGENT/UNKNOWN]`), architecture, performance physics, hardware/compute-tier fit, doc drift, and novelty/R&D continuity.
  - **Mode 2 — Full Agnostic + Goal-Factored:** Segregated Goal-Factoring Overlay delivering Dual Verdicts, explicit Verdict Delta, 4-state Goal Impact tags (`GOAL-BLOCKER`, `GOAL-DEGRADER`, `GOAL-NEUTRAL`, `GOAL-ACCELERATOR`), and separated *Goal-Critical Path* vs. *General Engineering Hygiene* roadmaps.
  - **Mode 3 — Acute Surgical (`3A`/`3B`):** 100% exhaustive line-by-line inspection of targeted modules/diffs/dimensions plus mandatory 1-hop boundary map.
  - **4-Stage Interactive Workflow:** Stage 0 Intake → Stage 1 Phase 0 Probe & Deep Audit → Stage 1.5 Author Q&A & Pivot Gate → Stage 2 Independent Re-Verification & Full 10-Section / Acute 6-Section Deliverable.
- **Unified Standalone CLI (`vibe-audit`) & Zero-Install Entrypoint (`probe.py`):**
  - `vibe-audit probe` (`--json`, `--markdown`, `--peripherals`, `--no-redact`, `--timeout`, `--strict`, `--out`)
  - `vibe-audit prompt` (prints or exports the bundled canonical audit protocol via `importlib.resources`)
  - `vibe-audit doctor` (built-in self-diagnostics verifying protocol bundling, CWD binary isolation, DLP redaction, and live host probe)
- **Cross-Platform, Zero-Dependency Silicon Profiler (`hw_probe/`):**
  - **CPU & ISA:** Win32 `IsProcessorFeaturePresent` (`PF_ARM_NEON=19`, `PF_ARM_V8=29`, `AVX2`, `AVX-512F`, `SVE`) + CIM, Linux `/proc/cpuinfo` (`asimd`→`neon`) + `lscpu -J` (`LC_ALL=C`), and macOS `sysctl`.
  - **GPU & VRAM:** Pure-`ctypes` 64-bit DXGI 1.1 COM vtable traversal (flagging Win32 32-bit WMI 4 GiB cap bug & 32-bit Python truncation), concurrent `nvidia-smi` with tuple-based CUDA SM precision matrix (Pascal → Blackwell FA3/FA4), AMD ROCm (`rocm-smi`/`amd-smi`), Apple Silicon `system_profiler` unified-memory detection, Vulkan, and NPU detection.
  - **Memory & Storage:** Win32 `GlobalMemoryStatusEx` + CIM DIMM/DDR/ECC/bandwidth, Linux `/proc/meminfo` + `lsblk`/`/sys/block` NVMe/SSD detection, and macOS `sysctl`/`vm_stat` + `system_profiler` NVMe/SATA detection.
  - **Compute-Tier & IBM Quantum QPU Advisor:** Dynamic local classification, vendor-neutral escalation across Local CPU/GPU, Colab/Kaggle, Paid Cloud GPU/CPU, and exact classical dense statevector qubit ceilings ($\lfloor \log_2(M/b) \rfloor$) vs. IBM Quantum QPU (Qiskit Runtime).
- **Defense-in-Depth Security & DLP Redaction:**
  - `safe_which()` + System32 PowerShell pinning + isolated temp `cwd` + `NoDefaultCurrentDirectoryInExePath=1` + `sys.path` / `safe_import_optional()` guards preventing Phase 0 CWD binary/import hijacking on untrusted workspaces.
  - Privacy-by-default DLP scrubbing of hardware serials, standalone and embedded MAC addresses, machine/BIOS UUIDs, OS user home paths, full multi-line PEM private-key blocks, JWTs, and modern AI/cloud/Bearer tokens while preserving presence-only boolean flags.
  - Strict finite numeric parsing (`NaN`/`Inf` rejected) and RFC 8259 JSON serialization (`allow_nan=False`).
- **Governance, Documentation & CI:**
  - Apache License 2.0 ([LICENSE](LICENSE)), [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md), 15-test zero-dependency `unittest` suite, SHA-pinned cross-platform CI matrix (`.github/workflows/ci.yml`), and complete 8-page Wiki (`docs/wiki/`).
