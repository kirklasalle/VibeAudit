# 3-Mode Interactive Audit Protocol

VibeAudit's canonical audit protocol ([INTERACTIVE_DUE_DILIGENCE_AUDIT.md](https://github.com/kirklasalle/VibeAudit/blob/main/prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md)) is built on a single non-negotiable engineering rule:

> **Agnostic First, Always.** Objective, first-principles discovery is always the immutable baseline. Stakeholder goals are applied strictly as a segregated **Goal-Factoring Overlay** — never hiding, rationalizing, or inflating raw technical findings.

## The 3 Composable Modes

| Mode | Scope | Goal-Factoring Overlay | Deliverable Format | Best For |
|---|---|---|---|---|
| **Mode 1 — Full Agnostic *(Default)*** | Whole repository | Off | Format A (10 Sections) | Unbiased baseline truth, M&A/external due diligence, first look at a repo |
| **Mode 2 — Full Agnostic + Goal-Factored** | Whole repository | **On** (segregated overlay) | Format A (10 Sections + Dual Verdicts & Verdict Delta) | Mission readiness (public launch, VRAM fit, cloud scaling, IBM QPU readiness, security hardening) |
| **Mode 3 — Acute Surgical (`3A` / `3B`)** | Named target + **mandatory 1-hop boundary** (100% line-by-line) | `3A`: Off · `3B`: **On** | Format B (Compact 6 Sections) | Deep dive into specific modules, PR diffs, incident hypotheses, or a single audit dimension |

## Goal-Factoring Overlay Rules (`Mode 2` & `Mode 3B`)

- **Dual Verdicts + Verdict Delta:** Emits both an objective `Agnostic Verdict` and a mission-aligned `Goal-Factored Verdict` (`GO` | `CONDITIONAL GO` | `NO-GO` | `RESEARCH-PROTOTYPE`), explaining precisely why they agree or diverge.
- **4-State Goal Impact Tags:**
  - `GOAL-BLOCKER` — prevents achieving the declared goal until resolved.
  - `GOAL-DEGRADER` — allows progress but materially harms reliability, security, cost, latency, or quality.
  - `GOAL-NEUTRAL` — valid engineering finding outside the goal's critical path.
  - `GOAL-ACCELERATOR` — structural strength directly advancing the mission.
- **Segregated Roadmap:** Separates **Goal-Critical Path** from **General Engineering Hygiene**.

## Stage 0.0 — Immediate Opening Gate (`VibeEngineering` vs. `VibeCoding`)

Every interactive audit begins immediately with one first question before reading files or running probes:

- **`VibeEngineering` *(Talk Shop Like a Pro)*:** Direct technical `Q1`–`Q4` intake (Modes `1`/`2`/`3A`/`3B`, compute/GPU/QPU envelopes, trust posture, 1-hop boundaries) with full Principal-Engineer terminology.
- **`VibeCoding` *(Guided Brainstorm & Scaffold)*:** Friendly, plain-English 3-question discovery that helps clarify your vision, translates it transparently into formal Mode `1`/`2`/`3A`/`3B` criteria, adds plain-English takeaways to every finding, and formats Section 10 as a step-by-step **Build & Fix Scaffold Playbook** — while running the **100% identical Agnostic audit engine underneath**.

## 4-Stage Interactive Execution Flow

```text
Stage 0.0: Immediate Opening Gate (STOP & ASK FIRST)
  └─ VibeEngineering (Talk Shop Like a Pro) vs. VibeCoding (Guided Brainstorm & Scaffold)
        │
        ▼
Stage 0: Adaptive Intake Gate (STOP & ASK)
  ├─ Track A (VibeEngineering): Q1 Mode (1/2/3A/3B) · Q2 Compute/QPU · Q3 Trust/Privacy · Q4 Extras/Delivery
  └─ Track B (VibeCoding): Plain-English Vision & Goal · Where It Runs · Safety & Privacy -> Translated to Stage 0
        │
        ▼
Stage 1: Reconnaissance, Phase 0 Silicon Probe & Deep Multi-Layer Audit
  ├─ Phase 0: Host Compute Envelope (vibe-audit probe --json) & Git Provenance
  ├─ Phase 1: Sizing Inventory & 1-Hop Boundary Map (Exhaustive / Sampled / Out-of-Scope)
  ├─ Phase 2: Correctness (CORR-), Security [KNOWN]/[EMERGENT] (SEC-), Arch/Perf/HW (ARCH-/PERF-/HW-), Docs (DOC-)
  └─ Phase 3: Novelty, Specialized & R&D Continuity Register (NOV-)
        │
        ▼
Stage 1.5: Author Q&A & Pivot Gate (STOP & RETURN)
  ├─ Compact Agnostic Pre-Final Preview (before Goal-Factoring)
  ├─ Numbered QA-* Questions Packet (with verdict-impact rationale)
  └─ Steering Options: [A] Finalize Now · [B] Inject/Adjust Goal · [C] Acute Zoom-In
        │
        ▼
Stage 2: Independent Re-Verification & Complete Final Report
  ├─ Cross-check every author answer against actual code (never defer blindly to prose)
  ├─ Emit Format A (10 Sections) or Format B (6 Sections) with zero prose duplication
  └─ Present Read-Only Post-Report Menu (Acute Follow-Up / Re-Factor Goal / Extract R&D Doc)
```

## Stable Domain IDs & Evidence Discipline

Every finding carries a pure domain ID (`CORR-XX`, `SEC-XX`, `ARCH-XX`, `PERF-XX`, `HW-XX`, `DOC-XX`, `NOV-XX`, `QA-XX`), a **Confidence** axis (`[CONFIRMED-DYNAMIC]`, `[CONFIRMED-STATIC]`, `[SUSPECTED]`, `[UNVERIFIED]`), a **Severity** (`CRITICAL` / `HIGH` / `MEDIUM` / `LOW` / `INFO`), **Blast Radius**, and **Effort**. Zero-padding is enforced: genuinely clean subsystems are documented as verified clean rather than padded with weak filler.
