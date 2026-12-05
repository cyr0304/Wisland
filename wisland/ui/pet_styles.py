"""Wisland 小形象的款式与原生 Qt 绘制。"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6 import QtCore, QtGui

from .anim import clamp, smooth
from .theme import theme

DEFAULT_PET_STYLE = "glow"
IDLE_PET_REFRESH_MS = 60_000
PET_NAMES = {
    DEFAULT_PET_STYLE: "微笑灯",
    "cat": "紫耳猫",
    "frog": "青蛙",
    "pixel": "像素机",
    "owl": "夜猫头鹰",
    "axolotl": "六角恐龙",
}


def choose_pet_style(previous: str | None = None) -> str:
    return random.choice(tuple(style for style in PET_NAMES if style != previous))


class IdlePetRotation(QtCore.QObject):
    """One randomly chosen mascot shared by both views."""

    style_changed = QtCore.Signal(str)

    def __init__(self, parent=None, *, interval_ms: int = IDLE_PET_REFRESH_MS):
        super().__init__(parent)
        self.style = choose_pet_style()
        self._timer = QtCore.QTimer(self, interval=interval_ms, timeout=self._advance)

    def _advance(self):
        self.style = choose_pet_style(self.style)
        self.style_changed.emit(self.style)

    def start(self):
        self._timer.start()

    def stop(self):
        self._timer.stop()


@dataclass
class Expression:
    phase: float
    near: float
    notice: float
    blink: float
    look: float


def accent(dark: str, light: str) -> QtGui.QColor:
    return QtGui.QColor(dark if theme.dark else light)


def fill(p, color):
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(color)


def pen(p, color, width):
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.setPen(QtGui.QPen(color, width, QtCore.Qt.PenStyle.SolidLine,
                        QtCore.Qt.PenCapStyle.RoundCap, QtCore.Qt.PenJoinStyle.RoundJoin))


def oval(p, x, y, rx, ry, color):
    fill(p, color)
    p.drawEllipse(QtCore.QPointF(x, y), rx, ry)


def block(p, x, y, w, h, color):
    fill(p, color)
    p.drawRect(QtCore.QRectF(x, y, w, h))


def polygon(p, points, color):
    fill(p, color)
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in points]))


def line(p, x1, y1, x2, y2, color, width=3):
    pen(p, color, width)
    p.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))


def arc(p, x, y, span, bend, color, width=3):
    pen(p, color, width)
    path = QtGui.QPainterPath(QtCore.QPointF(x - span, y))
    path.quadTo(x, y + bend * 2, x + span, y)
    p.drawPath(path)


class VariantFace:
    """五款新增形象共用视线、眨眼、靠近与提醒计时。"""

    def __init__(self, style: str):
        self.style = style
        self._draw = {
            "cat": self._cat,
            "frog": self._frog,
            "pixel": self._pixel,
            "owl": self._owl,
            "axolotl": self._axolotl,
        }[style]
        self.spread = 0.0
        self.tilt = 0.0
        self._scale, self._offset_y = {
            "cat": (0.53, 2.5),
            "frog": (0.57, 1.5),
            "owl": (0.64, 1.0),
        }.get(style, (0.70, 0.0))
        self._created = time.monotonic()
        self._near_at: float | None = None
        self._notice_at = -math.inf

    def react(self, kind: str = "surprise"):
        if kind == "surprise":
            self._notice_at = time.monotonic()

    def paint(self, p: QtGui.QPainter, cx: float, cy: float, s: float, a: float,
              look: QtCore.QPointF, near: bool):
        now = time.monotonic()
        elapsed = now - self._created
        if near:
            if self._near_at is None:
                self._near_at = now
            proximity = smooth(clamp((now - self._near_at) / 0.17, 0, 1))
        else:
            self._near_at = None
            proximity = 0.0

        notice_time = now - self._notice_at
        notice = smooth(clamp(notice_time / 0.18, 0, 1)) * smooth(clamp((1.45 - notice_time) / 0.67, 0, 1))
        cycle = elapsed % (2.8 if self.style == "pixel" else 3.8)
        blink = math.sin((cycle - 1.4) / 0.20 * math.pi) if 1.4 <= cycle < 1.60 else 0.0
        glance = clamp(look.x() / (55 * s), -1, 1) if near else math.sin(elapsed * 1.5) * 0.42
        phase = notice_time if notice else elapsed
        bob = math.sin(elapsed * 4.1) * (2.6 if self.style == "owl" else 1.35) - notice * 2.3
        scale = self._scale * s

        p.save()
        try:
            p.setOpacity(p.opacity() * clamp(a, 0, 1))
            p.translate(cx, cy + bob * scale + self._offset_y * s)
            p.scale(scale, scale)
            self._draw(p, Expression(phase, proximity, notice, blink * (1 - notice), glance))
        finally:
            p.restore()

    def _split(self, x, side):
        return (x + self.spread * 0.7) * side

    def _start_side(self, p, x, side):
        p.save()
        p.translate(x, 0)
        if self.tilt:
            p.rotate(side * self.tilt)

    def _cat(self, p, e):
        violet = accent("#c8acf8", "#7952ad")
        white = theme.text(0.96)
        pupil = accent("#182739", "#f4eefc")
        for side in (-1, 1):
            self._start_side(p, self._split(19, side), side)
            target = max(0.16, side * e.look) if e.look else 1
            wiggle = math.sin(e.phase * 20) * e.near * target
            ear = side * 4
            polygon(p, [(ear - 6, -15), (ear + side * 3, -24 - wiggle * 3 - e.notice * 1.6),
                        (ear + 6, -16 + wiggle * 2)], violet)
            if e.near + e.notice > 0.33:
                height = (4 + e.notice * 3) * (1 - e.blink * 0.75)
                oval(p, 0, -2, 9.4, height, white)
                oval(p, e.look * 4, -2, 1.5, height * 0.78, pupil)
            else:
                arc(p, 0, -2, 9, 3.6 - e.blink * 3, white, 3.4)
            p.restore()
        arc(p, -4, 9, 4, 3.3, violet, 2.7)
        arc(p, 4, 9, 4, 3.3, violet, 2.7)

    def _frog(self, p, e):
        jade = accent("#99eed1", "#18735e")
        pupil = accent("#19293a", "#e2fff6")
        lift = e.notice * (3.0 + math.sin(e.phase * 14) * 2.2)
        for side in (-1, 1):
            self._start_side(p, self._split(17.5, side), side)
            oval(p, 0, -7 - lift, 11.5, 11.5 - e.blink * 8, jade)
            if e.blink < 0.75:
                oval(p, e.look * 4, -7 - lift * 1.8, 3.6, 3.6, pupil)
            p.restore()
        arc(p, 0, 8, 12 + e.near * 3, 5 + e.near * 2.5, jade, 3.4)

    def _pixel(self, p, e):
        gold = accent("#ffd17a", "#926018")
        eye = 15 if e.notice > 0.35 else 13
        for side in (-1, 1):
            self._start_side(p, round(self._split(17, side)), side)
            h = 3 if e.blink > 0.35 else eye
            offset = -3 if side < 0 and e.near > 0.28 else 0
            block(p, round(-eye / 2), round(-6 - h / 2 + offset), eye, h, gold)
            p.restore()
        if e.notice > 0.38:
            polygon(p, [(0, 5), (5, 10), (0, 15), (-5, 10)], gold)
            return
        w = 7 if e.near > 0.37 else 5
        block(p, -5-w, 6, w, 4, gold)
        block(p, -5, 10, 10, 4, gold)
        block(p, 5, 6, w, 4, gold)

    def _owl(self, p, e):
        blue = accent("#add2ff", "#356292")
        brow = accent("#a2aef4", "#575da1")
        pupil = accent("#172434", "#e6f0fc")
        gold = accent("#ffd17a", "#92561f")
        for side in (-1, 1):
            self._start_side(p, self._split(17, side), side)
            opening = max(e.notice, e.near * (0.66 if side < 0 else 0.25))
            y = -14 - opening * 3
            line(p, -4, y + side * 1.3, 4, y - side * 1.3, brow, 2.7)
            if opening > 0.4:
                oval(p, 0, -2, 8.1, opening * 8, blue)
                oval(p, e.look * 2, -2, 3.4, 3.4 * opening, pupil)
            else:
                arc(p, 0, -2, 8.8, 4, blue, 3.3)
            p.restore()
        polygon(p, [(-5, 5), (5, 5), (0, 13)], gold)

    def _axolotl(self, p, e):
        pink = accent("#ed83b2", "#a74878")
        white = theme.text(0.96)
        for side in (-1, 1):
            self._start_side(p, self._split(13.5, side), side)
            for ray in (-1, 0, 1):
                wave = math.sin(e.phase * 21 + ray * 0.74 + side * 0.4) * (e.near * 3.5 + e.notice * 2.5)
                x, y = side * 11.5, ray * 5
                line(p, x, y, x + side * (7.5 + e.notice * 3), y + ray * 3.1 + wave, pink, 3.6)
            oval(p, e.look * 2, -4 - e.notice * 2, 5.2, 7.5 * (1 - e.blink * 0.8), white)
            p.restore()
        arc(p, 0, 8.5, 6.5 + e.near * 2, 4.2, white, 2.9)
