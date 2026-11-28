"""Build dist/PAME.exe — a single standalone Windows program.

Run it with the build environment's Python:

    .venv-build\\Scripts\\python.exe build_exe.py
    .venv-build\\Scripts\\python.exe build_exe.py --out some\\folder   # build elsewhere

The result needs no Python installed and no internet connection. The window
is drawn by Microsoft Edge WebView2, which ships with Windows 10 and 11; if it
is ever missing, the program opens its classic Tk window instead.

Your data is safe: only the old PAME.exe is replaced. The `data`
folder beside it is never touched.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOGO = ROOT / "assets" / "logo.svg"
ICON = ROOT / "assets" / "icon.ico"
UI = ROOT / "src" / "taskmanager" / "web" / "ui"
# The loading card: the still picture shown while the .exe unpacks itself,
# and the animated globe shown while the app starts (tools/make_loader.py).
SPLASH = ROOT / "assets" / "splash.png"
LOADER = [UI / "loader" / "card.png", UI / "loader" / "globe.webp", SPLASH]

# Left out of the bundle because nothing uses them: smaller download, smaller
# attack surface. pywebview needs Python's socket, http, urllib, email, html,
# ssl and subprocess modules just to import, so those have to ship — but the
# app never starts pywebview's web server, and at runtime it disables every
# socket connect, bind and host lookup (see taskmanager/web/__init__.py).
EXCLUDES = [
    "asyncio", "smtplib", "ftplib", "telnetlib", "imaplib", "poplib",
    "nntplib", "xmlrpc", "xml",
    "multiprocessing", "concurrent",
    "curses", "ctypes.macholib", "doctest", "lib2to3", "pdb",
    "pickletools", "pip", "pydoc", "pydoc_data", "setuptools", "sqlite3",
    "test", "unittest",
    # Only qt/gtk/cef backends would use these; Windows uses WebView2.
    "PyQt5", "PyQt6", "PySide2", "PySide6", "qtpy", "gi", "cefpython3",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist",
                        help="Folder to put PAME.exe in (default: dist)")
    out_dir = parser.parse_args().out.resolve()

    try:
        import PyInstaller  # noqa: F401
        import webview  # noqa: F401
    except ImportError as exc:
        print(f"Missing from this Python: {exc.name}.\n"
              "Run:  .venv-build\\Scripts\\python.exe -m pip install -r requirements.txt pyinstaller\n"
              "then: .venv-build\\Scripts\\python.exe build_exe.py")
        return 1

    if not ICON.exists() or (LOGO.exists()
                             and LOGO.stat().st_mtime > ICON.stat().st_mtime):
        print("Drawing the icon from assets/logo.svg first...")
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py")],
                       check=True)

    if not all(path.exists() for path in LOADER):
        print("Drawing the loading card first (takes a minute or two)...")
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_loader.py")],
                       check=True)

    exe = out_dir / "PAME.exe"
    if exe.exists():
        try:
            exe.unlink()
        except PermissionError:
            print(f"{exe} is in use. Close PAME and run the build again.")
            return 1

    # Build into a scratch folder first, then move only the .exe across, so
    # nothing else in the output folder (your data!) is ever deleted.
    work = ROOT / "build"
    staging = work / "out"
    shutil.rmtree(work, ignore_errors=True)

    args = [
        sys.executable, "-m", "PyInstaller",
        str(ROOT / "gui.py"),
        "--name", "PAME",
        "--onefile",        # one self-contained .exe
        "--windowed",       # no console window behind the app
        "--noconfirm",
        "--clean",
        "--paths", str(ROOT / "src"),
        "--icon", str(ICON),
        "--splash", str(SPLASH),   # shown the moment PAME.exe is double-clicked
        "--add-data", f"{UI}{';' if sys.platform == 'win32' else ':'}taskmanager/web/ui",
        "--collect-submodules", "taskmanager",
        "--distpath", str(staging),
        "--workpath", str(work),
        "--specpath", str(work),
    ]
    for module in EXCLUDES:
        args += ["--exclude-module", module]

    print("Building PAME.exe ...")
    result = subprocess.run(args)
    if result.returncode != 0:
        return result.returncode

    built = staging / "PAME.exe"
    if not built.exists():
        print("Build reported success but the .exe is missing.")
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(built), str(exe))
    print(f"\nDone: {exe}  ({exe.stat().st_size / 1_048_576:.1f} MB)")
    print("Copy PAME.exe anywhere you like — it keeps a data folder "
          "next to itself.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
