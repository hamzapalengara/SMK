"""Compatibility runner for the layered backend layout.

Existing cron jobs and deploy scripts call top-level files such as
``nse_fetcher.py``. Those files now delegate to scripts stored under
base/ and derived/ while keeping import paths stable.
"""

from pathlib import Path
import runpy
import sys


BACKEND_ROOT = Path(__file__).resolve().parent
SCRIPT_PATHS = [
    BACKEND_ROOT,
    BACKEND_ROOT / "base" / "daily",
    BACKEND_ROOT / "base" / "intraday",
    BACKEND_ROOT / "base" / "reference",
    BACKEND_ROOT / "base" / "quality",
    BACKEND_ROOT / "base" / "events",
    BACKEND_ROOT / "derived" / "swing",
    BACKEND_ROOT / "derived" / "intraday",
    BACKEND_ROOT / "derived" / "news",
    BACKEND_ROOT / "derived" / "events",
    BACKEND_ROOT / "diagnostics",
]


def run_layered_script(relative_path: str) -> None:
    for path in SCRIPT_PATHS:
        path_str = str(path)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)

    runpy.run_path(str(BACKEND_ROOT / relative_path), run_name="__main__")
