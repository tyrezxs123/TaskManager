"""Launch the PAME desktop window.

Run from the project folder:
    python gui.py             # the glass interface (WebView2)
    python gui.py --classic   # the original Tk window
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from taskmanager.web import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
