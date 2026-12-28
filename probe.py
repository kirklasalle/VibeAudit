"""Top-level CLI entrypoint for the headless hardware & compute-tier audit probe."""

from __future__ import annotations

import sys
from pathlib import Path

AUDIT_ROOT = Path(__file__).resolve().parent
if str(AUDIT_ROOT) not in sys.path:
    sys.path.insert(0, str(AUDIT_ROOT))

from hw_probe.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
