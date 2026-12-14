# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build of PULSE for Windows.

Build it with ``python tools/build_windows.py``, which writes the icon and
the version resource first and then runs PyInstaller over this file.

Two things matter beyond the usual packaging:

* the SVG icon set must travel with the executable, so ``pulse/assets`` is
  added as data and :mod:`pulse.config.paths` reads it from the unpacked
  bundle folder when the application is frozen;
* nothing writable goes near the installation. The database and the logs
  live under ``%LOCALAPPDATA%\\Pulse`` exactly as they do when Pulse is run
  from source, so an upgrade - or a one-folder build run from a memory
  stick - never carries a student's records away with it.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()

datas = [(str(PROJECT_ROOT / "pulse" / "assets"), "pulse/assets")]

hiddenimports = collect_submodules("pulse")

# Qt ships far more than a local desktop application needs, and every module
# left in makes the download larger without being loaded once.
excludes = [
    "tkinter",
    "pytest",
    "_pytest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSerialPort",
    "PySide6.QtSensors",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtTest",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech",
]

a = Analysis(
    [str(PROJECT_ROOT / "pulse" / "__main__.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PULSE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "pulse" / "assets" / "pulse.ico"),
    version=str(PROJECT_ROOT / "build" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PULSE",
)
