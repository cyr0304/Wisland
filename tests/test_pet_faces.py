"""用 Qt 实际绘制检查两处小形象和通知切换。"""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtWidgets

from wisland.ui.compact import CompactView
from wisland.ui.pages.home import HomePage
from wisland.ui.theme import theme


STYLES = ("glow", "cat", "frog", "pixel", "owl", "axolotl")


def render(draw, width, height):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    try:
        draw(painter, QtCore.QRectF(0, 0, width, height))
    finally:
        painter.end()
    return bytes(image.constBits())


class PetFacesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_startup_draw_can_pick_all_six_styles(self):
        from wisland.ui.pet_styles import choose_pet_style

        for style in STYLES:
            with self.subTest(style=style), patch("wisland.ui.pet_styles.random.choice", return_value=style) as choice:
                self.assertEqual(choose_pet_style(), style)
                self.assertEqual(tuple(choice.call_args.args[0]), STYLES)

    def test_home_and_compact_have_all_six_styles_in_both_color_schemes(self):
        with patch("wisland.ui.compact.time.monotonic", return_value=100.0):
            for mode in ("dark", "light"):
                fingerprints = set()
                theme.set_mode(mode)
                try:
                    for style in STYLES:
                        with self.subTest(theme=mode, style=style):
                            home = HomePage(SimpleNamespace(), pet_style=style)
                            compact = CompactView(pet_style=style)
                            self.assertEqual(home.pet.face.style, compact.pet.style)
                            self.assertIsNot(home.pet.face, compact.pet)
                            small = render(lambda p, r: compact._paint_pet(p, r, 1), 150, 34)
                            large = render(lambda p, r: home.pet.face.paint(
                                p, r.center().x(), r.center().y(), 2.3, 1.0, QtCore.QPointF(), False), 162, 156)
                            self.assertGreater(sum(byte != 0 for byte in small), 100)
                            self.assertGreater(sum(byte != 0 for byte in large), 200)
                            for row in (0, 33):
                                if style != "glow":
                                    self.assertFalse(any(small[row*600:(row+1)*600]), "胶囊边缘不能裁切形象")
                            fingerprints.add(small)
                            home.deleteLater()
                    self.assertEqual(len(fingerprints), 6)
                finally:
                    theme.set_mode("auto")
        self.app.processEvents()

    def test_every_style_reacts_to_pointer_and_notice_in_both_sizes(self):
        with patch("wisland.ui.compact.time.monotonic", return_value=100.0) as clock:
            for style in STYLES:
                for scale, width, height in ((1, 150, 34), (2.3, 162, 156)):
                    with self.subTest(style=style, scale=scale):
                        clock.return_value = 100.0
                        face = CompactView(pet_style=style).pet
                        def frame(near=False):
                            point = QtCore.QPointF(35, -8) if near else QtCore.QPointF()
                            return render(lambda p, r: face.paint(p, r.center().x(), r.center().y(),
                                                                  scale, 1.0, point, near), width, height)
                        idle = frame()
                        clock.return_value = 102.57
                        self.assertNotEqual(idle, frame(), "待机时也要有动效")
                        reaction = None
                        for t in (102.65, 102.72, 102.82, 102.92):
                            clock.return_value = t
                            reaction = frame(True)
                        clock.return_value = 103.00
                        face.react()
                        clock.return_value = 103.28
                        notification = frame(True)
                        self.assertNotEqual(idle, reaction)
                        self.assertNotEqual(idle, notification)
                        self.assertNotEqual(reaction, notification)

    def test_notice_reaction_waits_for_compact_face_to_return_and_expires(self):
        with patch("wisland.ui.compact.time.monotonic", return_value=100.0) as clock:
            compact = CompactView(pet_style="cat")
            compact.set_view("pet")
            compact.show_activity({"title": "新消息"}, 4.0)
            compact.queue_pet_notice()
            with patch.object(compact.pet, "react", wraps=compact.pet.react) as react:
                clock.return_value = 101.0
                render(lambda p, r: compact.paint(p, r, 1, 0), 270, 44)
                react.assert_not_called()
                clock.return_value = 104.3
                render(lambda p, r: compact.paint(p, r, 1, 0), 150, 34)
                react.assert_called_once()
                render(lambda p, r: compact.paint(p, r, 1, 0), 150, 34)
                react.assert_called_once()
                compact.show_activity({"title": "又一条消息"}, 4.0)
                compact.queue_pet_notice()
                clock.return_value = 121.0
                render(lambda p, r: compact.paint(p, r, 1, 0), 150, 34)
                react.assert_called_once()

    def test_animated_features_stay_within_capsule_edges(self):
        with patch("wisland.ui.compact.time.monotonic", return_value=100.0) as clock:
            for style in STYLES[1:]:
                with self.subTest(style=style):
                    clock.return_value = 100.0
                    compact = CompactView(pet_style=style)
                    compact.look = QtCore.QPointF(22, -6)
                    compact.near = True
                    compact.pet.react()
                    for step in range(61):
                        clock.return_value = 100.0 + step * 0.03
                        pixels = render(lambda p, r: compact._paint_pet(p, r, 1), 150, 34)
                        if any(pixels[:600]) or any(pixels[-600:]):
                            self.fail(f"{style} 动态部位裁切，时间 {step * 0.03:.2f}s")
