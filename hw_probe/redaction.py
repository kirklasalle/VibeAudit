"""Defense-in-depth hardware-fingerprint, path, and secret DLP redaction helpers."""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path
from typing import Any

REDACTED_TOKEN = "<REDACTED>"  # noqa: S105
USER_HOME_TOKEN = "<USER_HOME>"  # noqa: S105

# Lowercase keys indicating unique hardware/machine identifiers or credentials.
SENSITIVE_KEY_EXACT = {
    "serial",
    "serialnumber",
    "serial_number",
    "mac",
    "macaddress",
    "mac_address",
    "uuid",
    "guid",
    "machineid",
    "machine_id",
    "volume_serial",
    "volumeserialnumber",
    "identifyingnumber",
    "smbios_uuid",
    "bios_serial",
    "board_serial",
    "disk_serial",
    "device_serial",
    "adapter_luid",
    "luid",
    "password",
    "passwd",
    "secret",
    "token",
    "apikey",
    "api_key",
    "private_key",
    "access_key",
    "credential",
    "authorization",
}

SENSITIVE_KEY_SUBSTRINGS = (
    "serialnumber",
    "serial_number",
    "macaddress",
    "mac_address",
    "volumeserial",
    "identifyingnumber",
    "machine_guid",
    "bios_uuid",
    "private_key",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "credential",
    "token",
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Full multi-line PEM private key blocks (header + body + footer).
    re.compile(
        r"(?is)-----BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY(?:\s+BLOCK)?-----"
        r".*?"
        r"-----END\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY(?:\s+BLOCK)?-----"
    ),
    # Truncated PEM private key blocks missing the END trailer (scrub header + trailing key payload).
    re.compile(
        r"(?is)-----?BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY(?:\s+BLOCK)?-----?(?:[\r\n]+[A-Za-z0-9+/=\s]{16,})?"
    ),
    # Cloud, AI, VCS, and messaging API tokens.
    re.compile(
        r"(?:"
        r"AIza[0-9A-Za-z\-_]{35}"
        r"|sk-(?:proj-|admin-|ant-|live-|test-)?[A-Za-z0-9_-]{20,}"
        r"|gh[pousr]_[0-9A-Za-z]{36}"
        r"|github_pat_[0-9A-Za-z_]{20,}"
        r"|glpat-[0-9A-Za-z_-]{20,}"
        r"|hf_[0-9A-Za-z]{20,}"
        r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
        r"|xox[abpr]-[0-9A-Za-z-]{10,}"
        r"|\b\d{8,10}:[A-Za-z0-9_-]{35}\b"
        r")"
    ),
    # JWTs.
    re.compile(r"eyJ[A-Za-z0-9\-_=]{10,}\.eyJ[A-Za-z0-9\-_=]{10,}\.[A-Za-z0-9\-_=]*"),
    # Opaque Bearer / Basic authorization tokens.
    re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{12,}\b"),
)

# Unanchored MAC address pattern requiring a consistent separator (':' or '-') and 6 octets.
_EMBEDDED_MAC_RE = re.compile(
    r"(?<![0-9A-Fa-f:-])(?:[0-9A-Fa-f]{2}([:-]))(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])"
)
_WIN_USER_HOME_RE = re.compile(r"(?i)[A-Z]:(\\{1,2}|/)Users(\\{1,2}|/)[^\\/\s\"'`]+")
_POSIX_USER_HOME_RE = re.compile(r"(?:/(?:home|Users)/[^/\s\"'`]+|/root(?=/|\s|$|\"|'|`))")


def _is_sensitive_key(key: str) -> bool:
    low = key.lower()
    if low in SENSITIVE_KEY_EXACT:
        return True
    return any(tok in low for tok in SENSITIVE_KEY_SUBSTRINGS)


def redact_text(value: str) -> str:
    """Redact OS user home paths, embedded MAC addresses, PEM blocks, and API/auth secrets."""
    out = value
    try:
        home = str(Path.home())
    except RuntimeError:
        home = ""

    if home:
        flags = re.IGNORECASE if sys.platform == "win32" else 0
        for variant in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            if variant:
                out = re.sub(re.escape(variant), USER_HOME_TOKEN, out, flags=flags)

    out = _WIN_USER_HOME_RE.sub(USER_HOME_TOKEN, out)
    out = _POSIX_USER_HOME_RE.sub(USER_HOME_TOKEN, out)
    out = _EMBEDDED_MAC_RE.sub(REDACTED_TOKEN, out)

    for idx, pat in enumerate(_SECRET_PATTERNS):
        if not pat.search(out):
            continue
        if idx == len(_SECRET_PATTERNS) - 1:
            out = pat.sub(rf"\1 {REDACTED_TOKEN}", out)
        else:
            out = pat.sub(REDACTED_TOKEN, out)
    return out


def _redact_node(node: Any) -> Any:
    if isinstance(node, dict):
        cleaned: dict[str, Any] = {}
        for key, val in node.items():
            # Preserve presence-only boolean flags (e.g. env_signals_present["QISKIT_IBM_TOKEN"] = False).
            if isinstance(val, bool):
                cleaned[key] = val
            elif _is_sensitive_key(str(key)) and val not in (None, "", []):
                cleaned[key] = REDACTED_TOKEN
            else:
                cleaned[key] = _redact_node(val)
        return cleaned
    if isinstance(node, list):
        return [_redact_node(item) for item in node]
    if isinstance(node, str):
        return redact_text(node)
    return node


def sanitize_profile(profile: dict[str, Any], *, redact: bool = True) -> dict[str, Any]:
    """Return a copy of the hardware profile, redacted by default."""
    copied = copy.deepcopy(profile)
    if not redact:
        return copied
    return _redact_node(copied)
