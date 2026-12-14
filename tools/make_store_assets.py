"""Render the images the Microsoft Store and the Windows shell ask for.

A packaged (MSIX) application declares its tiles and icons in its manifest,
and Windows picks the file whose scale matches the display - so each logo is
rendered at every scale rather than one being stretched. They all come from
the same brand mark as the application icon, so there is one drawing to keep
up to date.

    python tools/make_store_assets.py

Writes into ``packaging/assets``. The Store also wants screenshots, which
are photographs of the running application and cannot be generated here;
``docs/microsoft-store.md`` says how to take them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

TARGET = ROOT / "packaging" / "assets"
LOGO = ROOT / "pulse" / "assets" / "icons" / "logo.svg"

#: name -> (width, height) at scale 100, as the manifest refers to them.
LOGOS: dict[str, tuple[int, int]] = {
    "Square44x44Logo": (44, 44),
    "Square71x71Logo": (71, 71),
    "Square150x150Logo": (150, 150),
    "Square310x310Logo": (310, 310),
    "Wide310x150Logo": (310, 150),
    "StoreLogo": (50, 50),
}
#: The scales Windows asks for. 100 is the plain file name.
SCALES = (100, 125, 150, 200, 400)
#: The small tile also needs these sizes for the task bar and Start list.
TARGET_SIZES = (16, 24, 32, 48, 256)
#: Drawn behind the mark where the image must fill its whole frame.
BACKGROUND = "#0B1018"


def _render(width: int, height: int, *, transparent: bool, padding: float) -> QPixmap:
    """The brand mark centred in a ``width`` x ``height`` image."""
    pixmap = QPixmap(QSize(width, height))
    pixmap.fill(
        Qt.GlobalColor.transparent if transparent else QColor(BACKGROUND)
    )
    renderer = QSvgRenderer(QByteArray(LOGO.read_bytes()))
    side = min(width, height) * (1 - padding)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(
        painter,
        QRectF((width - side) / 2, (height - side) / 2, side, side),
    )
    painter.end()
    return pixmap


def _write(pixmap: QPixmap, name: str) -> Path:
    path = TARGET / name
    if not pixmap.save(str(path), "PNG"):
        raise RuntimeError(f"Could not write {path}")
    return path


def main() -> int:
    app = QApplication([])
    TARGET.mkdir(parents=True, exist_ok=True)
    written = 0

    for name, (width, height) in LOGOS.items():
        for scale in SCALES:
            # A tile sits on the Start menu's own colour, so it is drawn with
            # a transparent background and a little room around the mark.
            pixmap = _render(
                round(width * scale / 100),
                round(height * scale / 100),
                transparent=True,
                padding=0.14 if width == height else 0.3,
            )
            suffix = "" if scale == 100 else f".scale-{scale}"
            _write(pixmap, f"{name}{suffix}.png")
            written += 1

    # The task bar and the Start list read these out of the small logo.
    for size in TARGET_SIZES:
        _write(
            _render(size, size, transparent=True, padding=0.0),
            f"Square44x44Logo.targetsize-{size}.png",
        )
        _write(
            _render(size, size, transparent=False, padding=0.1),
            f"Square44x44Logo.targetsize-{size}_altform-unplated.png",
        )
        written += 2

    # The one image the Store listing itself shows beside the name.
    _write(_render(300, 300, transparent=False, padding=0.12), "StoreDisplayIcon.png")
    written += 1

    print(f"Wrote {written} images to {TARGET}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
