"""Fetch makeappx.exe and signtool.exe without installing the Windows SDK.

Packing an MSIX needs makeappx.exe. The full SDK installer wants
administrator rights, which a school or work laptop often will not give, so
this takes the same tools from the package Microsoft publishes for build
servers - Microsoft.Windows.SDK.BuildTools on nuget.org - and unpacks them
into .sdk beside the project, which tools/build_msix.py then finds.

    python tools/fetch_sdk_tools.py

Nothing is installed, nothing is elevated, nothing is added to PATH, and
the folder can be deleted at any time. Every executable is checked against
its Authenticode signature before being kept: if any one of them is not
signed by Microsoft, the whole download is thrown away.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESTINATION = ROOT / ".sdk"
PACKAGE = "microsoft.windows.sdk.buildtools"
INDEX = f"https://api.nuget.org/v3-flatcontainer/{PACKAGE}/index.json"
WANTED = ("makeappx.exe", "signtool.exe", "makepri.exe")


def latest_version() -> str:
    """The newest release on nuget.org, ignoring previews."""
    with urllib.request.urlopen(INDEX, timeout=60) as response:  # noqa: S310
        versions = json.load(response)["versions"]
    stable = [version for version in versions if "-" not in version]
    if not stable:
        raise SystemExit("nuget.org listed no released version of the build tools.")
    return stable[-1]


def signed_by_microsoft(path: Path) -> bool:
    """Whether Windows itself vouches for this executable."""
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"$s = Get-AuthenticodeSignature '{path}'; "
            "Write-Output \"$($s.Status)|$($s.SignerCertificate.Subject)\"",
        ],
        capture_output=True,
        text=True,
    )
    status, _, subject = result.stdout.strip().partition("|")
    return status == "Valid" and "O=Microsoft Corporation" in subject


def main() -> int:
    if sys.platform != "win32":
        print("These are Windows tools.", file=sys.stderr)
        return 1

    version = latest_version()
    url = (
        f"https://api.nuget.org/v3-flatcontainer/{PACKAGE}/{version}/"
        f"{PACKAGE}.{version}.nupkg"
    )
    DESTINATION.mkdir(parents=True, exist_ok=True)
    archive = DESTINATION / "buildtools.nupkg"

    print(f"Downloading {PACKAGE} {version} ...")
    with urllib.request.urlopen(url, timeout=300) as response:  # noqa: S310
        archive.write_bytes(response.read())
    print(f"  {archive.stat().st_size / 1024 / 1024:.0f} MB")

    unpacked = DESTINATION / "pkg"
    if unpacked.exists():
        shutil.rmtree(unpacked)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(unpacked)
    archive.unlink()

    binaries = sorted(unpacked.glob("bin/*/x64"))
    if not binaries:
        shutil.rmtree(DESTINATION)
        raise SystemExit("The package did not hold the tools it was expected to.")
    folder = binaries[-1]

    print("Checking the signatures ...")
    for name in WANTED:
        tool = folder / name
        if not tool.is_file():
            shutil.rmtree(DESTINATION)
            raise SystemExit(f"{name} is not in the package; nothing was kept.")
        if not signed_by_microsoft(tool):
            shutil.rmtree(DESTINATION)
            raise SystemExit(
                f"{name} is not signed by Microsoft. The whole download has been "
                "deleted; do not use it."
            )
        print(f"  {name:14} signed by Microsoft Corporation")

    print(f"\nReady: {folder}")
    print("tools/build_msix.py finds these on its own - run it with --pack.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
