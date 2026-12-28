"""Shared schema constants, safe numeric parsing, and hardened OS subprocess/import helpers."""

from __future__ import annotations

import importlib
import importlib.util
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

PACKAGE_VERSION = "1.1.0"
SCHEMA_VERSION = "1.0.0"


def as_list(value: Any) -> list[Any]:
    """Normalize PowerShell 5.1 ConvertTo-Json output (None | dict | list) to a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def safe_int(value: Any) -> int | None:
    """Convert a finite value to int safely, treating None/empty/NaN/Inf/[N/A] as None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) else None
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "UNKNOWN", "NULL", "NAN", "INF", "-INF"}:
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    if not math.isfinite(parsed):
        return None
    return int(parsed)


def safe_float(value: Any) -> float | None:
    """Convert a finite value to float safely, treating None/empty/NaN/Inf/[N/A] as None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        return fval if math.isfinite(fval) else None
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "UNKNOWN", "NULL", "NAN", "INF", "-INF"}:
        return None
    try:
        fval = float(text)
    except ValueError:
        return None
    return fval if math.isfinite(fval) else None


def safe_str(value: Any) -> str | None:
    """Strip string values safely, returning None when empty or placeholder."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "NULL"}:
        return None
    return text


def _norm_resolved_path(path: Path | str) -> str:
    try:
        resolved = os.path.realpath(str(path))
    except OSError:
        resolved = os.path.abspath(str(path))
    return os.path.normcase(resolved)


def _is_within_dir(candidate: Path | str, root: Path | str) -> bool:
    cand_norm = _norm_resolved_path(candidate)
    root_norm = _norm_resolved_path(root)
    if cand_norm == root_norm:
        return True
    sep = os.sep
    prefix = root_norm if root_norm.endswith(sep) else root_norm + sep
    return cand_norm.startswith(prefix)


def sanitize_sys_path(keep_dirs: tuple[Path, ...] = ()) -> None:
    """Remove empty/CWD entries from sys.path so optional imports cannot load from untrusted workspaces."""
    try:
        cwd = Path.cwd()
    except OSError:
        return
    keep_norms = {_norm_resolved_path(p) for p in keep_dirs}
    cwd_norm = _norm_resolved_path(cwd)
    cleaned: list[str] = []
    for entry in sys.path:
        if entry in ("", "."):
            continue
        entry_norm = _norm_resolved_path(entry)
        if entry_norm == cwd_norm and entry_norm not in keep_norms:
            continue
        cleaned.append(entry)
    sys.path[:] = cleaned


def safe_import_optional(mod_name: str) -> Any | None:
    """Import an optional third-party module only if it does not resolve inside the current working directory."""
    try:
        spec = importlib.util.find_spec(mod_name)
    except (ImportError, ValueError, ModuleNotFoundError):
        return None
    if spec is None:
        return None

    try:
        cwd = Path.cwd()
    except OSError:
        cwd = None

    if cwd is not None:
        trusted_roots = [Path(sys.prefix), Path(sys.base_prefix)]
        cwd_is_python_root = any(_is_within_dir(cwd, root) for root in trusted_roots)
        if not cwd_is_python_root:
            locations: list[str] = []
            if spec.origin and spec.origin not in {"built-in", "frozen"}:
                locations.append(spec.origin)
            if spec.submodule_search_locations:
                locations.extend(str(loc) for loc in spec.submodule_search_locations)
            for loc in locations:
                if _is_within_dir(loc, cwd):
                    return None

    try:
        return importlib.import_module(mod_name)
    except Exception:  # noqa: BLE001
        return None


def safe_which(cmd: str) -> str | None:
    """Resolve an executable strictly from absolute PATH directories, never from the current working directory."""
    if not cmd or os.path.sep in cmd or (os.path.altsep and os.path.altsep in cmd):
        return None

    try:
        cwd = Path.cwd()
    except OSError:
        cwd = None

    path_env = os.environ.get("PATH", "")
    raw_dirs = [d for d in path_env.split(os.pathsep) if d and d.strip() not in {".", "./", ".\\"}]

    if sys.platform == "win32":
        pathext_raw = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
        exts = [e.lower() for e in pathext_raw.split(os.pathsep) if e.strip()]
        cmd_lower = cmd.lower()
        has_ext = any(cmd_lower.endswith(ext) for ext in exts)
        names = [cmd] if has_ext else [cmd + ext for ext in exts]
    else:
        names = [cmd]

    for raw_dir in raw_dirs:
        dir_path = Path(raw_dir.strip().strip('"'))
        if not dir_path.is_absolute():
            continue
        if cwd is not None and _is_within_dir(dir_path, cwd):
            continue
        if not dir_path.is_dir():
            continue
        for name in names:
            candidate = dir_path / name
            try:
                if not candidate.is_file():
                    continue
                if sys.platform != "win32" and not os.access(candidate, os.X_OK):
                    continue
                if cwd is not None and _is_within_dir(candidate, cwd):
                    continue
                return str(candidate)
            except OSError:
                continue
    return None


def safe_powershell_exe() -> str | None:
    """Resolve Windows PowerShell from System32 first to eliminate CWD binary hijacking."""
    if sys.platform == "win32":
        sys_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        win_ps = sys_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if win_ps.is_file():
            return str(win_ps)
    return safe_which("pwsh") or safe_which("powershell")


def run_command_safe(
    argv: list[str],
    timeout: int = 10,
    *,
    env_overrides: dict[str, str] | None = None,
) -> tuple[int | None, str, str]:
    """Run an external command without a shell from an isolated temp cwd, returning (returncode, stdout, stderr)."""
    if not argv or not argv[0]:
        return None, "", "Empty command argv"
    if timeout <= 0:
        return None, "", f"Invalid timeout: {timeout}"

    env = os.environ.copy()
    if sys.platform == "win32":
        env["NoDefaultCurrentDirectoryInExePath"] = "1"
    if env_overrides:
        env.update(env_overrides)

    try:
        proc = subprocess.run(
            argv,
            cwd=tempfile.gettempdir(),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "", str(exc)


def run_powershell_json(script: str, timeout: int = 15) -> tuple[dict[str, Any] | list[Any] | None, str | None]:
    """Execute a read-only PowerShell snippet via System32 PowerShell and parse its JSON safely."""
    ps_exe = safe_powershell_exe()
    if not ps_exe:
        return None, "PowerShell executable not found in trusted system paths"

    wrapped = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$ErrorActionPreference = 'Continue'; "
        f"{script}"
    )
    rc, stdout, stderr = run_command_safe(
        [ps_exe, "-NoProfile", "-NonInteractive", "-Command", wrapped],
        timeout=timeout,
    )
    if rc is None:
        return None, stderr or "PowerShell invocation failed"
    raw = stdout.strip()
    if not raw:
        return None, stderr.strip() or f"PowerShell exited with code {rc} and empty output"
    try:
        parsed = json.loads(raw)
        err_note = stderr.strip() or None
        return parsed, err_note
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON from PowerShell: {exc}"
