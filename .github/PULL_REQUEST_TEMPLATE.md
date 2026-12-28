## Summary
<!-- Concise summary of what this PR changes and why. -->

## Related Issues / Discussions
<!-- e.g., Closes #12 -->

## Verification Checklist
- [ ] Zero third-party runtime dependencies added to `hw_probe/` or `probe.py`
- [ ] Untrusted-workspace safety preserved (`safe_which`, `run_command_safe`, `safe_import_optional`)
- [ ] Privacy-by-default DLP redaction verified on any new fields
- [ ] `PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v` passes
- [ ] `vibe-audit doctor` passes (`4/4 [PASS]`)
- [ ] Python 3.10 AST compatibility verified
- [ ] Updated `README.md`, `CHANGELOG.md`, or `docs/wiki/` if user-facing behavior changed
