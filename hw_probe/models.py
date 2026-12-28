"""Shared schema constants and safe OS/PowerShell subprocess helpers."""

from __future__ import annotations

import json
import subprocess
from typing import Any

SCHEMA_VERSION = "1.0.0"


def as_list(value: Any) -> list[Any]:
    """Normalize PowerShell 5.1 ConvertTo-Json output (None | dict | list) to a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def safe_int(value: Any) -> int | None:
    """Convert a value to int safely, treating None/empty/[N/A] as None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "UNKNOWN", "NULL"}:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def safe_float(value: Any) -> float | None:
    """Convert a value to float safely, treating None/empty/[N/A] as None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "UNKNOWN", "NULL"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def safe_str(value: Any) -> str | None:
    """Strip string values safely, returning None when empty or placeholder."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() in {"N/A", "[N/A]", "[NOT SUPPORTED]", "NULL"}:
        return None
    return text


def run_command_safe(argv: list[str], timeout: int = 10) -> tuple[int | None, str, str]:
    """Run an external command without a shell, returning (returncode, stdout, stderr)."""
    try:
        proc = subprocess.run(
            argv,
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
    """Execute a read-only PowerShell snippet emitting JSON and parse it safely."""
    wrapped = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$ErrorActionPreference = 'SilentlyContinue'; "
        f"{script}"
    )
    rc, stdout, stderr = run_command_safe(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped],
        timeout=timeout,
    )
    if rc is None:
        return None, stderr or "PowerShell invocation failed"
    raw = stdout.strip()
    if not raw:
        return None, stderr.strip() or f"PowerShell exited with code {rc} and empty output"
    try:
        return json.loads(raw), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON from PowerShell: {exc}"
