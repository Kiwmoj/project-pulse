"""Theme-aware icon rendering.

The bundled SVGs are stroked with ``currentColor``; this module swaps that
token for a colour from the active theme and rasterises the result at the
display's pixel ratio, so one icon set serves every theme at any DPI.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from pulse.config import paths
from pulse.core.logging_setup import get_logger

logger = get_logger(__name__)

_FALLBACK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="12" r="8"/></svg>'
)


@lru_cache(maxsize=128)
def svg_source(name: str) -> str:
    """Raw SVG text for ``name``, or a neutral placeholder if it is missing."""
    path = paths.icon_file(name)
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        logger.warning("Icon not found: %s", path)
        return _FALLBACK_SVG


@lru_cache(maxsize=512)
def _render(name: str, color: str, size: int, ratio: float) -> QPixmap:
    source = svg_source(name).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(source.encode("utf-8")))
    scaled = max(1, int(round(size * ratio)))
    pixmap = QPixmap(QSize(scaled, scaled))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, scaled, scaled))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def pixmap(name: str, color: str, size: int = 18, ratio: float = 1.0) -> QPixmap:
    """A recoloured icon bitmap. Results are cached per name/colour/size."""
    return _render(name, color, size, round(max(1.0, ratio), 2))


def icon(name: str, color: str, size: int = 18, ratio: float = 1.0) -> QIcon:
    """A :class:`QIcon` of one recoloured SVG."""
    return QIcon(pixmap(name, color, size, ratio))


def clear_cache() -> None:
    """Drop rendered icons, e.g. after a theme change."""
    _render.cache_clear()


def brand_pixmap(size: int = 32, ratio: float = 1.0) -> QPixmap:
    """The PULSE brand mark at ``size`` logical pixels."""
    source = _brand_source()
    renderer = QSvgRenderer(QByteArray(source.encode("utf-8")))
    scaled = max(1, int(round(size * ratio)))
    result = QPixmap(QSize(scaled, scaled))
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, scaled, scaled))
    painter.end()
    result.setDevicePixelRatio(ratio)
    return result


@lru_cache(maxsize=1)
def _brand_source() -> str:
    path = paths.ASSETS_DIR / "icons" / "logo.svg"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:  # pragma: no cover - asset ships with the package
        logger.warning("Brand mark not found: %s", path)
        return _FALLBACK_SVG


def app_icon() -> QIcon:
    """Window and taskbar icon, rendered at the sizes Windows asks for."""
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(brand_pixmap(size))
    return result
