# R&D Continuity & Roadmap

This page preserves VibeAudit's extracted **Novelty & R&D Continuity Register** (`NOV-01`–`NOV-03`) from its own Stage 2 self-audit and tracks the `v1.1+` research and engineering roadmap.

## Extracted Novelty Register (`NOV-*`)

### `NOV-01` — Agnostic-First + Segregated Goal-Factoring Overlay + Stage 1.5 Pivot Gate
- **Classification:** `Experimental Architecture` · *Intentional Innovation*
- **Summary:** Decouples immutable objective technical truth from stakeholder objectives via Dual Verdicts (`Agnostic` vs. `Goal-Factored`), explicit Verdict Delta, 4-state Goal Impact tags (`GOAL-BLOCKER` / `DEGRADER` / `NEUTRAL` / `ACCELERATOR`), and a mandatory mid-audit Author Q&A & Pivot Gate with independent code re-verification.
- **v1.1 R&D Direction:**
  - Formalize deterministic severity tie-breakers (including optional CVSS v4.0 vector alignment for `SEC-*` findings).
  - Define a canonical **JSON & SARIF 2.1.0** audit report schema for automated GitHub Code Scanning and CI release gating.
  - Build a public **adversarial benchmark suite** of synthetic repos testing recall, false-positive discipline, and zero-padding compliance across Modes `1`, `2`, `3A`, and `3B`.

### `NOV-02` — Pure-`ctypes` Zero-Dependency COM vtable Traversal for 64-Bit DXGI 1.1 VRAM
- **Classification:** `Custom Protocol/Format` · *Intentional Innovation*
- **Summary:** Directly invokes `CreateDXGIFactory1` → `IDXGIFactory1::EnumAdapters1` (`vtbl[12]`) → `IDXGIAdapter1::GetDesc1` (`avtbl[10]`) with deterministic `IUnknown::Release` (`vtbl[2]`) refcount cleanup and explicit `DXGI_ERROR_NOT_FOUND` (`0x887A0002`) termination — requiring zero third-party packages (`comtypes`/`pywin32`).
- **v1.1 R&D Direction:**
  - Explore optional `IDXGIFactory4` / `IDXGIAdapter3::QueryVideoMemoryInfo` via pure `ctypes` to expose live OS-managed VRAM budget and current reservation on AMD and Intel Windows GPUs (not just NVIDIA).

### `NOV-03` — Deterministic Hardware-to-Compute-Tier & IBM Quantum QPU Sizing Engine
- **Classification:** `Bespoke Algorithm` · *Intentional Innovation*
- **Summary:** Bridges live host silicon telemetry with exact dense statevector qubit ceilings ($\lfloor \log_2(M / b) \rfloor$), CUDA SM precision decoding, and multi-tier placement across Local CPU/GPU, Colab/Kaggle, Paid Cloud GPU/CPU, and IBM Quantum QPU.
- **v1.1 R&D Direction:**
  - Add vendor-specific matrix-core lookup tables for AMD CDNA/RDNA (MI250X/MI300X/MI325X/RDNA3-4), Intel XMX (Arc/Max), and Apple Silicon Metal/AMX bandwidth profiles.
  - Add roofline memory-bandwidth LLM decode ceilings ($\text{tokens/s} \approx \text{RAM or VRAM BW} / \text{active model bytes}$) to sharpen local vs. cloud inference guidance.
  - Expand IBM QPU heuristics with native heavy-hex 2-qubit gate depth and MPS bond-dimension tractability estimators.

## Milestone Roadmap

| Release | Focus | Status |
|---|---|---|
| **`v1.0.0`** | Standalone 3-mode interactive protocol, hardened zero-dependency `hw_probe`, unified `vibe-audit` CLI (`probe`/`prompt`/`doctor`), cross-platform Windows/Linux/macOS telemetry, full DLP redaction, Apache-2.0, CI matrix | **Shipped (`GO`)** |
| **`v1.1.0`** | JSON + SARIF 2.1.0 audit export schema, GitHub Code Scanning integration, `IDXGIAdapter3::QueryVideoMemoryInfo`, AMD/Apple bandwidth tables, LLM roofline token/s estimator | **Planned** (Discuss in [Ideas](https://github.com/kirklasalle/VibeAudit/discussions)) |
| **`v1.2.0`** | Public adversarial benchmark suite for Modes `1`/`2`/`3A`/`3B` and optional PyPI release automation via Trusted Publishing (OIDC) | **Planned** |
