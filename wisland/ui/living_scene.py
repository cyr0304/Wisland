"""Native Qt host for the four interactive homepage scenes."""

from __future__ import annotations

import ctypes
import logging
import math
import random
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtQml, QtWidgets

from .theme import theme

LOG = logging.getLogger(__name__)
SCENE_NAMES = {"planet": "口袋太阳系", "jelly": "玻璃水母", "fish": "折纸飞鱼", "fireflies": "萤火星图"}
IDLE_SCENE_NAME = "随机小形象"
SCENE_ASPECT = QtCore.QSizeF(390, 178)
PALETTES = {
    True: {"ink": "#f3f6fc", "subtle": "#c0ccde", "light": "#eaf3fd", "edge": "#a8c1e4",
           "cyan": "#9ec9dd", "blue": "#88a4d2", "violet": "#bfb0d9", "peach": "#f2b4a1",
           "green": "#9cddc3", "yellow": "#ebd0a2", "shadow": "#0b1320"},
    False: {"ink": "#1d2836", "subtle": "#404e62", "light": "#f8fcff", "edge": "#415d85",
            "cyan": "#39687f", "blue": "#4f6b99", "violet": "#705b91", "peach": "#a25d4a",
            "green": "#2c6f60", "yellow": "#86602f", "shadow": "#34475f"},
}


def windows_reduces_motion() -> bool:
    if sys.platform != "win32":
        return False
    enabled = ctypes.c_int()
    return bool(ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
                and not enabled.value)


def _brush(value) -> QtGui.QBrush:
    if isinstance(value, str):
        return QtGui.QBrush(QtGui.QColor(value))
    args = value["args"]
    if value["kind"] == "linear":
        gradient = QtGui.QLinearGradient(*args)
    else:
        fx, fy, focal_radius, x, y, radius = args
        gradient = QtGui.QRadialGradient(x, y, radius, fx, fy, focal_radius)
    for position, color in value["stops"]:
        gradient.setColorAt(position, QtGui.QColor(color))
    return QtGui.QBrush(gradient)


def _path(commands) -> QtGui.QPainterPath:
    path = QtGui.QPainterPath()
    for operation, *args in commands:
        if operation == "ellipse":
            x, y, rx, ry, rotation, start, end = args
            bounds = QtCore.QRectF(-rx, -ry, rx * 2, ry * 2)
            arc = QtGui.QPainterPath()
            arc.arcMoveTo(bounds, -math.degrees(start))
            arc.arcTo(bounds, -math.degrees(start), -math.degrees(end - start))
            transform = QtGui.QTransform().translate(x, y).rotateRadians(rotation)
            path.addPath(transform.map(arc))
        elif operation == "move":
            path.moveTo(*args)
        elif operation == "line":
            path.lineTo(*args)
        elif operation == "quad":
            path.quadTo(*args)
        elif operation == "cubic":
            path.cubicTo(*args)
        elif operation == "rect":
            path.addRect(QtCore.QRectF(*args))
        elif operation == "round":
            x, y, width, height, radius = args
            path.addRoundedRect(QtCore.QRectF(x, y, width, height), radius, radius)
        elif operation == "close":
            path.closeSubpath()
    return path


def paint_scene(painter: QtGui.QPainter, commands) -> None:
    for operation, *args in commands:
        if operation == "save":
            painter.save()
        elif operation == "restore":
            painter.restore()
        elif operation == "translate":
            painter.translate(*args)
        elif operation == "scale":
            painter.scale(*args)
        elif operation == "rotate":
            painter.rotate(math.degrees(args[0]))
        elif operation == "clip":
            painter.setClipPath(_path(args[0]), QtCore.Qt.ClipOperation.IntersectClip)
        elif operation == "fill":
            path, style, opacity = args
            painter.setOpacity(opacity)
            painter.fillPath(_path(path), _brush(style))
        elif operation == "stroke":
            path, style, opacity, width, cap, join = args
            pen = QtGui.QPen(_brush(style), width)
            if cap == "round":
                pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
            else:
                pen.setCapStyle(QtCore.Qt.PenCapStyle.FlatCap)
            if join == "round":
                pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.setOpacity(opacity)
            painter.strokePath(_path(path), pen)


class SceneRuntime(QtCore.QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = QtQml.QJSEngine(self)
        source = Path(__file__).with_name("living_scenes.js")
        self._check(self.engine.evaluate(source.read_text(encoding="utf-8"), source.name))
        self.functions = {name: self.engine.globalObject().property(name)
                          for name in ("makeScene", "sceneFrame", "sceneKey", "scenePointer", "scenePulse")}
        self.palettes = {dark: self.engine.toScriptValue(palette) for dark, palette in PALETTES.items()}
        self.scenes = {}

    @staticmethod
    def _check(result):
        if result.isError():
            raise RuntimeError(f"{result.toString()} {result.property('stack').toString()}")
        return result

    def _call(self, name, *args):
        values = [arg if isinstance(arg, QtQml.QJSValue) else self.engine.toScriptValue(arg) for arg in args]
        return self._check(self.functions[name].call(values))

    def scene(self, key):
        if key not in self.scenes:
            self.scenes[key] = self._call("makeScene", key)
        return self.scenes[key]

    def pointer(self, key, event, x, y):
        self._call("scenePointer", self.scene(key), event, x, y)

    def key(self, key, name, pressed):
        self._call("sceneKey", self.scene(key), name, pressed)

    def pulse(self, key):
        self._call("scenePulse", self.scene(key), 300, 51)

    def frame(self, key, dt, dark, reduced):
        return self._call("sceneFrame", self.scene(key), dt, self.palettes[dark], reduced).toVariant()


_KEY_NAMES = {
    QtCore.Qt.Key.Key_Left: "arrowleft", QtCore.Qt.Key.Key_Right: "arrowright",
    QtCore.Qt.Key.Key_Up: "arrowup", QtCore.Qt.Key.Key_Down: "arrowdown",
    QtCore.Qt.Key.Key_W: "w", QtCore.Qt.Key.Key_A: "a", QtCore.Qt.Key.Key_S: "s", QtCore.Qt.Key.Key_D: "d",
    QtCore.Qt.Key.Key_Escape: "escape", QtCore.Qt.Key.Key_Space: "activate",
    QtCore.Qt.Key.Key_Return: "activate", QtCore.Qt.Key.Key_Enter: "activate",
}


class SceneCanvas(QtWidgets.QWidget):
    caption_changed = QtCore.Signal(str)
    failed = QtCore.Signal()

    def __init__(self, runtime: SceneRuntime, scene: str, parent=None):
        super().__init__(parent)
        self.runtime = runtime
        self.scene = scene
        self._frame = None
        self._caption = ""
        self._last_frame = time.perf_counter()
        self._reduced = windows_reduces_motion()
        self._holding = False
        self._owns_window_focus = False
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self._timer = QtCore.QTimer(self, interval=33, timeout=self._tick)
        theme.changed.connect(self._tick)
        self.set_scene(scene)

    def set_scene(self, scene):
        self._release_window_focus()
        self.runtime.key(self.scene, "cancel", True)
        self.scene = scene
        self._holding = False
        self._set_scene_cursor()
        self.setAccessibleName(SCENE_NAMES[scene] + "互动区")
        self._tick()

    def _set_scene_cursor(self):
        cursors = QtCore.Qt.CursorShape
        if self.scene == "planet":
            self.setCursor(cursors.PointingHandCursor)
        else:
            self.setCursor(cursors.ClosedHandCursor if self._holding else cursors.OpenHandCursor)

    def _tick(self):
        now = time.perf_counter()
        dt = min(.05, max(0., now - self._last_frame)) if self.isVisible() else 0.
        self._last_frame = now
        try:
            self._frame = self.runtime.frame(self.scene, dt, theme.dark, self._reduced)
        except RuntimeError:
            LOG.exception("Wisland 主页场景绘制失败")
            self._timer.stop()
            self.failed.emit()
            return
        caption = self._frame["title"]
        if caption != self._caption:
            self._caption = caption
            self.caption_changed.emit(caption)
        self.update()

    def showEvent(self, event):
        self._last_frame = time.perf_counter()
        self._reduced = windows_reduces_motion()
        self._tick()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        self._holding = False
        self._set_scene_cursor()
        self.runtime.key(self.scene, "cancel", True)
        self._release_window_focus()
        super().hideEvent(event)

    def _geometry(self):
        scale = max(.01, min(self.width() / SCENE_ASPECT.width(), self.height() / SCENE_ASPECT.height()))
        return ((self.width() - SCENE_ASPECT.width() * scale) / 2,
                (self.height() - SCENE_ASPECT.height() * scale) / 2, scale)

    def paintEvent(self, event):
        if not self._frame:
            return
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        left, top, scale = self._geometry()
        p.save()
        p.translate(left, top)
        p.scale(scale, scale)
        paint_scene(p, self._frame["commands"])
        p.restore()
        if self.hasFocus():
            pen = QtGui.QPen(QtGui.QColor(PALETTES[theme.dark]["edge"]), 1.2)
            p.setOpacity(.58)
            p.setPen(pen)
            p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        p.end()

    def _pointer(self, event, name):
        if event is None:
            self.runtime.pointer(self.scene, "leave", 0, 0)
            return
        left, top, scale = self._geometry()
        point = event.position()
        x = max(0., min(SCENE_ASPECT.width(), (point.x() - left) / scale))
        y = max(0., min(SCENE_ASPECT.height(), (point.y() - top) / scale))
        self.runtime.pointer(self.scene, name, x, y)
        event.accept()

    def mouseMoveEvent(self, event):
        self._pointer(event, "move")

    def _take_window_focus(self):
        window = self.window()
        activate = getattr(window, "request_focus", None)
        if activate is not None and not window.isActiveWindow():
            activate()
            self._owns_window_focus = True

    def _release_window_focus(self):
        if not self._owns_window_focus:
            return
        self._owns_window_focus = False
        window = self.window()
        release = getattr(window, "release_focus", None)
        if release is not None and window.isActiveWindow():
            release()

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._take_window_focus()
        self.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)
        self._holding = True
        self._set_scene_cursor()
        self._pointer(event, "down")

    def mouseReleaseEvent(self, event):
        if self._holding and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._holding = False
            self._set_scene_cursor()
            self._pointer(event, "up")
            if not self.rect().contains(event.position().toPoint()):
                self._release_window_focus()
        else:
            super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        self._pointer(None, "leave")
        if not self._holding:
            self._release_window_focus()
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self._holding = False
        self._set_scene_cursor()
        self.runtime.key(self.scene, "cancel", True)
        self._release_window_focus()
        self.update()
        super().focusOutEvent(event)

    def focusInEvent(self, event):
        self.update()
        super().focusInEvent(event)

    def _key(self, event, pressed):
        name = _KEY_NAMES.get(event.key())
        if not name:
            return False
        if not event.isAutoRepeat() or (pressed and name.startswith("arrow") and self.scene == "planet"):
            self.runtime.key(self.scene, name, pressed)
        event.accept()
        return True

    def keyPressEvent(self, event):
        if not self._key(event, True):
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if not self._key(event, False):
            super().keyReleaseEvent(event)


class LivingScenes(QtWidgets.QWidget):
    """Switch between theatre scenes without moving other homepage controls."""

    def __init__(self, classic: QtWidgets.QWidget, parent=None):
        super().__init__(parent)
        self._scene = None
        self._classic = classic
        self.current_name = IDLE_SCENE_NAME
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._stage = QtWidgets.QStackedWidget()
        self._stage.addWidget(classic)
        layout.addWidget(self._stage, 1)

        footer = QtWidgets.QHBoxLayout()
        footer.setContentsMargins(0, 0, 3, 1)
        footer.setSpacing(8)
        self._caption = QtWidgets.QLabel()
        self._caption.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._caption.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self._caption.setWordWrap(True)
        self._caption.setMinimumHeight(26)
        footer.addWidget(self._caption, 1)
        self.selector = QtWidgets.QToolButton()
        self.selector.setToolTip("切换主页互动场景")
        self.selector.setAccessibleName("切换主页互动场景")
        self.selector.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.selector.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.selector.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.selector.setMinimumHeight(26)
        self._menu = QtWidgets.QMenu(self.selector)
        self._menu.aboutToShow.connect(lambda: self._lock_menu(True))
        self._menu.aboutToHide.connect(lambda: self._lock_menu(False))
        self.selector.setMenu(self._menu)
        footer.addWidget(self.selector)
        layout.addLayout(footer)

        try:
            runtime = SceneRuntime(self)
            self._scene = SceneCanvas(runtime, random.choice(tuple(SCENE_NAMES)), self)
        except (OSError, RuntimeError):
            LOG.exception("Wisland 主页场景加载失败，使用随机小形象")
            self.selector.hide()
            return
        self._scene.caption_changed.connect(self._caption.setText)
        self._scene.failed.connect(self._fall_back)
        self._stage.addWidget(self._scene)
        for key, name in (("classic", IDLE_SCENE_NAME), *SCENE_NAMES.items()):
            action = self._menu.addAction(name)
            action.triggered.connect(lambda checked, selected=key: self.select(selected))
        theme.changed.connect(self._style)
        self._style()
        self.select(self._scene.scene)

    def _style(self):
        secondary = theme.text2().name()
        color = theme.text().name()
        hover = theme.qss_color(QtGui.QColor(255, 255, 255, 34) if theme.dark
                                else QtGui.QColor(39, 58, 79, 32))
        self._caption.setStyleSheet(f"color:{secondary};font-size:11px;")
        self.selector.setStyleSheet(f"""
            QToolButton {{color:{color};background:transparent;border:1px solid transparent;
                         border-radius:12px;padding:2px 9px;font-size:11px;}}
            QToolButton:hover,QToolButton:focus {{background:{hover};}}
            QToolButton::menu-indicator {{image:none;}}
        """)
        background = "#252e3e" if theme.dark else "#f3f6fb"
        outline = "#59687e" if theme.dark else "#a7b6c9"
        self._menu.setStyleSheet(f"""
            QMenu {{color:{color};background:{background};border:1px solid {outline};padding:4px;}}
            QMenu::item {{padding:6px 14px;}}
            QMenu::item:selected {{background:{hover};}}
        """)

    def _lock_menu(self, opened):
        locks = getattr(self.window(), "locks", None)
        if locks is not None:
            if opened:
                locks.add("living-scene-menu")
            else:
                locks.discard("living-scene-menu")

    def _fall_back(self):
        self.select("classic")

    def select(self, key):
        if key == "classic" or self._scene is None:
            self._stage.setCurrentWidget(self._classic)
            self._caption.clear()
            self.current_name = IDLE_SCENE_NAME
        else:
            self._scene.set_scene(key)
            self._stage.setCurrentWidget(self._scene)
            self._caption.setText(self._scene._caption)
            self.current_name = SCENE_NAMES[key]
        self.selector.setText(self.current_name + "  ▾")

    def react(self):
        self._classic.face.react("surprise")
        if self._scene is not None and self._stage.currentWidget() is self._scene and self._scene.scene != "fireflies":
            self._scene.runtime.pulse(self._scene.scene)
