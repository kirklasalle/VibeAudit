"""Headless, zero-dependency host hardware, accelerator & compute-tier probe."""

from __future__ import annotations

from .cli import (
    collect_all_errors,
    collect_hardware_profile,
    load_audit_protocol,
    render_markdown,
    run_interactive_start,
)
from .compute_advisor import build_compute_advisory
from .models import PACKAGE_VERSION, SCHEMA_VERSION
from .redaction import sanitize_profile

__all__ = [
    "PACKAGE_VERSION",
    "SCHEMA_VERSION",
    "build_compute_advisory",
    "collect_all_errors",
    "collect_hardware_profile",
    "load_audit_protocol",
    "render_markdown",
    "run_interactive_start",
    "sanitize_profile",
]
__version__ = PACKAGE_VERSION
