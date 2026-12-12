# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""设备图标：统一的 24×24 线性图标体系（1.7px 描边、圆角端点）

每个图标都在 24 网格里画，调用方只给目标矩形和外框颜色。
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

# 每个品类一个主色（低饱和、成体系），用于图标线和底板
COLORS = {
    "AC": "#4C8DFF",
    "LIGHT": "#E0A63C",
    "PLUG": "#2FB98A",
    "SWITCH": "#7C8CFF",
    "CURTAIN": "#A78BFA",
    "THERMO": "#2FB7C4",
    "SCALE": "#E88484",
    "WATER": "#4CA6FF",
    "CAMERA": "#5B8CFF",
    "FAN": "#48B7C9",
    "SENSOR": "#39B98F",
    "ROUTER": "#6E7BF2",
    "SPEAKER": "#8A94A6",
    "TV": "#8A94A6",
    "VACUUM": "#7C8CFF",
    "GENERIC": "#6B7280",
}


def icon_color(kind, dark=False):
    c = QColor(COLORS.get(str(kind).upper(), COLORS["GENERIC"]))
    if dark:
        c = c.lighter(118)
    return c


def tint_for(kind, dark=False):
    c = icon_color(kind, dark)
    c.setAlpha(40 if dark else 26)
    return c


def _pen(color, width=1.7):
    p = QPen(QColor(color), width)
    p.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return p


def paint(p: QPainter, kind, rect: QRectF, color=None):
    """在 rect 内绘制设备图标；kind 为 X:AC 里的 AC 这类名字"""
    kind = str(kind or "GENERIC").upper()
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(_pen(color or "#3F4A5A"))
    p.setBrush(Qt.BrushStyle.NoBrush)
    scale = min(rect.width(), rect.height()) / 24.0
    p.translate(rect.center())
    p.scale(scale, scale)
    p.translate(-12, -12)
    try:
        _draw(p, kind)
    finally:
        p.restore()


def _draw(p, kind):
    if kind == "AC":
        # 壁挂空调：实心机身 + 格栅 + 三道向下送风箭头
        body = QPainterPath()
        body.addRoundedRect(QRectF(2.8, 4.2, 18.4, 7.4), 2.4, 2.4)
        tint = QColor(p.pen().color())
        tint.setAlpha(42)
        p.fillPath(body, tint)
        p.drawPath(body)
        p.drawLine(QPointF(5.4, 8.8), QPointF(18.6, 8.8))
        p.setBrush(QColor(p.pen().color()))
        p.drawEllipse(QPointF(16.2, 6.5), 0.7, 0.7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x in (7.2, 12.0, 16.8):
            p.drawLine(QPointF(x, 14.5), QPointF(x, 17.7))
            p.drawLine(QPointF(x - 0.9, 16.8), QPointF(x, 18.2))
            p.drawLine(QPointF(x + 0.9, 16.8), QPointF(x, 18.2))
    elif kind == "LIGHT":
        # 台灯：灯罩 + 灯杆 + 底座
        p.drawLine(QPointF(12, 12.4), QPointF(12, 19.2))
        p.drawLine(QPointF(8.0, 21.2), QPointF(16.0, 21.2))
        p.drawLine(QPointF(12, 19.2), QPointF(12, 21.2))
        shade = QPainterPath()
        shade.moveTo(6.2, 11.6)
        shade.lineTo(17.8, 11.6)
        shade.lineTo(15.2, 4.6)
        shade.lineTo(8.8, 4.6)
        shade.closeSubpath()
        p.drawPath(shade)
    elif kind == "PLUG":
        # 插头：外壳 + 两个插脚 + 线
        p.drawRoundedRect(QRectF(5.5, 7.5, 13, 10.5), 3.2, 3.2)
        p.drawLine(QPointF(8.8, 3.6), QPointF(8.8, 7.5))
        p.drawLine(QPointF(15.2, 3.6), QPointF(15.2, 7.5))
        p.drawLine(QPointF(12, 18), QPointF(12, 21.2))
    elif kind == "SWITCH":
        # 双联面板：一块面板 + 两个跷板
        p.drawRoundedRect(QRectF(4.5, 3.6, 15, 16.8), 3.0, 3.0)
        p.drawRoundedRect(QRectF(7.2, 6.0, 4.0, 7.4), 1.4, 1.4)
        p.drawRoundedRect(QRectF(12.8, 10.2, 4.0, 7.4), 1.4, 1.4)
    elif kind == "CURTAIN":
        p.drawLine(QPointF(3.2, 4.4), QPointF(20.8, 4.4))
        left = QPainterPath()
        left.moveTo(5.6, 6.4)
        left.cubicTo(4.0, 11.0, 6.6, 16.4, 5.4, 21.0)
        p.drawPath(left)
        right = QPainterPath()
        right.moveTo(18.4, 6.4)
        right.cubicTo(20.0, 11.0, 17.4, 16.4, 18.6, 21.0)
        p.drawPath(right)
        p.drawLine(QPointF(9.4, 6.9), QPointF(9.0, 20.6))
        p.drawLine(QPointF(14.6, 6.9), QPointF(15.0, 20.6))
    elif kind == "THERMO":
        p.drawRoundedRect(QRectF(9.4, 2.8, 5.2, 13.0), 2.6, 2.6)
        p.setBrush(QColor(p.pen().color()))
        p.drawEllipse(QPointF(12, 18.2), 4.3, 4.3)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(12, 7.2), QPointF(12, 16.4))
        for y in (7.4, 10.2, 13.0):
            p.drawLine(QPointF(16.4, y), QPointF(18.4, y))
    elif kind == "SCALE":
        p.drawRoundedRect(QRectF(3.6, 4.2, 16.8, 15.6), 3.4, 3.4)
        p.drawRoundedRect(QRectF(8.4, 6.8, 7.2, 3.4), 1.4, 1.4)
        p.drawArc(QRectF(5.6, 12.6, 5.4, 5.4), 20 * 16, 180 * 16)
        p.drawArc(QRectF(13.0, 12.6, 5.4, 5.4), 20 * 16, 180 * 16)
    elif kind in ("WATER", "HUMID"):
        path = QPainterPath()
        path.moveTo(12, 2.6)
        path.cubicTo(17.6, 9.0, 19.0, 12.4, 19.0, 15.2)
        path.cubicTo(19.0, 19.4, 15.9, 21.6, 12, 21.6)
        path.cubicTo(8.1, 21.6, 5.0, 19.4, 5.0, 15.2)
        path.cubicTo(5.0, 12.4, 6.4, 9.0, 12, 2.6)
        p.drawPath(path)
    elif kind == "CAMERA":
        p.drawRoundedRect(QRectF(3.2, 6.2, 17.6, 9.6), 3.0, 3.0)
        p.drawEllipse(QPointF(15.4, 11.0), 2.2, 2.2)
        p.drawLine(QPointF(8.0, 15.8), QPointF(8.0, 19.4))
        p.drawLine(QPointF(5.8, 20.8), QPointF(10.2, 20.8))
    elif kind == "FAN":
        p.drawEllipse(QPointF(12, 12), 8.6, 8.6)
        for ang in (0, 120, 240):
            a = math.radians(ang)
            path = QPainterPath()
            path.moveTo(12 + 1.2 * math.cos(a), 12 + 1.2 * math.sin(a))
            path.cubicTo(12 + 8.0 * math.cos(a - 0.55),
                         12 + 8.0 * math.sin(a - 0.55),
                         12 + 7.6 * math.cos(a + 0.55),
                         12 + 7.6 * math.sin(a + 0.55),
                         12 + 1.6 * math.cos(a), 12 + 1.6 * math.sin(a))
            p.drawPath(path)
    elif kind == "SENSOR":
        p.drawRoundedRect(QRectF(3.0, 7.8, 7.2, 9.6), 2.0, 2.0)
        for i, rr in enumerate((3.4, 5.6, 7.6)):
            p.drawArc(QRectF(11.6, 12 - rr, rr * 2, rr * 2), -45 * 16, 90 * 16)
    elif kind == "ROUTER":
        p.drawRoundedRect(QRectF(3.2, 12.4, 17.6, 7.2), 2.4, 2.4)
        p.drawLine(QPointF(7.0, 12.2), QPointF(5.6, 4.4))
        p.drawLine(QPointF(17.0, 12.2), QPointF(18.4, 4.4))
        p.drawEllipse(QPointF(7.6, 15.4), 0.9, 0.9)
    elif kind == "SPEAKER":
        p.drawRoundedRect(QRectF(6.0, 2.8, 12, 18.4), 4.2, 4.2)
        p.drawEllipse(QPointF(12, 16.4), 2.0, 2.0)
        for x in (9.4, 12.0, 14.6):
            p.drawPoint(QPointF(x, 7.2))
    elif kind == "TV":
        p.drawRoundedRect(QRectF(3.2, 4.6, 17.6, 11.4), 2.6, 2.6)
        p.drawLine(QPointF(12, 16.2), QPointF(12, 19.0))
        p.drawLine(QPointF(7.0, 21.0), QPointF(17.0, 21.0))
    elif kind == "VACUUM":
        p.drawEllipse(QPointF(12, 12), 8.8, 8.8)
        p.drawArc(QRectF(4.2, 4.2, 15.6, 15.6), 40 * 16, 100 * 16)
        p.drawEllipse(QPointF(12, 12), 2.2, 2.2)
    else:
        p.drawRoundedRect(QRectF(3.6, 3.6, 16.8, 16.8), 4.2, 4.2)
        p.drawEllipse(QPointF(12, 12), 2.4, 2.4)


ICON_KINDS = tuple(k for k in COLORS if k != "GENERIC")
