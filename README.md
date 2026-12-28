# VibeAudit

Standalone Principal-Engineer due-diligence, security, architecture, and hardware/compute-fit audit suite — combining an **interactive multi-mode audit protocol** with a **zero-dependency headless hardware & compute-tier profiler** (`hw_probe` / `probe.py`).

## Layout

| Path | Purpose |
|---|---|
| `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` | **VibeAudit Interactive Due-Diligence & Compute-Fit Audit Protocol (v1.0)** — Agnostic-first baseline, Goal-Biased Factoring Overlay, Acute 1-hop surgical mode, Stage 1.5 Author Q&A & Pivot Gate, and Full 10-section / Acute 6-section deliverables. |
| `probe.py` | Top-level CLI entrypoint for the headless hardware, accelerator, runtime, and compute-tier probe. |
| `hw_probe/` | Pure-stdlib Python ≥3.10 detection package (Win32/Linux/macOS CPU & ISA flags, 64-bit DXGI VRAM, `nvidia-smi` SM/Tensor Core matrix, Vulkan, NPU, `GlobalMemoryStatusEx` / `/proc/meminfo`, DIMMs/channels/ECC/BW, `MSFT_PhysicalDisk` NVMe/SATA/SSD/HDD, installed AI/Quantum/local-LLM runtimes, opt-in peripherals, default fingerprint redaction, and compute-tier + IBM QPU advisor). |
| `tests/test_hw_probe.py` | Unit, redaction, SM decoder, portable runtime discovery, quantum statevector math, and live host smoke tests. |
| `pyproject.toml` | Zero-dependency PEP 621 package configuration providing the optional `vibe-audit-probe` console script. |
| `reports/` | Optional output directory for saved audit reports and probe snapshots (ignored by Git). |

## Quick Start

### 1. Run the Host Hardware & Compute-Tier Probe

No third-party dependencies are required (Python ≥3.10 standard library only):

```bash
# Audit-ready Markdown summary
python probe.py --markdown

# Structured JSON (default; serial/MAC/UUID/user-home redaction ON by default)
python probe.py --json

# Include opt-in peripherals (motherboard, BIOS, NICs, USB, COM/serial, cameras, HID)
python probe.py --json --peripherals

# Save output to a file
python probe.py --json --out reports/host_profile.json
```

Optional editable install for a global CLI entrypoint:

```bash
pip install -e .
vibe-audit-probe --markdown
```

Set `LLAMA_CPP_DIR` if you want `hw_probe` to inspect a non-`PATH` local `llama.cpp` directory alongside `PATH` discovery.

### 2. Run an Interactive Due-Diligence Audit

Provide `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` when auditing a target repository. **Objective Agnostic discovery is always the immutable baseline.**

- **3 Composable Audit Modes (chosen in Stage 0 or pivoted at Stage 1.5):**
  1. **Mode 1 — Full Agnostic *(Default)*:** Whole-project, zero-bias first-principles due diligence.
  2. **Mode 2 — Full Agnostic + Biased (Goal-Factored):** Completes the immutable Agnostic Baseline first, then applies declared Project Goal(s) as a segregated **Goal-Factoring Overlay** (Dual Verdicts + Verdict Delta, `GOAL-BLOCKER / DEGRADER / NEUTRAL / ACCELERATOR` tags, and *Goal-Critical Path* vs. *General Engineering Hygiene* roadmap).
  3. **Mode 3 — Acute Surgical (`3A` Agnostic / `3B` Goal-Factored):** 100%-exhaustive line-by-line deep dive on specific files, modules, symbols, PR diffs, dimensions, or hypotheses plus a mandatory **1-hop boundary map**.
- **Interactive Workflow:**
  1. **Stage 0 — Adaptive Intake & Framing:** Select mode (`1`/`2`/`3A`/`3B`), optional Project Goal or Acute target, compute target (Local / Colab / Paid Cloud GPU or CPU / IBM Quantum QPU), trust & confidentiality posture, and `--peripherals` / delivery.
  2. **Stage 1 — Audit + Hardware Probe:** Runs `probe.py` (when compute-relevant) and executes the deep multi-layer audit + R&D novelty register.
  3. **Stage 1.5 — Author Q&A & Pivot Gate:** Stops with an Agnostic preview, priority-ordered `QA-*` questions, and interactive steering options (**Finalize**, **Inject/Adjust Goal**, or **Acute Zoom-In**).
  4. **Stage 2 — Re-Verification & Factored Final Report:** Cross-checks author answers against code and emits either the **Full 10-Section Report** (Modes `1`/`2`) or the **Compact 6-Section Surgical Report** (Modes `3A`/`3B`), followed by read-only follow-up options.

### 3. Run Tests

```bash
# Zero-dependency standard library runner
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v

# Or with pytest (if installed)
PYTHONDONTWRITEBYTECODE=1 pytest
```

## Key Capabilities

- **True 64-bit GPU VRAM Detection:** Queries 64-bit `DXGI_ADAPTER_DESC1.DedicatedVideoMemory` via pure `ctypes` plus `nvidia-smi` telemetry and explicitly flags 32-bit WMI `Win32_VideoController.AdapterRAM` 4 GiB overflow via `wmi_4gb_cap_bug_detected`.
- **Headless & Zero Third-Party Dependencies:** Runs directly on standard Python ≥3.10 without GUI toolkits, `wmi`, `pywin32`, or `psutil` (enriches automatically when optional libraries such as `py-cpuinfo`, `psutil`, or `hidapi` are installed).
- **Privacy-by-Default Redaction:** Automatically redacts serial numbers, MAC addresses, machine/BIOS UUIDs, API tokens, and OS user home paths (`--no-redact` to disable).
- **Compute-Tier & IBM Quantum QPU Advisory:** Computes exact local dense statevector qubit ceilings ($2^n \times 16$ B `complex128`, $2^n \times 8$ B `complex64`), NVIDIA SM architecture precision flags (`FP16`, `BF16`, `TF32`, `FP8`, `FP4`, `FlashAttention-2/3`), and escalation triggers across **Local CPU/GPU**, **Colab/Kaggle**, **Paid Cloud GPU/CPU**, and **IBM Quantum QPU (Qiskit Runtime)**.
