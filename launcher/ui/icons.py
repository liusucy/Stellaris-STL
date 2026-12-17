"""Inline SVG icons rendered to QIcon/QPixmap with the active palette."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import COLORS

_OPEN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
)
_FILL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
    'fill="{color}" stroke="none">'
)

PATHS = {
    "home": '<path d="M3.5 10.5 12 3.5l8.5 7"/><path d="M5.5 9.5v10h13v-10"/><path d="M9.5 19.5v-6h5v6"/>',
    "dlc": '<path d="M12 3.5 21 8l-9 4.5L3 8l9-4.5Z"/><path d="m3 8 9 4.5L21 8"/><path d="M3 8v8l9 4.5L21 16V8"/><path d="M12 12.5v8"/>',
    "mods": '<path d="M10 3.5H5.5a2 2 0 0 0-2 2V10h3.2a1.8 1.8 0 1 0 0 3.5H3.5v5a2 2 0 0 0 2 2H10v-3.2a1.8 1.8 0 1 1 3.5 0v3.2h5a2 2 0 0 0 2-2V14h-3.2a1.8 1.8 0 1 1 0-3.5h3.2V5.5a2 2 0 0 0-2-2H14v3.2a1.8 1.8 0 1 1-3.5 0V3.5Z"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17"/><path d="M12 3.5c2.4 2.3 3.6 5.2 3.6 8.5S14.4 18.2 12 20.5c-2.4-2.3-3.6-5.2-3.6-8.5S9.6 5.8 12 3.5Z"/>',
    "translate": '<path d="M3.5 6h8"/><path d="M7.5 4v2c0 4-1.7 7-4.5 9"/><path d="M5 9c1.2 2.4 3 4.2 5.5 5.2"/><path d="m13 19 3.5-9 3.5 9"/><path d="M14.4 16h4.2"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5V5.5Z"/><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20"/><path d="M8 7.5h8M8 11h6"/>',
    "chat": '<path d="M4.5 5.5h15A1.5 1.5 0 0 1 21 7v8a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3v-3H4.5A1.5 1.5 0 0 1 3 15V7a1.5 1.5 0 0 1 1.5-1.5Z"/><path d="M8 10h8M8 13h5"/>',
    "settings": '<circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1-1.9 1.9-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5v.2h-2.7v-.2a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1-1.9-1.9.1-.1A1.6 1.6 0 0 0 8 15a1.6 1.6 0 0 0-1.5-1H6.3v-2.7h.2a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1 1.9-1.9.1.1a1.6 1.6 0 0 0 1.8.3 1.6 1.6 0 0 0 1-1.5v-.2H15v.2a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1 1.9 1.9-.1.1a1.6 1.6 0 0 0-.3 1.8 1.6 1.6 0 0 0 1.5 1h.2v2.7h-.2a1.6 1.6 0 0 0-1.5 1Z"/>',
    "play": _FILL + '<path d="M8 5.2c0-.8.9-1.3 1.6-.9l10 6.8c.7.5.7 1.5 0 2l-10 6.8c-.7.4-1.6-.1-1.6-.9V5.2Z"/>',
    "refresh": '<path d="M20 6v5h-5"/><path d="M4 18v-5h5"/><path d="M19.5 11a7.5 7.5 0 0 0-13-4.4L4 9"/><path d="M4.5 13a7.5 7.5 0 0 0 13 4.4L20 15"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 16.5v2A2.5 2.5 0 0 0 6.5 21h11a2.5 2.5 0 0 0 2.5-2.5v-2"/>',
    "trash": '<path d="M4 7h16"/><path d="M9 7V4.5h6V7"/><path d="m6.5 7 1 13h9l1-13"/><path d="M10 11v5M14 11v5"/>',
    "folder": '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-10Z"/>',
    "external": '<path d="M14 4h6v6"/><path d="m20 4-9 9"/><path d="M18 14v5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 19V8a1.5 1.5 0 0 1 1.5-1.5H10"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1.5"/>',
    "restore": '<rect x="4" y="8" width="11" height="11" rx="1.5"/><path d="M9 8V5.5A1.5 1.5 0 0 1 10.5 4H19a1.5 1.5 0 0 1 1.5 1.5V14a1.5 1.5 0 0 1-1.5 1.5h-2.5"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    "star": _FILL + '<path d="m12 3.4 2.6 5.3 5.8.8-4.2 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.6 9.5l5.8-.8L12 3.4Z"/>',
    "check": '<path d="m4.5 12.5 5 5 10-11"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><path d="M12 7.6h.01"/>',
    "warning": '<path d="M12 3.8 21 20H3L12 3.8Z"/><path d="M12 9v5"/><path d="M12 17h.01"/>',
    "link": '<path d="M9.5 14.5 14.5 9.5"/><path d="M7.2 16.8 5.8 18.2a4 4 0 0 1-5.6-5.6l3-3a4 4 0 0 1 5.6 0"/><path d="M16.8 7.2l1.4-1.4a4 4 0 0 1 5.6 5.6l-3 3a4 4 0 0 1-5.6 0"/>',
    "github": _FILL + '<path d="M12 .8a11.2 11.2 0 0 0-3.5 21.8c.6.1.8-.2.8-.5v-2c-3.1.7-3.8-1.3-3.8-1.3-.5-1.3-1.2-1.6-1.2-1.6-1-.7.1-.7.1-.7 1.1.1 1.7 1.1 1.7 1.1 1 1.7 2.6 1.2 3.2.9.1-.7.4-1.2.7-1.5-2.5-.3-5.1-1.2-5.1-5.5 0-1.2.4-2.2 1.1-3-.1-.3-.5-1.4.1-2.9 0 0 .9-.3 3.1 1.2a10.8 10.8 0 0 1 5.6 0c2.2-1.5 3.1-1.2 3.1-1.2.6 1.5.2 2.6.1 2.9.7.8 1.1 1.8 1.1 3 0 4.3-2.6 5.2-5.1 5.5.4.4.8 1.1.8 2.2v3.2c0 .3.2.6.8.5A11.2 11.2 0 0 0 12 .8Z"/>',
    "steam": '<circle cx="12" cy="12" r="8.5"/><circle cx="9.2" cy="14.4" r="2.1"/><path d="m7.4 15.7-2.1-.9"/><circle cx="15.4" cy="9" r="2.6"/><path d="m10.8 13.4 2.2-2.1"/><path d="M13.7 6.7c1.6.5 2.7 2 2.7 3.8 0 2.1-1.7 3.8-3.8 3.8-.5 0-1-.1-1.4-.3"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M18.4 5.6l-2.8 2.8M8.4 15.6l-2.8 2.8"/>',
    "shield": '<path d="M12 3 19.5 6v5.5c0 4.5-3.2 7.8-7.5 9.5-4.3-1.7-7.5-5-7.5-9.5V6L12 3Z"/><path d="m8.8 11.8 2.2 2.2 4.4-4.6"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="7" ry="3"/><path d="M5 5.5v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/><path d="M5 11.5v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
    "sync": '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/><path d="M19 12a7 7 0 0 0-12-4L4 11"/><path d="M5 12a7 7 0 0 0 12 4l3-3"/>',
    "monitor": '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8 20h8M12 16.5V20"/>',
    "key": '<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8"/><path d="m16 7 2 2M14 9l2 2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "arrow-right": '<path d="M4 12h15"/><path d="m14 7 5 5-5 5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "package": '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z"/><path d="m4 7.5 8 4.5 8-4.5"/><path d="M12 12v9"/>',
    "copy": '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M5 15H4a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 4 3h9A1.5 1.5 0 0 1 14.5 4.5V5"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.7"/><path d="m4.5 17 4.7-4.2a1.5 1.5 0 0 1 2 0l3.3 3 1.5-1.3a1.5 1.5 0 0 1 2 0l2.5 2.2"/>',
    "user": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.7-3.4 3.3-5.5 7-5.5s6.3 2.1 7 5.5"/>',
}


def _svg(name: str, color: str) -> str:
    body = PATHS.get(name, PATHS["info"])
    opener = _FILL if body.startswith(_FILL) else _OPEN
    if body.startswith(_FILL):
        body = body[len(_FILL):]
    return opener.format(color=color) + body + "</svg>"


@lru_cache(maxsize=256)
def pixmap(name: str, size: int = 18, color: str = "") -> QPixmap:
    color = color or COLORS["text_soft"]
    scale = 2
    result = QPixmap(size * scale, size * scale)
    result.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg(name, color).encode("utf-8")))
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    result.setDevicePixelRatio(scale)
    return result


def icon(name: str, size: int = 18, color: str = "") -> QIcon:
    pix = pixmap(name, size, color)
    return QIcon(pix)
