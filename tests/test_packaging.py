"""The Windows Store package, checked without the tools that build it.

Packing an MSIX needs the Windows SDK, and submitting one needs an account;
neither is available to a test. What a test can do is make sure the package
describes the application honestly and names nothing that is not there -
which is what an upload is rejected for.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from pulse.config.constants import APP_DISPLAY_NAME, APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

build_msix = pytest.importorskip("build_msix")

NAMESPACES = {
    "m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "rescap": (
        "http://schemas.microsoft.com/appx/manifest/foundation/windows10/"
        "restrictedcapabilities"
    ),
}


@pytest.fixture
def manifest() -> ElementTree.Element:
    values, _real = build_msix.read_identity()
    return ElementTree.fromstring(build_msix.render_manifest(values))


def test_the_manifest_is_well_formed_and_says_who_it_is(
    manifest: ElementTree.Element,
) -> None:
    identity = manifest.find("m:Identity", NAMESPACES)
    assert identity is not None
    assert identity.get("Version") == build_msix.STORE_VERSION
    assert identity.get("ProcessorArchitecture") == "x64"

    properties = manifest.find("m:Properties", NAMESPACES)
    assert properties is not None
    assert properties.findtext("m:DisplayName", namespaces=NAMESPACES) == APP_DISPLAY_NAME
    description = properties.findtext("m:Description", namespaces=NAMESPACES) or ""
    assert 0 < len(description) <= 2048


def test_the_store_version_always_ends_in_zero() -> None:
    """Partner Center keeps the fourth number for itself and rejects any other."""
    assert build_msix.STORE_VERSION.startswith(APP_VERSION.rsplit(".", 1)[0])
    assert build_msix.STORE_VERSION.endswith(".0")
    assert len(build_msix.STORE_VERSION.split(".")) == 4


def test_every_image_the_manifest_names_exists(manifest: ElementTree.Element) -> None:
    """A tile that points at a file which is not there fails validation."""
    named: set[str] = set()
    logo = manifest.findtext("m:Properties/m:Logo", namespaces=NAMESPACES)
    assert logo
    named.add(logo)
    for element in manifest.iter():
        for key, value in element.attrib.items():
            if key.endswith("Logo") or key == "Image":
                named.add(value)

    assert len(named) >= 6
    for reference in named:
        path = ROOT / "packaging" / reference.replace("\\", "/")
        assert path.is_file(), f"{reference} is named in the manifest but not present"


def test_the_scaled_tiles_are_all_rendered() -> None:
    """Windows picks the file matching the display, so each scale is there."""
    assets = ROOT / "packaging" / "assets"
    for name in ("Square150x150Logo", "Square44x44Logo", "Wide310x150Logo"):
        for scale in (100, 125, 150, 200, 400):
            suffix = "" if scale == 100 else f".scale-{scale}"
            assert (assets / f"{name}{suffix}.png").is_file(), f"{name}{suffix}"


def test_pulse_asks_for_the_two_capabilities_it_uses_and_no_more(
    manifest: ElementTree.Element,
) -> None:
    """runFullTrust, and outgoing network for the optional account.

    Location, the microphone, the camera, the documents library: a packaged
    application that asks for any of them has to justify it at review, and
    PULSE needs none of them. internetClient was added when accounts were,
    and is the honest declaration of what the application can now do - a
    runFullTrust application can open a socket regardless, so what matters is
    that the manifest says so where a reviewer will read it.
    """
    capabilities = manifest.find("m:Capabilities", NAMESPACES)
    assert capabilities is not None
    declared = {
        child.get("Name") for child in capabilities if child.get("Name") is not None
    }
    assert declared == {"runFullTrust", "internetClient"}


def test_nothing_can_connect_to_pulse(manifest: ElementTree.Element) -> None:
    """internetClientServer would let something dial in. PULSE never listens."""
    capabilities = manifest.find("m:Capabilities", NAMESPACES)
    assert capabilities is not None
    declared = {
        child.get("Name") for child in capabilities if child.get("Name") is not None
    }
    assert "internetClientServer" not in declared
    assert "privateNetworkClientServer" not in declared


def test_the_manifest_points_at_the_executable_the_build_produces(
    manifest: ElementTree.Element,
) -> None:
    application = manifest.find("m:Applications/m:Application", NAMESPACES)
    assert application is not None
    assert application.get("Executable") == "PULSE\\PULSE.exe"
    assert application.get("EntryPoint") == "Windows.FullTrustApplication"
    # The Windows spec is what puts it at that path.
    spec = (ROOT / "pulse.spec").read_text(encoding="utf-8")
    assert 'name="PULSE"' in spec


def test_an_identity_the_store_would_refuse_is_refused_here() -> None:
    good = {
        "identity_name": "12345Student.PULSE",
        "publisher": "CN=12345678-1234-1234-1234-1234567890AB",
        "publisher_display_name": "A Student",
        "short_name": "PULSE",
    }
    assert build_msix.check_identity(good) == []

    for broken, expected in (
        ({**good, "identity_name": "no spaces allowed"}, "identity_name"),
        ({**good, "publisher": "A Student"}, "publisher"),
        ({**good, "publisher_display_name": ""}, "publisher_display_name"),
        ({**good, "short_name": "x" * 41}, "short_name"),
    ):
        problems = build_msix.check_identity(broken)
        assert problems and expected in problems[0]


def test_the_example_identity_is_there_to_be_copied() -> None:
    """The real file is personal to whoever submits; the example is not."""
    assert build_msix.EXAMPLE_IDENTITY.is_file()
    values, real = build_msix.read_identity()
    if not build_msix.IDENTITY_FILE.is_file():
        assert real is False
        assert "00000" in values["identity_name"]


def test_the_tools_are_looked_for_where_they_can_actually_be(monkeypatch) -> None:
    """Packing must not depend on an SDK install the machine may refuse.

    The SDK installer wants administrator rights. The same tools come from
    Microsoft's build-tools package without any, so the build looks in the
    local folder first and only then at an installed SDK.
    """
    monkeypatch.setenv("PULSE_SDK_BIN", str(Path(__file__).parent))
    marker = Path(__file__).name
    assert build_msix.find_sdk_tool(marker) == Path(__file__).parent / marker

    monkeypatch.delenv("PULSE_SDK_BIN")
    assert build_msix.find_sdk_tool("definitely-not-a-tool.exe") is None
    assert build_msix.LOCAL_SDK.parts[-3:] == (".sdk", "pkg", "bin")
