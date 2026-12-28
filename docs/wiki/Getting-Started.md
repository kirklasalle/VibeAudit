# Getting Started

VibeAudit requires **Python ≥3.10** and **zero third-party runtime dependencies**. You can run it directly from a git clone or install it as a standalone CLI package.

## Option 1 — Zero-Install Standalone Usage

```bash
git clone https://github.com/kirklasalle/VibeAudit.git
cd VibeAudit

# Audit-ready Markdown host report
python probe.py --markdown

# Strict RFC 8259 JSON (redaction ON by default)
python probe.py --json

# Include opt-in peripherals (motherboard, BIOS, NICs, USB, COM, cameras, HID)
python probe.py --json --peripherals

# Exit with code 2 if any subsystem probe emits errors (for CI pipelines)
python probe.py --json --strict

# Save output outside an audited repo
python probe.py --json --out reports/host_profile.json
```

## Option 2 — Installable Standalone CLI (`vibe-audit`)

```bash
pip install -e .
# or build/install directly from source:
pip install --no-deps .
```

Installing exposes two console scripts:

| Command | Purpose |
|---|---|
| `vibe-audit start [--no-probe] [--out PATH]` | Interactive kickoff wizard: asks `VibeEngineering` vs. `VibeCoding` immediately and generates a Stage 0 Kickoff Brief |
| `vibe-audit probe [flags]` | Run the read-only headless hardware & compute-tier profiler |
| `vibe-audit prompt [--out PATH]` | Print or export the bundled 3-mode interactive due-diligence protocol |
| `vibe-audit doctor` | Run self-diagnostics verifying protocol bundling, CWD binary isolation, DLP redaction & live host probe |
| `vibe-audit --version` | Print installed VibeAudit & schema version |
| `vibe-audit-probe [flags]` | Direct alias for `vibe-audit probe` |

### Verifying Your Installation

```bash
vibe-audit doctor
```

Expected output:

```text
VibeAudit Doctor (v1.0.0)
  [PASS] protocol_asset: loaded (...)
  [PASS] cwd_binary_isolation: safe_which ignores CWD executables
  [PASS] dlp_redaction: PEM body, embedded MAC & token scrubbing verified
  [PASS] live_host_probe: schema v1.0.0, Python 64-bit, errors=0
```

## Optional Environment Variables

- `LLAMA_CPP_DIR`: Point to a custom directory containing `llama-server` / `llama-cli` / `llama-fit-params` (or `llama*` subdirectories) to include them alongside `PATH` discovery.
- `PYTHONDONTWRITEBYTECODE=1`: Recommended when auditing repositories read-only to prevent `__pycache__` writes.

## Running the Test Suite

```bash
# Zero-dependency stdlib runner
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v

# Or with pytest (if installed)
PYTHONDONTWRITEBYTECODE=1 pytest
```
