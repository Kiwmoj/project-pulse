# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build of PULSE as a macOS application bundle.

Build it on a Mac with ``python tools/build_macos.py``. It produces
``dist/PULSE.app``, which runs as it is; the extra steps that turn it into
something the Mac App Store will accept - signing every nested binary with
the sandbox entitlements and wrapping it in a .pkg - are in
``docs/mac-app-store.md``, because they need certificates that belong to a
developer account rather than to this repository.

The database and the logs go to ``~/Library/Application Support/Pulse``.
Inside the App Store sandbox that path is already the application's own
container, so nothing writable is ever placed inside the bundle itself and
an update that replaces the bundle leaves every record where it was.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve()

import sys  # noqa: E402

sys.path.insert(0, str(PROJECT_ROOT))
from pulse.config.constants import (  # noqa: E402
    APP_BUNDLE_ID,
    APP_DISPLAY_NAME,
    APP_ORGANISATION,
    APP_VERSION,
)

datas = [(str(PROJECT_ROOT / "pulse" / "assets"), "pulse/assets")]
hiddenimports = collect_submodules("pulse")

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
    # Universal would need a universal Python and universal wheels; the
    # build is for the architecture it is made on, and the guide says so.
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "pulse" / "assets" / "pulse.icns"),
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

app = BUNDLE(
    coll,
    name="PULSE.app",
    icon=str(PROJECT_ROOT / "pulse" / "assets" / "pulse.icns"),
    bundle_identifier=APP_BUNDLE_ID,
    version=APP_VERSION,
    info_plist={
        "CFBundleName": APP_DISPLAY_NAME,
        "CFBundleDisplayName": APP_DISPLAY_NAME,
        "CFBundleShortVersionString": APP_VERSION,
        "CFBundleVersion": APP_VERSION,
        "CFBundleDevelopmentRegion": "en_GB",
        "LSApplicationCategoryType": "public.app-category.healthcare-fitness",
        "LSMinimumSystemVersion": "11.0",
        "NSHighResolutionCapable": True,
        # Pulse has no network code at all, so it uses no encryption and
        # needs no export compliance questionnaire at each upload.
        "ITSAppUsesNonExemptEncryption": False,
        "NSHumanReadableCopyright": f"{APP_ORGANISATION}",
        # Nothing in Pulse reads the camera, the microphone, contacts,
        # photos, the calendar or location, so no usage description is
        # declared: an application that declares one it does not use is
        # rejected, and rightly.
    },
)
