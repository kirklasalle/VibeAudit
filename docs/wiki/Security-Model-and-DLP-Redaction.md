# Security Model & DLP Redaction

VibeAudit is explicitly built to inspect **untrusted third-party repositories**. Every design choice in `hw_probe` enforces defense-in-depth at the host boundary.

## Untrusted-Workspace Execution Guarantees

Even if an auditor runs `probe.py` or `vibe-audit probe` while `cwd` is an actively hostile repository containing Trojan executables or Python modules:

1. **Zero `shell=True` Execution:** Every external command executes via `subprocess.run(argv, ...)` with explicit argument lists.
2. **CWD Binary Hijack Immunity (`safe_which`):** On Windows, CPython's `shutil.which()` prepends `.` (`os.curdir`) to `PATH` and matches `.BAT`/`.CMD`/`.EXE`, and Win32 `CreateProcessW` searches `cwd` before `System32`. VibeAudit bypasses both by:
   - Resolving commands strictly through `safe_which()`, which iterates only absolute `PATH` directories outside `cwd`.
   - Resolving Windows PowerShell directly from `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`.
   - Running every child process with `cwd=tempfile.gettempdir()` and `NoDefaultCurrentDirectoryInExePath=1` on Windows.
3. **Python Import Hijack Immunity (`sanitize_sys_path` & `safe_import_optional`):**
   - CLI entrypoints strip `""`, `"."`, and `cwd` from `sys.path`.
   - Optional third-party enrichers (`cpuinfo`, `psutil`, `hid`) are inspected via `importlib.util.find_spec()` and rejected if their module origin resides inside `cwd`.
4. **Strict JSON & Numeric Safety:** Non-finite floats (`NaN`, `Inf`) are rejected in `safe_int`/`safe_float` and serialization enforces `json.dumps(..., allow_nan=False)` for strict RFC 8259 compliance.

## Privacy-by-Default DLP Redaction (`redact=True`)

All JSON and Markdown outputs pass through `sanitize_profile(..., redact=True)` unless `--no-redact` is explicitly passed:

| Category | What Is Redacted | Notes |
|---|---|---|
| **Hardware Identifiers** | Serial numbers, SMBIOS/BIOS/machine UUIDs, LUIDs, volume serials | Key-based scrubbing (`<REDACTED>`) |
| **MAC Addresses** | Standalone `macaddress` keys **and** MACs embedded inside arbitrary strings | Consistent `:` or `-` 6-octet match; preserves PCI bus IDs (`00000000:01:00.0`) & ISO timestamps |
| **OS User Home Paths** | Windows (`X:\Users\<user>` + case-insensitive `Path.home()`) & POSIX (`/home/<user>`, `/Users/<user>`, `/root`) | Replaced with `<USER_HOME>` |
| **Private Keys** | Complete multi-line PEM private-key blocks (`BEGIN ... PRIVATE KEY` through `END ...`) & truncated PEM headers/bodies | Eliminates partial-header leaks |
| **API / Cloud / Auth Tokens** | OpenAI/Anthropic `sk-*`, GitHub `gh*_*`/`github_pat_*`, GitLab `glpat-*`, HuggingFace `hf_*`, Google `AIza*`, AWS `AKIA*`/`ASIA*`, Slack `xox*`, JWTs, opaque `Bearer`/`Basic` headers | Also scrubs keys matching `token`, `secret`, `password`, `api_key`, `private_key`, `credential` while preserving boolean presence flags (`env_signals_present`) |

## Reporting Security Issues

See [SECURITY.md](https://github.com/kirklasalle/VibeAudit/blob/main/SECURITY.md) for coordinated disclosure instructions.
