"""Exercise the actual JavaScript scene and Qt rendering used by the homepage."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets

from wisland.ui.living_scene import SCENE_NAMES, SceneCanvas, SceneRuntime, paint_scene
from wisland.ui.pages.home import HomePage


def image_for(frame):
    image = QtGui.QImage(390, 178, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    try:
        paint_scene(painter, frame["commands"])
    finally:
        painter.end()
    return bytes(image.constBits())


class LivingSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.runtime = SceneRuntime()

    def test_home_switches_an_actual_qwidget_between_all_four_scenes(self):
        page = HomePage(SimpleNamespace())
        page.resize(620, 300)
        page.show()
        try:
            self.app.processEvents()
            for key, name in SCENE_NAMES.items():
                with self.subTest(key=key):
                    page.living.select(key)
                    self.app.processEvents()
                    canvas = page.living._stage.currentWidget()
                    self.assertEqual(canvas.accessibleName(), f"{name}互动区")
                    self.assertTrue(canvas.isVisible())
                    self.assertGreater(canvas.width(), 240)
        finally:
            page.close()
            self.app.processEvents()

    def test_home_initially_displays_the_randomly_selected_interactive_scene(self):
        for key, name in SCENE_NAMES.items():
            with self.subTest(key=key), patch("random.choice", return_value=key) as choose:
                page = HomePage(SimpleNamespace())
                page.resize(620, 300)
                page.show()
                try:
                    self.app.processEvents()
                    self.assertEqual(page.living.current_name, name)
                    self.assertIs(page.living._stage.currentWidget(), page.living._scene)
                    self.assertTrue(page.living._scene.isVisible())
                    choose.assert_called_once_with(tuple(SCENE_NAMES))
                finally:
                    page.close()
                    self.app.processEvents()

    def test_every_scene_paints_in_dark_and_light(self):
        for dark in (True, False):
            pixels = set()
            for key in SCENE_NAMES:
                frame = self.runtime.frame(key, .04, dark, False)
                image = image_for(frame)
                self.assertGreater(sum(a > 0 for a in image[3::4]), 380)
                pixels.add(image)
            self.assertEqual(len(pixels), 4)

    def test_solar_wheel_hover_and_keyboard_select_named_bodies(self):
        self.runtime.frame("planet", 0, True, True)
        self.runtime.pointer("planet", "move", 162, 82)
        self.assertEqual(self.runtime.frame("planet", 0, True, True)["title"], "水星")
        for name in ("水星", "金星", "地球", "火星", "木星", "土星", "天王星", "海王星"):
            self.runtime.key("planet", "arrowright", True)
            self.assertEqual(self.runtime.frame("planet", 0, True, True)["title"], name)
        self.runtime.key("planet", "escape", True)
        stationary = self.runtime.frame("planet", .04, True, True)
        self.assertEqual(self.runtime.frame("planet", .04, True, True), stationary)
        self.assertNotEqual(self.runtime.frame("planet", .04, True, False), stationary)

    def test_exploration_keeps_position_and_camera_in_each_world(self):
        for key, location in (("jelly", "沉船遗迹"), ("fish", "风车岛")):
            with self.subTest(key=key):
                start = self.runtime.frame(key, 0, True, True)
                self.runtime.key(key, "arrowright", True)
                for _ in range(65):
                    found = self.runtime.frame(key, .035, True, True)
                    if found["title"] == location:
                        break
                self.runtime.key(key, "arrowright", False)
                self.assertEqual(found["title"], location)
                self.assertNotEqual(image_for(start), image_for(found))
                settled = self.runtime.frame(key, .035, True, True)
                self.runtime.frame("planet", .035, True, True)
                self.assertEqual(self.runtime.frame(key, .035, True, True), settled)

    def test_constellations_do_not_repeat_over_two_shuffled_rounds(self):
        draws = []
        for _ in range(10):
            self.runtime.key("fireflies", "activate", True)
            draws.append(self.runtime.frame("fireflies", .04, True, True)["title"])
        self.assertEqual(set(draws[:5]), {"仙后座", "猎户座", "天鹅座", "天琴座", "天蝎座"})
        self.assertEqual(set(draws[5:]), set(draws[:5]))
        self.assertTrue(all(a != b for a, b in zip(draws, draws[1:])))

    def test_leaving_scene_releases_only_focus_borrowed_from_window(self):
        class Window(QtWidgets.QWidget):
            active = False
            releases = 0

            def isActiveWindow(self):
                return self.active

            def request_focus(self):
                self.active = True

            def release_focus(self):
                self.active = False
                self.releases += 1

        window = Window()
        scene = SceneCanvas(self.runtime, "jelly", window)
        scene._take_window_focus()
        self.assertTrue(window.active)
        scene.leaveEvent(QtCore.QEvent(QtCore.QEvent.Type.Leave))
        self.assertFalse(window.active)
        self.assertEqual(window.releases, 1)
        window.active = True
        scene._take_window_focus()
        scene.leaveEvent(QtCore.QEvent(QtCore.QEvent.Type.Leave))
        self.assertTrue(window.active)
        self.assertEqual(window.releases, 1)
