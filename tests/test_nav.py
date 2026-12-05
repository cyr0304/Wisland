"""Check the restored navigation and the two new icon shapes."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from wisland.ui.island import EXP_W, NAV_H, PAD, Island
from wisland.ui.nav import ICON_W, NavBar
from wisland.ui.pages.base import Page
from wisland.ui.theme import G, theme


ITEMS = [
    ("home", G.HOME, "主页"),
    ("msg", G.MESSAGE, "消息"),
    ("stock", G.STOCK, "股票"),
    ("weather", G.CLOUD, "天气"),
    ("ctl", G.SLIDERS, "控制"),
    ("trans", G.TRANSLATE, "翻译"),
    ("usage", G.PULSE, "用量"),
]


class NavTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def make_nav(self, items=ITEMS):
        nav = NavBar(items)
        nav.resize(EXP_W - 2 * PAD, NAV_H)
        return nav

    def test_original_height_alignment_order_and_mouse_switch(self):
        nav = self.make_nav()
        self.assertEqual(nav.height(), 36)
        self.assertEqual(NAV_H, 36)
        nav.anchor_fn = lambda: 72
        settings = nav.add_right_button(G.GEAR, "设置", lambda: None)
        nav.show()
        self.app.processEvents()
        try:
            self.assertEqual(nav.keys(), [key for key, _, _ in ITEMS])
            expected = nav._rects()
            self.assertAlmostEqual(expected[0].center().x(), 72)
            self.assertTrue(all(rect.width() == ICON_W for rect in expected[1:]))
            self.assertGreater(expected[0].width(), ICON_W)
            self.assertEqual(settings.geometry().right(), nav.width() - 1)
            changes = []
            nav.changed.connect(changes.append)
            point = expected[3].center().toPoint()
            QtTest.QTest.mouseClick(nav, QtCore.Qt.MouseButton.LeftButton, pos=point)
            self.assertEqual(changes, ["weather"])
            self.assertEqual(nav.current(), "weather")
        finally:
            nav.close()

    def test_only_weather_and_usage_change_pixels_in_each_theme(self):
        ordinary = [(f"old-{key}" if key in ("weather", "usage") else key, glyph, title)
                    for key, glyph, title in ITEMS]
        new_nav = self.make_nav()
        old_nav = self.make_nav(ordinary)

        def rendered(nav):
            image = QtGui.QImage(nav.size(), QtGui.QImage.Format.Format_ARGB32)
            image.fill(0)
            painter = QtGui.QPainter(image)
            nav.render(painter, QtCore.QPoint(), QtGui.QRegion(), QtWidgets.QWidget.RenderFlag.DrawChildren)
            painter.end()
            return image

        prior_mode = theme.mode
        try:
            for mode in ("dark", "light", "rouge", "sky"):
                with self.subTest(mode=mode):
                    theme.set_mode(mode)
                    actual, original = rendered(new_nav), rendered(old_nav)
                    weather, usage = (new_nav._rects()[index].toAlignedRect() for index in (3, 6))
                    differences = [
                        QtCore.QPoint(x, y)
                        for y in range(NAV_H)
                        for x in range(actual.width())
                        if actual.pixel(x, y) != original.pixel(x, y)
                    ]
                    self.assertTrue(any(weather.contains(point) for point in differences))
                    self.assertTrue(any(usage.contains(point) for point in differences))
                    self.assertTrue(all(weather.contains(point) or usage.contains(point) for point in differences))
        finally:
            theme.set_mode(prior_mode)

    def test_reduced_motion_settles_selection_and_keeps_the_usage_anchor(self):
        nav = self.make_nav()
        self.addCleanup(nav.close)
        nav.show()
        self.app.processEvents()
        with patch("wisland.ui.nav._motion_enabled", return_value=False):
            nav.set_current("usage")
        self.assertFalse(nav._t.isActive())
        self.assertEqual(nav._lens_offset.x, 0)
        self.assertEqual(nav.w[-1].x, nav.full_w[-1])
        self.assertEqual(nav.item_global_rect("usage").center(),
                         nav.mapToGlobal(nav._rects()[-1].toAlignedRect().center()))

    def test_nav_retains_its_original_edge_placement_and_page_height(self):
        page = Page()
        page.key = "home"
        with patch.object(Island, "_request_backdrop"):
            island = Island([page])
            try:
                for edge in ("top", "bottom", "left", "right"):
                    with self.subTest(edge=edge):
                        island.edge = edge
                        island._place_nav()
                        width, height = island.expanded_size()
                        island.content.setGeometry(island._content_rect(width, height))
                        island.content.layout().activate()
                        self.assertEqual(island.stack.height(), page.preferred_height())
                        self.assertEqual(island.nav.y() > island.stack.geometry().bottom(), edge == "bottom")
            finally:
                island.timer.stop()
                island.backdrop.stop()
                island.deleteLater()
