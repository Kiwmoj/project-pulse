"""Render the Windows application icon from the brand mark.

Windows reads several square sizes out of one .ico - 16 pixels in the task
bar, 256 in a large icon view - and picks the nearest rather than scaling a
single image, so every size is rendered from the SVG and written into one
file. Qt's own ICO writer stores a single image, so the small container
around the PNGs is assembled here.

Run it after changing ``pulse/assets/icons/logo.svg``:

    python tools/make_icon.py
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

#: The sizes Windows asks for, from the task bar to the large icon view.
SIZES = (16, 24, 32, 48, 64, 128, 256)
TARGET = ROOT / "pulse" / "assets" / "pulse.ico"


def _png_bytes(size: int) -> bytes:
    """The brand mark at one size, as PNG."""
    # The byte array is held in a name of its own: a temporary one is freed
    # while the buffer still points at it.
    store = QByteArray()
    buffer = QBuffer(store)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not brand_pixmap(size).save(buffer, "PNG"):
        raise RuntimeError(f"Could not render the brand mark at {size} pixels")
    buffer.close()
    return bytes(store)


def build_ico(sizes: tuple[int, ...] = SIZES) -> bytes:
    images = [(size, _png_bytes(size)) for size in sizes]
    # ICONDIR: reserved, type 1 (icon), image count.
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    directory = b""
    body = b""
    for size, payload in images:
        # 256 is written as 0 in the directory, which is how the format says
        # "the largest size".
        stored = 0 if size >= 256 else size
        directory += struct.pack(
            "<BBBBHHII", stored, stored, 0, 0, 1, 32, len(payload), offset
        )
        offset += len(payload)
        body += payload
    return header + directory + body


def main() -> int:
    app = QApplication([])
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(build_ico())
    print(f"Wrote {TARGET} ({TARGET.stat().st_size} bytes, {len(SIZES)} sizes)")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
