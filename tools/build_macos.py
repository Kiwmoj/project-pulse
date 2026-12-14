"""Build PULSE as a macOS application, and optionally sign it for the Store.

Run it on a Mac:

    python3 tools/build_macos.py              # dist/PULSE.app, unsigned
    python3 tools/build_macos.py --sign       # signed and wrapped as a .pkg

Signing needs an Apple Developer Program membership and the two certificates
it issues - "3rd Party Mac Developer Application" and "3rd Party Mac
Developer Installer". Without them the unsigned build still runs on the
machine that made it, which is enough to test; docs/mac-app-store.md walks
through the rest.

This script refuses to run anywhere but macOS, rather than producing
something that looks like a Mac application and is not one.
"""

from __future__ import annotations

import argparse
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pulse.config.constants import APP_BUNDLE_ID, APP_VERSION  # noqa: E402

APP = ROOT / "dist" / "PULSE.app"
PKG = ROOT / "dist" / f"PULSE-{APP_VERSION}.pkg"
ENTITLEMENTS = ROOT / "packaging" / "macos" / "Pulse.entitlements"
INHERIT = ROOT / "packaging" / "macos" / "Pulse.inherit.entitlements"

APP_CERT = "3rd Party Mac Developer Application"
INSTALLER_CERT = "3rd Party Mac Developer Installer"


def _run(command: list[str]) -> None:
    print("  $", " ".join(command))
    subprocess.run(command, check=True)


def _identity(prefix: str) -> str | None:
    """The first installed signing identity whose name starts with ``prefix``."""
    found = subprocess.run(
        ["security", "find-identity", "-v", "-p", "codesigning"],
        capture_output=True,
        text=True,
    ).stdout
    for line in found.splitlines():
        if prefix in line and '"' in line:
            return line.split('"')[1]
    return None


def build() -> None:
    print("Rendering the application icon ...")
    _run([sys.executable, str(ROOT / "tools" / "make_icns.py")])

    if APP.exists():
        shutil.rmtree(APP)
    print("Running PyInstaller ...")
    _run([
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        str(ROOT / "pulse-macos.spec"),
    ])
    if not APP.is_dir():
        raise SystemExit("The build finished but no application bundle was produced.")

    plist = APP / "Contents" / "Info.plist"
    with plist.open("rb") as handle:
        info = plistlib.load(handle)
    print(f"\nBuilt {APP}")
    print(f"  identifier : {info.get('CFBundleIdentifier')}")
    print(f"  version    : {info.get('CFBundleShortVersionString')}")
    print(f"  minimum OS : {info.get('LSMinimumSystemVersion')}")


def sign() -> None:
    """Sign every nested binary, then the bundle, then wrap it in a .pkg.

    The order matters: macOS validates a signature from the inside out, so
    anything that is signed after the thing containing it invalidates that
    container's signature.
    """
    application = _identity(APP_CERT)
    installer = _identity(INSTALLER_CERT)
    if not application or not installer:
        raise SystemExit(
            "The App Store certificates are not installed on this Mac.\n"
            f"  looked for: {APP_CERT} / {INSTALLER_CERT}\n"
            "Create them in Xcode (Settings > Accounts > Manage Certificates)\n"
            "or on the Apple Developer site, then run this again."
        )

    print(f"\nSigning with: {application}")
    nested = [
        path
        for path in sorted(APP.rglob("*"), key=lambda p: len(p.parts), reverse=True)
        if path.is_file()
        and (path.suffix in {".so", ".dylib"} or ".framework" in str(path))
    ]
    for path in nested:
        _run([
            "codesign", "--force", "--timestamp=none", "--sign", application,
            "--entitlements", str(INHERIT), str(path),
        ])
    _run([
        "codesign", "--force", "--timestamp=none", "--sign", application,
        "--entitlements", str(ENTITLEMENTS), str(APP),
    ])
    _run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(APP)])

    if PKG.exists():
        PKG.unlink()
    print(f"\nWrapping it for upload: {PKG.name}")
    _run([
        "productbuild", "--component", str(APP), "/Applications",
        "--sign", installer, str(PKG),
    ])
    print(f"\nUpload {PKG} with Transporter, or:")
    print(
        "  xcrun altool --upload-app -f "
        f"{PKG} -t macos -u <apple-id> -p <app-specific-password>"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sign",
        action="store_true",
        help="Sign for the Mac App Store and build the .pkg to upload.",
    )
    args = parser.parse_args()

    if sys.platform != "darwin":
        print(
            "A macOS application can only be built on macOS: the bundle needs\n"
            "Apple's own tools (codesign, productbuild) and the Qt libraries\n"
            "for that platform. On Windows, build the Windows application with\n"
            "tools/build_windows.py instead.",
            file=sys.stderr,
        )
        return 1

    build()
    if args.sign:
        sign()
    else:
        print(
            "\nUnsigned: it runs on this Mac. For the App Store, run again "
            "with --sign,\nand read docs/mac-app-store.md first - the identifier "
            f"({APP_BUNDLE_ID})\nmust match the one registered to your developer account."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
