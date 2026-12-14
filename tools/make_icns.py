"""Render the macOS application icon from the brand mark.

macOS reads a ``.icns`` file: a small container holding the same icon at
each size the Finder, the Dock and the App Store ask for. Apple's own
``iconutil`` builds one, but it only exists on macOS, and the container is
a short header followed by typed blocks - so it is written here instead and
the build works from any machine.

    python tools/make_icns.py

Writes ``pulse/assets/pulse.icns``.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pulse.ui.theme.icons import brand_pixmap  # noqa: E402

TARGET = ROOT / "pulse" / "assets" / "pulse.icns"

#: ``icns`` block type -> pixel size. The ``ic`` types hold PNG data, which
#: is what every macOS since 10.7 reads, and the sizes are the set Apple's
#: own iconset uses: 16 to 1024, each with its retina pair.
BLOCKS: tuple[tuple[bytes, int], ...] = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"icp6", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),  # 512 at 2x
    (b"ic11", 32),  # 16 at 2x
    (b"ic12", 64),  # 32 at 2x
    (b"ic13", 256),  # 128 at 2x
    (b"ic14", 512),  # 256 at 2x
)


def _png_bytes(size: int) -> bytes:
    store = QByteArray()
    buffer = QBuffer(store)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not brand_pixmap(size).save(buffer, "PNG"):
        raise RuntimeError(f"Could not render the brand mark at {size} pixels")
    buffer.close()
    return bytes(store)


def build_icns() -> bytes:
    rendered: dict[int, bytes] = {}
    body = b""
    for block_type, size in BLOCKS:
        payload = rendered.setdefault(size, _png_bytes(size))
        # Each block: four-character type, then its length including these
        # eight bytes, then the image itself.
        body += block_type + struct.pack(">I", len(payload) + 8) + payload
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def main() -> int:
    app = QApplication([])
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(build_icns())
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes, {len(BLOCKS)} entries)")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
