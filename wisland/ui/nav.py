# -*- coding: utf-8 -*-
"""原生玻璃导航，选中项展开显示文字，空白处可以拖动灵动岛。"""
from __future__ import annotations

import ctypes
import sys
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .anim import Spring, clamp
from .theme import W, icon_font, theme, ui_font
from .widgets import IconButton, painter

Qt = QtCore.Qt

ICON_W = 34.0
ICON_SIZE = 15
LABEL_INSET = 4
PILL_PADDING = 46
GAP = 16.0
LONG_PRESS_MS = 380
SPI_GETCLIENTAREAANIMATION = 0x1042


def _motion_enabled() -> bool:
    if sys.platform != "win32":
        return True
    enabled = ctypes.c_int(1)
    ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0)
    return not ok or bool(enabled.value)


def _draw_nav_icon(p: QtGui.QPainter, key: str, glyph: str, rect: QtCore.QRectF) -> None:
    if key not in ("weather", "usage"):
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)
        return

    p.save()
    p.translate(rect.center())
    p.setPen(QtGui.QPen(p.pen().color(), 1.3, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    path = QtGui.QPainterPath()
    if key == "weather":
        path.moveTo(-4.6, 4.7)
        path.cubicTo(-6.2, 4.7, -7.3, 3.5, -7.3, 1.9)
        path.cubicTo(-7.3, 0.3, -6.2, -1.0, -4.6, -1.3)
        path.cubicTo(-4.0, -3.5, -2.2, -5.0, 0.1, -5.0)
        path.cubicTo(2.6, -5.0, 4.5, -3.1, 4.6, -0.6)
        path.cubicTo(6.1, -0.5, 7.3, 0.7, 7.3, 2.1)
        path.cubicTo(7.3, 3.5, 6.2, 4.7, 4.7, 4.7)
        path.closeSubpath()
    else:
        path.arcMoveTo(-6.8, -5.6, 13.6, 13.6, 224)
        path.arcTo(-6.8, -5.6, 13.6, 13.6, 224, -268)
        path.moveTo(-4.0, 0.9)
        path.lineTo(-2.9, 1.2)
        path.moveTo(0, -3.6)
        path.lineTo(0, -2.4)
        path.moveTo(4.0, 0.9)
        path.lineTo(2.9, 1.2)
        path.moveTo(0, 3.7)
        path.lineTo(2.8, -0.9)
        path.addEllipse(QtCore.QPointF(0, 3.7), 0.8, 0.8)
    p.strokePath(path, p.pen())
    p.restore()


class NavBar(QtWidgets.QWidget):
    changed = QtCore.Signal(str)
    drag_requested = QtCore.Signal(QtCore.QPoint)

    def __init__(self, items: list[tuple[str, str, str]], parent=None, height: int = 36):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.font_ = ui_font(12.5, W.DemiBold)
        self.anchor_fn = None          # 返回第一个标签（主页）中心应对齐的 x（导航栏坐标），None = 整组居中
        self.badges: dict[str, int] = {}
        self._lens_offset = Spring(0, 850, 1.0, 0.04)
        self.set_items(items, items[0][0])
        self._press_pos: QtCore.QPoint | None = None
        self._lp = QtCore.QTimer(self, singleShot=True, interval=LONG_PRESS_MS, timeout=self._long_press)
        self._t = QtCore.QTimer(self, interval=16, timeout=self._tick)
        self._last = time.perf_counter()
        theme.changed.connect(self.update)

        # 右侧按钮（不属于图标组）
        self.extra = QtWidgets.QHBoxLayout()
        self.right_buttons: list[IconButton] = []

    def add_right_button(self, glyph: str, tip: str, cb) -> IconButton:
        b = IconButton(glyph, 30, 13, tip, self)
        b.clicked.connect(cb)
        self.right_buttons.append(b)
        self._place_right()
        return b

    def resizeEvent(self, e):
        self._place_right()

    def _place_right(self):
        x = self.width()
        for b in reversed(self.right_buttons):
            x -= b.width()
            b.move(x, (self.height() - b.height()) // 2)
            x -= 2

    # --- 状态 ---
    def keys(self) -> list[str]:
        return [k for k, _, _ in self.items]

    def set_items(self, items, current):
        self.items = items
        self.index = self.keys().index(current)
        fm = QtGui.QFontMetrics(self.font_)
        self.full_w = [ICON_W + fm.horizontalAdvance(label) + PILL_PADDING for _, _, label in items]
        self.w = [Spring(ICON_W, 750, 1.0, 0.05) for _ in items]
        self.hover = [Spring(0, 400, 1.0, 0.01) for _ in items]
        self.w[self.index].snap(self.full_w[self.index])
        self._lens_offset.snap(0)
        self._hover_i = -1
        self.update()

    def set_current(self, key: str, emit: bool = False):
        keys = self.keys()
        if key not in keys:
            return
        i = keys.index(key)
        if i == self.index:
            return
        self._lens_offset.snap(-6 if i > self.index else 6)
        self._lens_offset.to(0)
        self.index = i
        for j, s in enumerate(self.w):
            s.to(self.full_w[j] if j == i else ICON_W)
        self._kick()
        if emit:
            self.changed.emit(key)

    def current(self) -> str:
        return self.items[self.index][0]

    def set_badge(self, key: str, n: int):
        if self.badges.get(key, 0) != n:
            self.badges[key] = n
            self.update()

    def _kick(self):
        if not _motion_enabled():
            for spring in (*self.w, *self.hover, self._lens_offset):
                spring.snap(spring.target)
            self._t.stop()
            self.update()
            return
        if not self._t.isActive():
            self._last = time.perf_counter()
            self._t.start()

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)
        self._last = now
        rest = True
        for s in (*self.w, *self.hover, self._lens_offset):
            s.step(dt)
            rest = rest and s.rest
        self.update()
        if rest:
            self._t.stop()

    def _rects(self) -> list[QtCore.QRectF]:
        """「主页」标签固定在播放器封面正上方；最后一个标签放在与之对称的位置，
        中间的标签按比例均分间距，整排左右居中。没有锚点时整组居中。"""
        widths = [max(ICON_W * 0.7, s.x) for s in self.w]
        n = len(widths)
        right = sum(b.width() + 2 for b in self.right_buttons)
        h = self.height()
        ax = None
        if self.anchor_fn is not None:
            try:
                ax = self.anchor_fn()
            except Exception:  # noqa: BLE001
                ax = None
        if ax is not None and n > 1:
            left = ax - widths[0] / 2
            end = self.width() - ax + widths[-1] / 2          # 与主页标签对称
            end = min(end, self.width() - right - 6)
            gap = (end - left - sum(widths)) / (n - 1)
            gap = max(GAP * 0.5, gap)
        else:
            gap = GAP
            left = (self.width() - (sum(widths) + gap * (n - 1))) / 2
        x = max(2.0, left)
        out = []
        for w in widths:
            out.append(QtCore.QRectF(x, 2, w, h - 4))
            x += w + gap
        return out

    def _hit(self, pos: QtCore.QPointF) -> int:
        for i, r in enumerate(self._rects()):
            if r.contains(pos):
                return i
        return -1

    def item_global_rect(self, key: str) -> QtCore.QRect | None:
        keys = self.keys()
        if self.isVisible() and key in keys:
            rect = self._rects()[keys.index(key)].toAlignedRect()
            return rect.translated(self.mapToGlobal(QtCore.QPoint()))
        return None

    # --- 交互 ---
    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        if i != self._hover_i:
            if self._hover_i >= 0:
                self.hover[self._hover_i].to(0)
            if i >= 0:
                self.hover[i].to(1)
            self._hover_i = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self._kick()
        if self._press_pos is not None and (e.position().toPoint() - self._press_pos).manhattanLength() > 4:
            # 在空白处按住并移动 -> 立即拖动灵动岛
            self._press_pos = None
            self.drag_requested.emit(QtGui.QCursor.pos())

    def leaveEvent(self, e):
        if self._hover_i >= 0:
            self.hover[self._hover_i].to(0)
            self._hover_i = -1
            self._kick()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        if i >= 0:
            self.set_current(self.items[i][0], emit=True)
            self._press_pos = None
        else:
            self._press_pos = e.position().toPoint()

    def mouseReleaseEvent(self, e):
        self._lp.stop()
        self._press_pos = None

    def _long_press(self):
        if self._press_pos is not None:
            self._press_pos = None
            self.drag_requested.emit(QtGui.QCursor.pos())

    def wheelEvent(self, e):
        d = -1 if e.angleDelta().y() > 0 else 1
        self.set_current(self.items[int(clamp(self.index + d, 0, len(self.items) - 1))][0], emit=True)

    # --- 绘制 ---
    def paintEvent(self, e):
        p = painter(self)
        rects = self._rects()
        base = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#16161c28" if theme.dark else "#26ffffff"))
        p.drawRoundedRect(base, base.height() / 2, base.height() / 2)

        ar = rects[self.index].adjusted(0.5, 0.5, -0.5, -0.5).translated(self._lens_offset.x, 0)
        fill = QtGui.QLinearGradient(ar.topLeft(), ar.bottomLeft())
        tint = theme.active_pill()
        top, bottom = QtGui.QColor(tint), QtGui.QColor(tint)
        top.setAlpha(min(255, tint.alpha() + 40))
        bottom.setAlpha(max(0, tint.alpha() - 12))
        fill.setColorAt(0, top)
        fill.setColorAt(1, bottom)
        rim = QtGui.QLinearGradient(ar.topLeft(), ar.bottomLeft())
        rim.setColorAt(0, QtGui.QColor("#aeeaf4ff" if theme.dark else "#ffffff"))
        rim.setColorAt(1, QtGui.QColor("#38b2c6df" if theme.dark else "#43879db5"))
        p.setBrush(fill)
        p.setPen(QtGui.QPen(QtGui.QBrush(rim), 1))
        p.drawRoundedRect(ar, ar.height() / 2, ar.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        for i, (key, glyph, label) in enumerate(self.items):
            r = rects[i]
            active = i == self.index
            # 悬停：极淡的圆
            if not active and self.hover[i].x > 0.01:
                c = theme.hover()
                c.setAlphaF(c.alphaF() * self.hover[i].x * 0.8)
                p.setBrush(c)
                p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            a = 1.0 if active else 0.55 + 0.4 * self.hover[i].x
            extra = self.full_w[i] - ICON_W
            label_width = extra - PILL_PADDING
            # 展开后把图标和文字作为一组居中，宽度不足时沿用折叠位置。
            icon_margin = (ICON_W - ICON_SIZE) / 2
            content_right = ICON_W - LABEL_INSET + label_width
            content_x = r.x() + max(0.0, (r.width() - icon_margin - content_right) / 2)
            p.setFont(icon_font(ICON_SIZE))
            p.setPen(theme.pill_text() if active else theme.text(a))
            _draw_nav_icon(p, key, glyph, QtCore.QRectF(content_x, r.y(), ICON_W, r.height()))
            # 文字：随宽度展开渐显，裁剪在本项矩形内
            prog = clamp((r.width() - ICON_W) / extra, 0, 1) if extra > 0 else 0
            if prog > 0.02:
                p.save()
                p.setClipRect(r.adjusted(0, 0, -4, 0))
                p.setFont(self.font_)
                p.setPen(theme.pill_text(prog))
                p.drawText(QtCore.QRectF(content_x + ICON_W - LABEL_INSET, r.y(), extra + 8, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
                p.restore()
            n = self.badges.get(key, 0)
            if n:
                p.setBrush(QtGui.QColor("#ff453a"))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QtCore.QPointF(content_x + ICON_W / 2 + 7, r.y() + 8), 3.2, 3.2)
