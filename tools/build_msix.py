"""Assemble the Microsoft Store (MSIX) package of PULSE.

    python tools/build_msix.py              # package layout, ready to pack
    python tools/build_msix.py --pack       # also run makeappx, if the SDK is here
    python tools/build_msix.py --pack --sign  # and sign it for local installation

What it does, in order: build the Windows application if it is not already
built, render the manifest from this repository's constants and the identity
Partner Center issued, copy the application and the tile images into one
folder, and - when asked, and when the Windows SDK is installed - pack that
folder into a single .msix.

A package for the Store does not have to be signed: Partner Center signs it
during submission. Signing is only needed to install the package on this
machine to try it, which is what --sign is for.

docs/microsoft-store.md carries the rest: reserving the name, what to put
in the listing, and what Microsoft will ask.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pulse.config.constants import (  # noqa: E402
    APP_DISPLAY_NAME,
    APP_TAGLINE,
    APP_VERSION,
)

PACKAGING = ROOT / "packaging"
TEMPLATE = PACKAGING / "AppxManifest.template.xml"
IDENTITY_FILE = PACKAGING / "store-identity.json"
EXAMPLE_IDENTITY = PACKAGING / "store-identity.example.json"
ASSETS = PACKAGING / "assets"
APPLICATION = ROOT / "dist" / "PULSE"
LAYOUT = ROOT / "dist" / "msix"
PACKAGE = ROOT / "dist" / f"PULSE-{APP_VERSION}.msix"

DESCRIPTION = (
    f"{APP_TAGLINE} Training, schedule and study records for students, "
    "stored on this computer. No account, no network, nothing shared."
)
#: Partner Center rejects a fourth number that is not zero: it reserves the
#: revision field for the Store's own use.
STORE_VERSION = ".".join(APP_VERSION.split(".")[:3] + ["0"])


def read_identity() -> tuple[dict[str, str], bool]:
    """The Partner Center values, and whether they are real ones."""
    source = IDENTITY_FILE if IDENTITY_FILE.is_file() else EXAMPLE_IDENTITY
    values = {
        key: value
        for key, value in json.loads(source.read_text(encoding="utf-8")).items()
        if not key.startswith("_")
    }
    return values, source is IDENTITY_FILE


def check_identity(values: dict[str, str]) -> list[str]:
    """What the Store would refuse, said here instead of after an upload."""
    problems: list[str] = []
    name = values.get("identity_name", "")
    if not re.fullmatch(r"[A-Za-z0-9.\-]{3,50}", name):
        problems.append(
            f"identity_name {name!r} must be 3-50 characters of letters, "
            "digits, dots and dashes"
        )
    publisher = values.get("publisher", "")
    if not publisher.startswith("CN="):
        problems.append(f"publisher {publisher!r} must be a distinguished name (CN=...)")
    if not values.get("publisher_display_name"):
        problems.append("publisher_display_name is empty")
    if len(values.get("short_name", "")) > 40:
        problems.append("short_name is longer than the 40 characters a tile shows")
    return problems


def render_manifest(values: dict[str, str]) -> str:
    return TEMPLATE.read_text(encoding="utf-8").format(
        identity_name=values["identity_name"],
        publisher=values["publisher"],
        publisher_display_name=values["publisher_display_name"],
        version=STORE_VERSION,
        display_name=APP_DISPLAY_NAME,
        short_name=values.get("short_name", APP_DISPLAY_NAME),
        description=DESCRIPTION,
    )


#: Where tools/fetch_sdk_tools.py unpacks the build tools, so packing works
#: without installing the SDK - which wants administrator rights that a
#: school laptop often will not give.
LOCAL_SDK = ROOT / ".sdk" / "pkg" / "bin"


def find_sdk_tool(name: str) -> Path | None:
    """The newest copy of ``name``, from the local tools or an installed SDK.

    Looked for in three places, nearest first: the folder PULSE_SDK_BIN
    names, the build tools unpacked into .sdk by fetch_sdk_tools.py, and a
    Windows SDK installed on the machine.
    """
    override = os.environ.get("PULSE_SDK_BIN")
    if override and (Path(override) / name).is_file():
        return Path(override) / name

    found: list[Path] = []
    if LOCAL_SDK.is_dir():
        found.extend(LOCAL_SDK.glob(f"*/x64/{name}"))
    for root in (
        Path(r"C:\Program Files (x86)\Windows Kits\10\bin"),
        Path(r"C:\Program Files\Windows Kits\10\bin"),
    ):
        if root.is_dir():
            found.extend(root.glob(f"*/x64/{name}"))
    return max(found, key=lambda path: path.parent.parent.name) if found else None


def build_application() -> None:
    if (APPLICATION / "PULSE.exe").is_file():
        print(f"Using the application already built in {APPLICATION}")
        return
    print("Building the Windows application first ...")
    subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build_windows.py")], check=True
    )


def build_layout(values: dict[str, str]) -> Path:
    """One folder holding exactly what the package contains."""
    if LAYOUT.exists():
        shutil.rmtree(LAYOUT)
    LAYOUT.mkdir(parents=True)

    shutil.copytree(APPLICATION, LAYOUT / "PULSE")
    shutil.copytree(ASSETS, LAYOUT / "assets")
    (LAYOUT / "AppxManifest.xml").write_text(render_manifest(values), encoding="utf-8")

    files = [path for path in LAYOUT.rglob("*") if path.is_file()]
    size = sum(path.stat().st_size for path in files)
    print(f"\nPackage layout: {LAYOUT}")
    print(f"  {len(files)} files, {size / 1024 / 1024:.0f} MB")
    return LAYOUT


def pack() -> Path:
    makeappx = find_sdk_tool("makeappx.exe")
    if makeappx is None:
        print(
            "\nmakeappx.exe was not found, so the layout cannot be packed here.\n"
            "The quickest way to get it needs no administrator rights:\n\n"
            "    python tools/fetch_sdk_tools.py\n\n"
            "(or install the whole SDK with\n"
            "    winget install Microsoft.WindowsSDK.10.0.26100\n"
            "which does need them).\n\n"
            "then run this again with --pack. The layout folder above is\n"
            "complete either way: the MSIX Packaging Tool and Visual Studio\n"
            "both accept it, and on a machine with the SDK one command packs it:\n\n"
            f"    makeappx pack /d {LAYOUT} /p {PACKAGE}",
            file=sys.stderr,
        )
        raise SystemExit(2)

    if PACKAGE.exists():
        PACKAGE.unlink()
    print(f"\nPacking with {makeappx}")
    subprocess.run(
        [str(makeappx), "pack", "/o", "/d", str(LAYOUT), "/p", str(PACKAGE)],
        check=True,
    )
    print(f"Built {PACKAGE} ({PACKAGE.stat().st_size / 1024 / 1024:.0f} MB)")
    return PACKAGE


def sign(package: Path) -> None:
    """Sign for local installation. The Store signs its own copy."""
    signtool = find_sdk_tool("signtool.exe")
    certificate = PACKAGING / "pulse-local-test.pfx"
    if signtool is None:
        raise SystemExit("signtool.exe is part of the Windows SDK, which is not here.")
    if not certificate.is_file():
        raise SystemExit(
            f"No test certificate at {certificate}.\n"
            "Make one in PowerShell (the subject must match the manifest's\n"
            "Publisher exactly), then export it as a .pfx:\n\n"
            '    New-SelfSignedCertificate -Type Custom -Subject "CN=..." '
            '-KeyUsage DigitalSignature -CertStoreLocation "Cert:\\CurrentUser\\My" '
            '-TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3")\n\n'
            "This is only for trying the package on this machine; it has\n"
            "nothing to do with the Store, which signs its own copy."
        )
    subprocess.run(
        [str(signtool), "sign", "/fd", "SHA256", "/a", "/f", str(certificate), str(package)],
        check=True,
    )
    print(f"Signed {package}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", action="store_true", help="Pack the layout into a .msix.")
    parser.add_argument(
        "--sign",
        action="store_true",
        help="Sign the packed .msix so it can be installed on this machine.",
    )
    args = parser.parse_args()

    if sys.platform != "win32":
        print("The MSIX build needs Windows.", file=sys.stderr)
        return 1

    values, real = read_identity()
    problems = check_identity(values)
    if problems and real:
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    if not real:
        print(
            f"No {IDENTITY_FILE.name}, so the placeholder identity is used.\n"
            "The package will install locally but Partner Center will refuse\n"
            "it: copy store-identity.example.json and fill it in from\n"
            "Partner Center > Product management > Product identity.\n"
        )

    build_application()
    build_layout(values)
    print(f"  identity   : {values['identity_name']}")
    print(f"  publisher  : {values['publisher']}")
    print(f"  version    : {STORE_VERSION}")

    if args.pack:
        package = pack()
        if args.sign:
            sign(package)
    else:
        print("\nRun again with --pack to build the .msix itself.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
