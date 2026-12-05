"""Verify the six standby mascots in the real homepage and compact painters."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from wisland.ui.compact import CompactView, create_pet_face
from wisland.ui.pages.home import HomePage


def render(face, cursor, near):
    image = QtGui.QImage(162, 156, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    try:
        face.paint(painter, 81, 78, 2.3, 1, cursor, near)
    finally:
        painter.end()
    return bytes(image.constBits())


class IdlePetRotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_all_six_faces_ignore_pointer_and_notice_but_animate_while_idle(self):
        from wisland.ui.pet_styles import PET_NAMES

        with patch("wisland.ui.compact.time.monotonic", return_value=100) as clock:
            for style in PET_NAMES:
                with self.subTest(style=style):
                    clock.return_value = 100
                    plain = create_pet_face(style, idle_only=True)
                    interacted = create_pet_face(style, idle_only=True)
                    start = render(plain, QtCore.QPointF(), False)
                    self.assertEqual(start, render(interacted, QtCore.QPointF(90, -10), True))
                    for step in range(1, 15):
                        clock.return_value = 100 + step * .047
                        interacted.react()
                        stable = render(plain, QtCore.QPointF(), False)
                        self.assertEqual(stable, render(interacted, QtCore.QPointF(-60, 30), True))
                    self.assertNotEqual(start, stable)

    def test_timer_changes_the_shared_style_without_repeating(self):
        from wisland.ui.pet_styles import IdlePetRotation

        with patch("wisland.ui.pet_styles.random.choice", side_effect=lambda choices: choices[0]):
            controller = IdlePetRotation(interval_ms=10)
            initial = controller.style
            home = HomePage(SimpleNamespace(), pet_style=initial)
            compact = CompactView(pet_style=initial)
            idle_action = next(action for action in home.living._menu.actions() if action.text() == "随机小形象")
            idle_action.trigger()
            self.assertIs(home.living._stage.currentWidget(), home.pet)
            self.assertEqual(home.living.current_name, "随机小形象")
            self.assertEqual(home.pet.face.style, compact.pet.style)
            controller.style_changed.connect(home.pet.set_idle_style)
            controller.style_changed.connect(compact.set_idle_pet_style)
            signal = QtTest.QSignalSpy(controller.style_changed)
            controller.start()
            try:
                self.assertTrue(signal.wait(250))
            finally:
                controller.stop()
            self.assertNotEqual(controller.style, initial)
            self.assertEqual(home.pet.face.style, controller.style)
            self.assertEqual(compact.pet.style, controller.style)
