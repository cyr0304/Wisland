"""Cover the rolling dashboard data and its visible states."""
import os
import unittest
from datetime import date, datetime
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtGui, QtTest, QtWidgets


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_rolling_month_includes_first_day_and_fills_gaps(self):
        from wisland.ui.usage_history import UsageHistory

        history = UsageHistory({
            "asOf": "2026-12-03",
            "days": [
                {"date": "2026-12-03", "total": 16, "priceUsd": 2, "unpricedTokens": 2},
                {"date": "2026-11-04", "total": 8, "priceUsd": 1, "unpricedTokens": 0},
                {"date": "2026-11-03", "total": 4, "priceUsd": 9, "unpricedTokens": 0},
                {"date": "2026-01-01", "total": 2, "priceUsd": 0, "unpricedTokens": 2},
                {"date": "2026-12-04", "total": 100, "priceUsd": 100, "unpricedTokens": 0},
            ],
        })
        self.assertEqual(len(history.recent), 30)
        self.assertEqual(history.recent[0].date, date(2026, 11, 4))
        self.assertEqual(history.recent[1].total, 0)
        self.assertEqual(history.month, (24, 3, 2))
        self.assertEqual(history.weekly[-1].total, 16)
        self.assertEqual(history.cumulative[-1].total, 30)
        self.assertEqual(history.cumulative[0].total, 2)
        self.assertEqual(history.calendar[-1].date, date(2026, 12, 3))

    def test_weekly_quota_does_not_use_the_shorter_limit_or_another_bucket(self):
        from wisland.ui.usage_history import quota_summary

        account = {
            "rateLimits": {"primary": {"usedPercent": 20, "windowDurationMins": 300}},
            "rateLimitResetCredits": {"availableCount": 2, "credits": None},
            "rateLimitsByLimitId": {
                "other": {"primary": {"usedPercent": 80, "windowDurationMins": 10080}},
                "codex": {"secondary": {"usedPercent": 3, "windowDurationMins": 10080, "resetsAt": 1000},
                          "planType": "pro", "credits": {"balance": 0}},
            },
        }
        quota = quota_summary(account)
        self.assertEqual(quota.week, (97, 1000))
        self.assertEqual(quota.five_hour, (None, None))
        self.assertEqual((quota.plan, quota.credits, quota.reset_credits), ("Pro", "0", 2))
        quota = quota_summary({"rateLimits": account["rateLimits"]})
        self.assertEqual(quota.week, (None, None))
        self.assertEqual(quota.five_hour, (80, None))

    def test_page_shows_each_quota_with_its_own_reset_date_and_time(self):
        from wisland.ui.quota import QuotaHover
        from wisland.ui.pages.usage import UsagePage
        from wisland.ui.usage_history import quota_summary

        now = datetime(2026, 12, 3, 23, 30).timestamp()
        reset_short = int(datetime(2026, 12, 4, 2, 15).timestamp())
        reset_week = int(datetime(2026, 12, 10, 19, 45).timestamp())
        quota = quota_summary({"rateLimits": {
            "primary": {"usedPercent": 7, "windowDurationMins": 10080, "resetsAt": reset_week},
            "secondary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": reset_short},
        }})
        page = UsagePage(None)
        self.addCleanup(page.stop)
        parent = QtWidgets.QWidget()
        self.addCleanup(parent.close)
        hover = QuotaHover(parent, page)
        with patch("wisland.ui.pages.usage.time.time", return_value=now):
            page._present_quota()
            self.assertEqual(page.five_hour.state.text(), "等待读取")
            page.account_pending = True
            page._present_quota()
            self.assertEqual(page.five_hour.state.text(), "正在读取…")
            page._account_done(quota)
            self.assertEqual(page.week.value.text(), "93%")
            self.assertEqual(page.five_hour.value.text(), "0%")
            self.assertEqual(page.five_hour.bar.remaining, 0)
            self.assertIsNone(page.five_hour.reset)
            self.assertEqual(hover.five_hour.reset.text(), "12-04 02:15 重置")
            self.assertEqual(hover.week.reset.text(), "12-10 19:45 重置")

        with patch("wisland.ui.pages.usage.time.time", return_value=reset_short + 60):
            page._present_quota()
            self.assertEqual(page.five_hour.state.text(), "上次剩余 · 已过期")
            self.assertEqual(page.week.state.text(), "剩余")
            page._account_done(None)
            self.assertEqual(page.week.state.text(), "上次剩余 · 已过期")
            page._account_done(quota_summary({}))
            self.assertEqual(page.five_hour.state.text(), "暂不可用")
            self.assertEqual(page.five_hour.value.text(), "—")
            self.assertIsNone(page.five_hour.bar.remaining)
            self.assertEqual(hover.five_hour.reset.text(), "")

    def test_quota_hover_stays_anchored_and_tracks_the_whole_region(self):
        from wisland.ui.quota import QuotaHover, anchored_quota_rect
        from wisland.ui.pages.usage import UsagePage

        area = QtCore.QRect(0, 0, 400, 400)
        size = QtCore.QSize(250, 142)
        bottom_right = QtCore.QRect(350, 355, 32, 32)
        above = anchored_quota_rect(bottom_right, size, area, prefer_above=False)
        self.assertTrue(area.contains(above))
        self.assertLess(above.bottom(), bottom_right.top())
        top_left = QtCore.QRect(2, 2, 40, 32)
        below = anchored_quota_rect(top_left, size, area, prefer_above=True)
        self.assertTrue(area.contains(below))
        self.assertGreater(below.top(), top_left.bottom())

        parent = QtWidgets.QWidget()
        parent.setGeometry(area)
        parent.show()
        self.addCleanup(parent.close)
        page = UsagePage(None)
        self.addCleanup(page.stop)
        popup = QuotaHover(parent, page)
        area.moveTopLeft(parent.mapToGlobal(QtCore.QPoint()))
        anchor = bottom_right.translated(area.topLeft())
        outside = area.topLeft()
        with patch.object(page, "_refresh_account") as refresh:
            popup.track(anchor, anchor.center(), area, True, now=1)
            self.assertFalse(popup.isVisible())
            popup.track(anchor, anchor.center(), area, True, now=1.25)
            self.assertTrue(popup.isVisible())
            refresh.assert_called_once()
            geometry = popup.geometry()
            card_center = parent.mapToGlobal(geometry.center())
            popup.track(anchor, outside, area, True, now=1.3)
            popup.track(anchor, card_center, area, True, now=1.45)
            popup.track(anchor, card_center, area, True, now=2)
            self.assertTrue(popup.isVisible())
            self.assertEqual(popup.geometry(), geometry)
            popup.track(anchor, outside, area, True, now=2.1)
            popup.track(anchor, outside, area, True, now=2.5)
            self.assertFalse(popup.isVisible())

    def test_page_switches_activity_view_and_keeps_prior_history_on_transient_failure(self):
        from wisland.ui.pages.usage import UsagePage
        from wisland.ui.usage_bar import LiveUsageBar

        day = {"total": 1000, "input": 900, "output": 100, "cached": 450,
               "priceUsd": 1.5, "unpricedTokens": 0}
        page = UsagePage(None)
        self.addCleanup(page.stop)
        live_updates = []
        page.live_changed.connect(lambda values, state: live_updates.append((values, state)))
        page.pending = True
        page._read(0, {"found": True, "issues": 0, "today": day, "lifetime": day,
                       "asOf": "2026-12-03", "days": [{"date": "2026-12-03", **day}],
                       "live": {"available": True, "outputRate": 1, "priceUsd": 1.5,
                                "unpricedTokens": 0}})
        self.assertIsNone(page.findChild(LiveUsageBar))
        self.assertEqual(live_updates[-1], (("1 tok/s", "1K tok", "50%", "$1.50"), "active"))
        self.assertEqual(page.metrics["month"].text(), "1K")
        self.assertEqual(page.cost_month.text(), "$1.50")
        self.assertEqual(page.activity.mode, "daily")
        page.activity_buttons["weekly"].click()
        self.assertEqual(page.activity.mode, "weekly")
        page.activity_buttons["cumulative"].click()
        self.assertEqual(page.activity.mode, "cumulative")
        page.pending = True
        page._read(0, {"error": "IOException"})
        self.assertEqual(page.metrics["month"].text(), "1K")
        self.assertIn("无法", page.status.text())

    def test_chart_tooltips_show_date_and_compact_token_count_on_separate_lines(self):
        from wisland.ui.usage_charts import ActivityChart
        from wisland.ui.usage_history import UsageHistory

        chart = ActivityChart()
        self.addCleanup(chart.close)
        chart.resize(584, chart.height())
        chart.show()
        chart.set_history(UsageHistory({
            "asOf": "2026-12-03",
            "days": [
                {"date": "2026-11-13", "total": 1234, "priceUsd": 0, "unpricedTokens": 0},
                {"date": "2026-11-20", "total": 2500000, "priceUsd": 0, "unpricedTokens": 0},
                {"date": "2026-12-03", "total": 1050000000, "priceUsd": 0, "unpricedTokens": 0},
            ],
        }))
        cases = (
            ("daily", (20, 13, 0), ("11月13日", "11月20日", "12月3日")),
            ("weekly", (3, 2, 0), ("11月9日 至 11月15日", "11月16日 至 11月22日", "11月30日 至 12月3日")),
        )
        for mode, offsets, dates in cases:
            chart.set_mode(mode)
            for offset, date_text, expected in zip(offsets, dates, ("1.23K", "2.5M", "1.05B")):
                with self.subTest(mode=mode, expected=expected):
                    column, row = divmod(290 - offset, 7) if mode == "daily" else (41 - offset, 0)
                    pos = QtCore.QPoint(round((column + 0.5) * chart.width() / 42),
                                         row * 12 + 8 if mode == "daily" else 80)
                    event = QtGui.QHelpEvent(QtCore.QEvent.Type.ToolTip, pos, chart.mapToGlobal(pos))
                    QtWidgets.QApplication.sendEvent(chart, event)
                    card = chart.hover_card
                    self.assertEqual((card.date_label.text(), card.value_label.text()), (date_text, f"{expected} Tokens"))

    def test_direct_mouse_hover_shows_activity_tooltip_on_inactive_island_window(self):
        from wisland.ui.pages.usage import UsagePage
        from wisland.ui.usage_history import UsageHistory

        foreground = QtWidgets.QWidget()
        window = QtWidgets.QWidget(None, QtCore.Qt.WindowType.Tool)
        window.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating)
        window.move(20, 20)
        foreground.move(20, 550)
        self.addCleanup(foreground.close)
        self.addCleanup(window.close)
        page = UsagePage(None)
        self.addCleanup(page.stop)
        QtWidgets.QVBoxLayout(window).addWidget(page)
        page.activity.set_history(UsageHistory({
            "asOf": "2026-12-03",
            "days": [{"date": "2026-12-03", "total": 1234, "priceUsd": 0, "unpricedTokens": 0}],
        }))
        window.resize(640, 474)
        window.show()
        foreground.show()
        foreground.activateWindow()
        QtTest.QTest.qWait(100)
        self.assertFalse(window.isActiveWindow())
        chart = page.activity
        for mode, y, date_text in (("daily", 44, "12月3日"), ("weekly", 20, "11月30日 至 12月3日")):
            with self.subTest(mode=mode):
                chart.set_mode(mode)
                QtTest.QTest.mouseMove(foreground.windowHandle(), QtCore.QPoint(30, 30))
                QtTest.QTest.qWait(350)
                pos = QtCore.QPoint(round(chart.width() * 41.5 / 42), y)
                QtTest.QTest.mouseMove(window.windowHandle(), chart.mapTo(window, pos))
                QtTest.QTest.qWait(850)
                self.assertTrue(chart.hover_card.isVisible())
                self.assertEqual((chart.hover_card.date_label.text(), chart.hover_card.value_label.text()),
                                 (date_text, "1.23K Tokens"))
                self.assertFalse(window.isActiveWindow())
                previous = QtCore.QPoint(round(chart.width() * 40.5 / 42), y)
                QtTest.QTest.mouseMove(window.windowHandle(), chart.mapTo(window, previous))
                self.assertEqual(chart.hover_card.value_label.text(), "0 Tokens")
        page.hide()
        self.assertFalse(chart.hover_card.isVisible())
        self.assertFalse(window.testAttribute(QtCore.Qt.WidgetAttribute.WA_AlwaysShowToolTips))

    def test_cost_chart_uses_the_same_two_line_card_with_estimate_marker(self):
        from wisland.ui.usage_charts import CostChart
        from wisland.ui.usage_history import DayUsage

        chart = CostChart()
        self.addCleanup(chart.close)
        chart.resize(300, chart.height())
        chart.show()
        chart.set_days((DayUsage(date(2026, 11, 18), 1000, 49.62, 5),
                        DayUsage(date(2026, 11, 19), 125, 0, 125)))
        for x, expected in ((60, ("11月18日", "$49.62*")), (240, ("11月19日", "—"))):
            pos = QtCore.QPoint(x, 30)
            event = QtGui.QHelpEvent(QtCore.QEvent.Type.ToolTip, pos, chart.mapToGlobal(pos))
            QtWidgets.QApplication.sendEvent(chart, event)
            self.assertTrue(chart.hover_card.isVisible())
            self.assertEqual((chart.hover_card.date_label.text(), chart.hover_card.value_label.text()), expected)

    def test_cumulative_plot_shows_numbered_scale_and_compact_total_at_hovered_week(self):
        from wisland.ui.usage_charts import ActivityChart
        from wisland.ui.usage_history import UsageHistory

        chart = ActivityChart()
        self.addCleanup(chart.close)
        chart.resize(584, chart.height())
        chart.show()
        chart.set_history(UsageHistory({
            "asOf": "2026-12-04",
            "days": [
                {"date": "2026-11-25", "total": 1000000000, "priceUsd": 0, "unpricedTokens": 0},
                {"date": "2026-12-04", "total": 1230498983, "priceUsd": 0, "unpricedTokens": 0},
            ],
        }))
        chart.set_mode("cumulative")
        left, ticks = chart._cumulative_axis()
        self.assertGreater(left, 0)
        self.assertEqual(ticks, (0, 1000000000, 2000000000, 3000000000))
        for x, expected in ((569, ("截至 11月29日", "1B Tokens")),
                            (578, ("截至 12月4日", "2.23B Tokens"))):
            pos = QtCore.QPoint(x, 30)
            event = QtGui.QHelpEvent(QtCore.QEvent.Type.ToolTip, pos, chart.mapToGlobal(pos))
            QtWidgets.QApplication.sendEvent(chart, event)
            self.assertTrue(chart.hover_card.isVisible())
            self.assertEqual((chart.hover_card.date_label.text(), chart.hover_card.value_label.text()), expected)
        scale_pos = QtCore.QPoint(left - 1, 30)
        QtWidgets.QApplication.sendEvent(
            chart, QtGui.QHelpEvent(QtCore.QEvent.Type.ToolTip, scale_pos, chart.mapToGlobal(scale_pos)))
        self.assertFalse(chart.hover_card.isVisible())


if __name__ == "__main__":
    unittest.main()
