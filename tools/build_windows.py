"""Build the Windows application from this checkout.

    python tools/build_windows.py

Writes ``dist/PULSE/PULSE.exe`` with everything it needs beside it. The
steps are kept here rather than in a batch file so the version resource can
be written from the one place the version number is defined.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pulse.config.constants import (  # noqa: E402
    APP_DISPLAY_NAME,
    APP_NAME,
    APP_ORGANISATION,
    APP_VERSION,
)

BUILD = ROOT / "build"
VERSION_FILE = BUILD / "version_info.txt"


def _version_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(piece) for piece in version.split(".") if piece.isdigit()]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def write_version_resource() -> Path:
    """The file properties Windows shows for the executable."""
    major, minor, patch, build = _version_tuple(APP_VERSION)
    BUILD.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(
        f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, {build}),
    prodvers=({major}, {minor}, {patch}, {build}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0),
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', '{APP_ORGANISATION}'),
          StringStruct('FileDescription',
                       '{APP_DISPLAY_NAME} - training and study, stored on this computer'),
          StringStruct('FileVersion', '{APP_VERSION}'),
          StringStruct('InternalName', '{APP_NAME}'),
          StringStruct('OriginalFilename', '{APP_DISPLAY_NAME}.exe'),
          StringStruct('ProductName', '{APP_DISPLAY_NAME}'),
          StringStruct('ProductVersion', '{APP_VERSION}'),
        ],
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
""",
        encoding="utf-8",
    )
    return VERSION_FILE


def main() -> int:
    if sys.platform != "win32":
        print("This build produces a Windows application; run it on Windows.")
        return 1

    print("Rendering the application icon ...")
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py")], check=True)

    print("Writing the version resource ...")
    write_version_resource()

    for folder in (ROOT / "dist" / "PULSE", BUILD / "PULSE"):
        if folder.exists():
            shutil.rmtree(folder)

    print("Running PyInstaller ...")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(ROOT / "pulse.spec"),
        ],
        cwd=str(ROOT),
    )
    if result.returncode != 0:
        return result.returncode

    built = ROOT / "dist" / "PULSE" / "PULSE.exe"
    if not built.is_file():
        print("The build finished but no executable was produced.", file=sys.stderr)
        return 1
    size = sum(f.stat().st_size for f in (ROOT / "dist" / "PULSE").rglob("*") if f.is_file())
    print(f"\nBuilt {built}")
    print(f"Folder size: {size / 1024 / 1024:.0f} MB")
    print("Nothing writable is stored there: the database stays in %LOCALAPPDATA%\\Pulse.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
