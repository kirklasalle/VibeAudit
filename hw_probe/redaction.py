"""Hardware-fingerprint, path, and secret DLP redaction helpers."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

REDACTED_TOKEN = "<REDACTED>"  # noqa: S105
USER_HOME_TOKEN = "<USER_HOME>"  # noqa: S105

# Lowercase substrings/names indicating unique hardware/machine identifiers.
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
)

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)-----?BEGIN\s+(?:[A-Z0-9 ]+\s+)?PRIVATE\s+KEY(?:\s+BLOCK)?-----?"),
    re.compile(
        r"(?:"
        r"AIza[0-9A-Za-z\-_]{35}"
        r"|sk-(?:proj-|admin-|ant-|live-|test-)?[A-Za-z0-9_-]{20,}"
        r"|gh[pousr]_[0-9A-Za-z]{36}"
        r"|github_pat_[0-9A-Za-z_]{20,}"
        r"|AKIA[0-9A-Z]{16}"
        r"|xox[abpr]-[0-9A-Za-z-]{10,}"
        r"|\b\d{8,10}:[A-Za-z0-9_-]{35}\b"
        r")"
    ),
    re.compile(r"eyJ[A-Za-z0-9\-_=]{10,}\.eyJ[A-Za-z0-9\-_=]{10,}\.[A-Za-z0-9\-_=]*"),
)

_MAC_VALUE_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_WIN_USER_HOME_RE = re.compile(r"(?i)[A-Z]:(\\{1,2}|/)Users(\\{1,2}|/)[^\\/\s\"'`]+")
_POSIX_USER_HOME_RE = re.compile(r"/(?:home|Users)/[^/\s\"'`]+")


def _is_sensitive_key(key: str) -> bool:
    low = key.lower()
    if low in SENSITIVE_KEY_EXACT:
        return True
    return any(tok in low for tok in SENSITIVE_KEY_SUBSTRINGS)


def redact_text(value: str) -> str:
    """Redact OS user home paths, MAC literals, and common API token/key patterns."""
    home = str(Path.home())
    out = value.replace(home, USER_HOME_TOKEN).replace(home.replace("\\", "/"), USER_HOME_TOKEN)
    out = _WIN_USER_HOME_RE.sub(USER_HOME_TOKEN, out)
    out = _POSIX_USER_HOME_RE.sub(USER_HOME_TOKEN, out)
    if _MAC_VALUE_RE.match(out.strip()):
        return REDACTED_TOKEN
    for pat in _SECRET_PATTERNS:
        if pat.search(out):
            out = pat.sub(REDACTED_TOKEN, out)
    return out


def _redact_node(node: Any) -> Any:
    if isinstance(node, dict):
        cleaned: dict[str, Any] = {}
        for key, val in node.items():
            if _is_sensitive_key(str(key)) and val not in (None, "", []):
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
