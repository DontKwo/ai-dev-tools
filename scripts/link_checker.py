"""Checkout launcher forwarding `link_checker.py` to `adt.tools.link_checker`."""

from __future__ import annotations

from pathlib import Path
import sys

_SRC = str(Path(__file__).resolve().parent.parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from adt.tools.link_checker import main  # noqa: 12

if __name__ == "__main__":
    raise SystemExit(main())
