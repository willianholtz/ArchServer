"""Ícones do ArchServer (FASE 12).

Tenta usar o ícone do tema gráfico do sistema (Breeze/Adwaita/etc.) para
respeitar o ambiente do usuário; se o tema não tiver o ícone, desenha um
glifo geométrico próprio no mesmo traço, garantindo consistência entre
KDE, GNOME e XFCE.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

#: Nome do ícone no banco de ícones do sistema, por módulo.
SYSTEM_ICONS: dict[str, str] = {
    "dashboard": "view-list-details",
    "dhcp": "network-wired",
    "adblock": "edit-ban",
    "samba": "folder-network",
    "firewall": "security-high",
    "network": "network-transmit-receive",
    "diagnostics": "utilities-system-monitor",
    "settings": "preferences-system",
    "help": "help-contents",
}

_CANVAS = 24.0


def module_icon(key: str, color: str = "#5b6472", size: int = 18) -> QIcon:
    """Retorna o ícone do módulo, com fallback desenhado (nunca nulo)."""
    name = SYSTEM_ICONS.get(key)
    if name:
        themed = QIcon.fromTheme(name)
        if not themed.isNull():
            return themed
    return _drawn_icon(key, color, size)


def _drawn_icon(key: str, color: str, size: int) -> QIcon:
    icon = QIcon()
    for px in {size, size * 2}:
        icon.addPixmap(_render(key, color, px))
    return icon


def _render(key: str, color: str, px: int) -> QPixmap:
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(px / _CANVAS, px / _CANVAS)

    pen = QPen(QColor(color))
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    _draw(p, key, QColor(color))
    p.end()
    return pm


def _rect(p: QPainter, x: float, y: float, w: float, h: float, r: float = 2.0) -> None:
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def _draw(p: QPainter, key: str, color: QColor) -> None:
    if key == "dashboard":
        for x, y in ((4, 4), (13, 4), (4, 13), (13, 13)):
            _rect(p, x, y, 7, 7)
        return

    if key == "adblock":
        # Símbolo universal de proibição: círculo + diagonal.
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawLine(8.3, 15.7, 15.7, 8.3)
        return

    if key == "dhcp":
        _rect(p, 3, 11, 18, 8, 2.5)
        p.setBrush(color)
        for x in (7, 11.5, 16):
            p.drawEllipse(QRectF(x - 1.1, 14, 2.2, 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(12, 11, 12, 7)
        p.drawArc(QRectF(8.5, 2.5, 7, 7), 200 * 16, 140 * 16)
        return

    if key == "samba":
        pts = [
            QPointF(3, 19),
            QPointF(3, 6),
            QPointF(9, 6),
            QPointF(11, 8.5),
            QPointF(21, 8.5),
            QPointF(21, 19),
            QPointF(3, 19),
        ]
        p.drawPolyline(pts)
        return

    if key == "firewall":
        path = QPainterPath()
        path.moveTo(12, 2.5)
        path.lineTo(19.5, 5.5)
        path.lineTo(19.5, 11.5)
        path.cubicTo(19.5, 16.5, 16.5, 19.8, 12, 21.5)
        path.cubicTo(7.5, 19.8, 4.5, 16.5, 4.5, 11.5)
        path.lineTo(4.5, 5.5)
        path.closeSubpath()
        p.drawPath(path)
        return

    if key == "network":
        centers = [(5.5, 6.5), (18.5, 6.5), (12, 18)]
        p.drawLine(5.5, 6.5, 18.5, 6.5)
        p.drawLine(5.5, 6.5, 12, 18)
        p.drawLine(18.5, 6.5, 12, 18)
        for cx, cy in centers:
            p.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))
        return

    if key == "diagnostics":
        p.drawEllipse(QRectF(3.5, 4.5, 17, 17))
        p.drawLine(12, 12, 16.5, 8)
        p.setBrush(color)
        p.drawEllipse(QRectF(10.9, 10.9, 2.2, 2.2))
        return

    if key == "settings":
        p.drawEllipse(QRectF(7.5, 7.5, 9, 9))
        p.drawEllipse(QRectF(10.4, 10.4, 3.2, 3.2))
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(
                12 + math.cos(a) * 7.6, 12 + math.sin(a) * 7.6,
                12 + math.cos(a) * 10.6, 12 + math.sin(a) * 10.6,
            )
        return

    if key == "help":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        font = QFont()
        font.setPointSizeF(13)
        font.setBold(True)
        p.setFont(font)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawText(QRectF(3, 3, 18, 18), Qt.AlignmentFlag.AlignCenter, "?")
        return

    _rect(p, 5, 5, 14, 14, 3)
