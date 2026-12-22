"""GUI entry point for the packaged Windows app."""
from __future__ import annotations

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    _REPO_ROOT = Path(__file__).resolve().parent.parent
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))

from src.gui.app import main

if __name__ == "__main__":
    sys.exit(main())
