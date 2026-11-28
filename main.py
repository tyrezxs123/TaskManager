"""PAME entry point.

Run from the project folder, e.g.:
    python main.py add "Finish report" --due tomorrow
    python main.py list
"""

import sys
from pathlib import Path

# Make the 'src' folder importable so the layered package works when running
# this file directly.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from taskmanager.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
