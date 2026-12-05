"""Verify the compact Ningbo summary uses the city results from the weather page."""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from wisland.services.weather import weather_glyph
from wisland.ui.pages.home import HomePage


class HomeWeatherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_home_uses_ningbo_even_when_another_city_is_first(self):
        page = HomePage(SimpleNamespace())
        self.addCleanup(page.close)
        page.weather.set_cities([
            {"name": "Yuhuan", "temp": 18, "desc": "小雨", "icon": "10d"},
            {"name": "Ningbo", "temp": 0, "desc": "晴", "icon": "01d"},
        ])
        self.assertEqual(page.weather.temp.text(), "0°")
        self.assertEqual(page.weather.condition.text(), "晴")
        self.assertEqual(page.weather.icon.glyph, weather_glyph("01d"))

        page.weather.set_cities([{"name": "Yuhuan", "temp": 18, "desc": "小雨"}])
        self.assertEqual(page.weather.temp.text(), "")
        self.assertEqual(page.weather.condition.text(), "暂无数据")

    def test_weather_shares_the_launcher_row_without_increasing_home_height(self):
        page = HomePage(SimpleNamespace())
        self.addCleanup(page.close)
        page.resize(620, page.preferred_height())
        page.show()
        self.app.processEvents()
        self.assertEqual(page.preferred_height(), 300)
        self.assertLess(page.strip.geometry().right(), page.weather.geometry().left())
        self.assertLessEqual(abs(page.strip.geometry().center().y() - page.weather.geometry().center().y()), 1)
