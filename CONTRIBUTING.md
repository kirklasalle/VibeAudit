# Contributing to VibeAudit

Thank you for helping make **VibeAudit** the sharpest, most trustworthy open-source due-diligence audit suite and hardware profiler available.

## Core Engineering Principles

1. **Zero Third-Party Runtime Dependencies:** `hw_probe/` and `probe.py` must run cleanly on Python ≥3.10 standard library only (optional enrichers like `py-cpuinfo`, `psutil`, or `hidapi` must remain strictly optional and loaded through `safe_import_optional()`).
2. **Untrusted-Workspace Safety First:** Never introduce `shell=True`, relative `PATH` lookups, unpinned Windows binaries, or unvalidated `sys.path` imports. Every external command must flow through `safe_which()` and `run_command_safe()`.
3. **Privacy-by-Default Redaction:** Any newly probed hardware, runtime, or error field must pass cleanly through `sanitize_profile()` without leaking serials, MACs, UUIDs, PEM keys, tokens, or OS user home paths.
4. **Agnostic First, Always:** Protocol improvements in `prompts/INTERACTIVE_DUE_DILIGENCE_AUDIT.md` must preserve the immutable Agnostic Baseline and segregated Goal-Factoring Overlay.

## Development Workflow

```bash
# Run the full zero-dependency test suite
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v

# Run self-diagnostics
python -c "from hw_probe.cli import vibe_audit_main; raise SystemExit(vibe_audit_main(['doctor']))"

# Verify Python 3.10 AST compatibility
python -c "import ast; from pathlib import Path; [ast.parse(p.read_text(encoding='utf-8'), filename=str(p), feature_version=(3, 10)) for p in Path('.').rglob('*.py') if '.git' not in p.parts]"
```

## Submitting Pull Requests

- Keep PRs focused and include regression tests in `tests/test_hw_probe.py` for every bug fix, redaction rule, or OS parser.
- Update `README.md`, `CHANGELOG.md`, and `docs/wiki/` when user-facing behavior or OS support changes.
- For security vulnerabilities, please follow [SECURITY.md](SECURITY.md) instead of opening a public PR or issue.
