# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `1.0.x` | Yes |

## Security Model & Guarantees

VibeAudit is explicitly designed to run against **untrusted third-party repositories**:

1. **Untrusted-Workspace Execution Defense-in-Depth:**
   - All subprocess execution uses argument lists (`shell=False`) inside an isolated temporary working directory (`cwd=tempfile.gettempdir()`).
   - Executable discovery (`safe_which`) resolves strictly from absolute `PATH` directories excluding `.` / `cwd`, and Windows sets `NoDefaultCurrentDirectoryInExePath=1`.
   - Windows PowerShell CIM probes resolve directly from `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe`.
   - CLI entrypoints sanitize `""` and `cwd` from `sys.path`, and optional third-party imports (`cpuinfo`, `psutil`, `hid`) are rejected if their module origin resides inside `cwd`.
2. **Privacy-by-Default DLP Redaction (`redact=True`):**
   - Automatically scrubs hardware serial numbers, MAC addresses (standalone and embedded), machine/BIOS UUIDs, OS user home paths, full multi-line PEM private-key blocks, JWTs, and common cloud/AI/VCS/Bearer tokens before serialization.
   - Environment signal checks emit presence-only booleans (`True`/`False`) and never read or emit secret values.
3. **Read-Only Audit Contract:**
   - VibeAudit never modifies files inside audited repositories.

## Reporting a Vulnerability

If you discover a security vulnerability (such as binary/import hijacking, command injection, redaction bypass, or unsafe deserialization):

1. **Do not** open a public issue with exploit details before coordinated triage.
2. Report privately via the repository's **GitHub Security Advisories** ("Report a vulnerability") or direct maintainer contact.
3. Include a minimal reproduction, affected OS/Python version, and impact assessment.

We aim to acknowledge reports within 48 hours and publish a fix and advisory promptly after confirmation.
