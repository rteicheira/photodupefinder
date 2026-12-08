"""Builds the Windows app for a GitHub release.

    .venv\\Scripts\\python.exe -m pip install -r requirements-build.txt
    .venv\\Scripts\\python.exe build_exe.py

Makes dist\\PhotoDupeFinder\\ (PhotoDupeFinder.exe plus the files it needs) and
dist\\PhotoDupeFinder-v<version>-windows-x64.zip to attach to the release.
The version comes from photodupe/__init__.py.
"""
import os
import shutil
import struct
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import PyInstaller.__main__  # noqa: E402

from photodupe import __version__  # noqa: E402

NAME = "PhotoDupeFinder"
DIST = os.path.join(ROOT, "dist")
WORK = os.path.join(ROOT, "build")
APP_DIR = os.path.join(DIST, NAME)
ZIP = os.path.join(DIST, f"{NAME}-v{__version__}-windows-x64.zip")


def version_file() -> str:
    """Windows file properties (right-click > Properties > Details)."""
    parts = [int(p) for p in __version__.split(".")] + [0, 0, 0]
    v = tuple(parts[:4])
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('FileDescription', 'Photo Dupe Finder'),
      StringStruct('ProductName', 'Photo Dupe Finder'),
      StringStruct('FileVersion', '{__version__}'),
      StringStruct('ProductVersion', '{__version__}'),
      StringStruct('OriginalFilename', '{NAME}.exe'),
      StringStruct('LegalCopyright', 'See LICENSE')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    os.makedirs(WORK, exist_ok=True)
    path = os.path.join(WORK, "version_info.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def main() -> None:
    if struct.calcsize("P") != 8:
        sys.exit("Build with 64-bit Python.")
    icon = os.path.join(ROOT, "assets", "icon.ico")
    PyInstaller.__main__.run([
        os.path.join(ROOT, "PhotoDupeFinder.pyw"),
        "--name", NAME,
        "--onedir",        # a folder, not one big exe: starts faster, fewer antivirus false alarms
        "--windowed",      # no console window
        "--icon", icon,
        "--version-file", version_file(),
        # the app looks for its icons in <app>/assets (see ASSETS in gui.py)
        "--add-data", f"{icon}{os.pathsep}assets",
        "--add-data", f"{os.path.join(ROOT, 'assets', 'icon.png')}{os.pathsep}assets",
        # image libraries load their native parts dynamically: collect them whole
        "--collect-all", "pillow_heif",
        "--collect-all", "rawpy",
        "--distpath", DIST,
        "--workpath", WORK,
        "--specpath", WORK,
        "--noconfirm",
        "--clean",
    ])
    for doc in ("LICENSE", "README.md"):
        shutil.copy2(os.path.join(ROOT, doc), APP_DIR)

    if os.path.exists(ZIP):
        os.remove(ZIP)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for folder, _, files in os.walk(APP_DIR):
            for fn in files:
                full = os.path.join(folder, fn)
                z.write(full, os.path.relpath(full, DIST))  # zip contains PhotoDupeFinder\...
    print(f"\nBuilt {APP_DIR}\\{NAME}.exe")
    print(f"Release zip: {ZIP} ({os.path.getsize(ZIP) / 2**20:.0f} MB)")


if __name__ == "__main__":
    main()
