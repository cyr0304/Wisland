"""Codex 用量、额度与活动仪表盘。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtWidgets

from ...core.bg import run_bg
from ...services.token_meter import TokenMeter
from ...services.usage import codex_limits
from ..quota import QuotaReadout
from ..theme import G, W, theme, ui_font
from ..usage_bar import API_ESTIMATE_TIP, LIVE_EMPTY
from ..usage_charts import ActivityChart, CostChart
from ..usage_history import UsageHistory, compact_number, estimate_text, quota_summary
from ..widgets import Card, IconButton, Label, hbox, vbox
from .base import Page

REFRESH_MS = 1000
ACCOUNT_REFRESH_SECONDS = 300
ACCOUNT_RETRY_SECONDS = 30
RIGHT = QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter


def token_line(counts):
    return (f"{compact_number(counts['total'])} tokens · 输入 {compact_number(counts['input'])}"
            f" · 输出 {compact_number(counts['output'])} · 缓存读取 {compact_number(counts['cached'])}")


def live_values(today, live):
    if not live["available"]:
        return LIVE_EMPTY
    rate = f"{compact_number(live['outputRate'], decimals=2)} tok/s"
    cache = f"{today['cached'] / today['input']:.0%}" if today["input"] else "—"
    price = estimate_text(today["total"], live["priceUsd"], live["unpricedTokens"])
    return rate, f"{compact_number(today['total'])} tok", cache, price


def period_price(counts):
    price = estimate_text(counts["total"], counts["priceUsd"], counts["unpricedTokens"]) if counts else "—"
    return f"API 估算 {price}"


class UsagePage(Page):
    key, glyph, title, height = "usage", G.PULSE, "用量", 474
    today_changed = QtCore.Signal(str, str)
    live_changed = QtCore.Signal(tuple, str)
    quota_changed = QtCore.Signal(tuple, tuple)

    def __init__(self, ctx):
        super().__init__(ctx)
        self.pending = False
        self.request_id = 0
        self.updated = 0.0
        self.account_pending = False
        self.next_account_refresh = 0.0
        self.quota_updated = None
        self.quota_failed = False
        self.closed = False
        self.quota = quota_summary({})
        self.metrics = {}
        self._tooltip_window = None

        self.five_hour = QuotaReadout("5 小时额度")
        self.week = QuotaReadout("每周额度")
        quota = Card(radius=16)
        quota.setLayout(vbox(
            self.five_hour, self.week, 4,
            hbox(*(self._metric(key, title) for key, title in (
                ("today", "今日 Token"), ("month", "近 30 天 Token"), ("lifetime", "累计 Token"))), spacing=12),
            spacing=9, margins=(14, 12, 14, 12),
        ))

        self.plan = Label("—", 22, W.DemiBold)
        self.credits = Label("—", 16, W.DemiBold, align=RIGHT, num=True)
        self.reset_credits = Label("—", 14, W.DemiBold, align=RIGHT, num=True)
        self.account_status = Label("等待读取", 11, level=2)
        account = Card(radius=16, alpha=1.24)
        account.setFixedWidth(174)
        account.setLayout(vbox(Label("Codex 账户", 12, W.DemiBold), self.plan, self.account_status, None,
                               hbox(Label("积分", 12, level=2), None, self.credits),
                               hbox(Label("可用重置次数", 11, level=2), None, self.reset_credits),
                               spacing=4, margins=(14, 10, 14, 11)))

        self.cost_month = Label("—", 19, W.DemiBold, num=True)
        self.cost_today = Label("—", 16, W.DemiBold, align=RIGHT, num=True)
        self.cost_chart = CostChart()
        self.cost_chart.setToolTip(API_ESTIMATE_TIP)
        cost = Card(radius=16)
        cost.setLayout(hbox(
            vbox(Label("API 成本估算", 12, W.DemiBold), self.cost_month, Label("近 30 天", 11, level=2), spacing=2),
            (self.cost_chart, 1),
            vbox(Label("今日", 11, level=2, align=RIGHT), self.cost_today, spacing=2),
            spacing=14, margins=(14, 8, 14, 8),
        ))
        for value in (self.cost_month, self.cost_today):
            value.setToolTip(API_ESTIMATE_TIP)

        self.activity = ActivityChart()
        self.activity_group = QtWidgets.QButtonGroup(self)
        self.activity_buttons = {}
        for key, title in (("daily", "每天"), ("weekly", "每周"), ("cumulative", "累计")):
            button = QtWidgets.QPushButton(title, checkable=True, checked=key == "daily")
            button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            button.setFont(ui_font(11, W.Medium))
            button.setFixedSize(48, 23)
            button.clicked.connect(lambda _checked, mode=key: self.activity.set_mode(mode))
            self.activity_buttons[key] = button
            self.activity_group.addButton(button)
        activity_card = Card(radius=16)
        activity_card.setLayout(vbox(
            hbox(Label("Token 活动", 13, W.DemiBold), None, *self.activity_buttons.values(), spacing=4),
            self.activity, spacing=6, margins=(14, 9, 14, 6),
        ))
        self.refresh_btn = IconButton(G.REFRESH, 27, 12, "刷新用量和额度", filled=True)
        self.refresh_btn.setAccessibleName("刷新用量和额度")
        self.refresh_btn.clicked.connect(self._refresh_all)
        self.status = Label("等待读取本机记录", 11, level=2)
        self.setLayout(vbox(hbox((quota, 1), account, spacing=8), cost, activity_card,
                            hbox(self.status, None, self.refresh_btn), spacing=8))
        theme.changed.connect(self._style_buttons)
        self._style_buttons()

        self.meter = TokenMeter()
        self.timeout = QtCore.QTimer(self, singleShot=True, interval=60000, timeout=self._timed_out)
        self.autorefresh = QtCore.QTimer(self, interval=REFRESH_MS, timeout=self._tick)

    def _metric(self, key, title):
        value = Label("—", 17, W.DemiBold, num=True)
        self.metrics[key] = value
        return (vbox(Label(title, 11, level=2), value, spacing=1), 1)

    def _style_buttons(self):
        color = theme.qss_color
        style = (
            f"QPushButton{{background:{color(theme.track())};color:{color(theme.text2())};"
            "border:1px solid transparent;border-radius:11px;}"
            f"QPushButton:hover{{background:{color(theme.hover())};color:{color(theme.text())};}}"
            f"QPushButton:checked{{background:{color(theme.active_pill())};color:{color(theme.pill_text())};}}"
            f"QPushButton:focus{{border-color:{color(theme.accent)};}}"
        )
        for button in self.activity_buttons.values():
            button.setStyleSheet(style)

    def _tick(self):
        self.refresh(quiet=True)
        self._refresh_account()
        self._present_quota()

    def _refresh_all(self):
        self.refresh()
        self._refresh_account(force=True)

    def _refresh_account(self, *, force=False):
        if self.closed or self.account_pending:
            return
        if not force and time.monotonic() < self.next_account_refresh:
            return
        self.account_pending = True
        self.account_status.setText("正在读取…")
        self._present_quota()
        run_bg(lambda: quota_summary(codex_limits(raw=True)), on_done=self._account_done,
               on_error=lambda _: self._account_done(None))

    def _account_done(self, result):
        if self.closed:
            return
        self.account_pending = False
        self.quota_failed = result is None
        if result is None:
            self.next_account_refresh = time.monotonic() + ACCOUNT_RETRY_SECONDS
            have_quota = self.quota.week.remaining is not None or self.quota.five_hour.remaining is not None
            self.account_status.setText("暂未更新 · 上次数据" if have_quota else "额度读取失败")
            self._present_quota()
            return
        self.quota_updated = time.monotonic()
        self.next_account_refresh = self.quota_updated + ACCOUNT_REFRESH_SECONDS
        self.quota = result
        self.plan.setText(result.plan)
        self.plan.setToolTip(result.plan if result.plan != "—" else "")
        self.credits.setText(result.credits)
        self.reset_credits.setText("—" if result.reset_credits is None else f"{result.reset_credits} 次")
        self.account_status.setText("")
        self._present_quota()

    def _present_quota(self):
        now = time.time()
        stale = self.quota_failed or (self.quota_updated is not None
                                    and time.monotonic() - self.quota_updated >= ACCOUNT_REFRESH_SECONDS)
        if self.account_pending:
            missing = "正在读取…"
        elif self.quota_updated is None and not self.quota_failed:
            missing = "等待读取"
        else:
            missing = "暂不可用"
        readings = []
        for row, window in ((self.five_hour, self.quota.five_hour), (self.week, self.quota.week)):
            if window.remaining is None:
                state = missing
            elif stale or (window.resets_at is not None and window.resets_at <= now):
                state = "上次剩余 · 已过期"
            else:
                state = "剩余"
            row.present(window, state)
            readings.append((window, state))
        self.quota_changed.emit(*readings)

    def _set_live(self, values, state):
        self.live_changed.emit(values, state)
        self.today_changed.emit(values[1], values[3])

    def showEvent(self, event):
        super().showEvent(event)
        window = self.window()
        attr = QtCore.Qt.WidgetAttribute.WA_AlwaysShowToolTips
        if not window.testAttribute(attr):
            # 悬浮窗平时不抢焦点，Qt 在顶层窗口上判断是否允许提示。
            window.setAttribute(attr)
            self._tooltip_window = window

    def hideEvent(self, event):
        if self._tooltip_window is not None:
            self._tooltip_window.setAttribute(QtCore.Qt.WidgetAttribute.WA_AlwaysShowToolTips, False)
            self._tooltip_window = None
        super().hideEvent(event)

    def on_show(self):
        super().on_show()
        self.autorefresh.start()
        self._refresh_account()
        if not self.updated or time.monotonic() - self.updated >= REFRESH_MS / 1000:
            self.refresh()

    def on_hide(self):
        super().on_hide()
        self.autorefresh.stop()

    def refresh(self, *, quiet=False):
        if self.closed or self.pending:
            return
        self.pending = True
        self.request_id += 1
        request = self.request_id
        self.refresh_btn.setEnabled(False)
        if not quiet:
            self.status.setText("正在读取…")
        self.timeout.start()
        run_bg(self.meter.snapshot, on_done=lambda data: self._read(request, data),
               on_error=lambda _: self._complete(request, "无法读取 Token Meter 数据"))

    def _read(self, request, data):
        if not self.pending or request != self.request_id:
            return
        try:
            if data.get("error"):
                self._complete(request, "Token Meter 无法扫描本机记录")
                return
            if not data["found"]:
                self._complete(request, "未找到本机 Codex 会话记录")
                return
            history = UsageHistory(data)
            live = data["live"]
            values = live_values(data["today"], live)
            state = "unavailable"
            if live["available"] and not data["issues"]:
                state = "active" if live["outputRate"] else "idle"
            for key in ("today", "lifetime"):
                counts = data[key]
                self.metrics[key].setText(compact_number(counts["total"]))
                self.metrics[key].setToolTip(token_line(counts) + "\n" + period_price(counts))
            total, price, unpriced = history.month
            self.metrics["month"].setText(compact_number(total) if history.available else "—")
            issues = data["issues"]
            self.cost_month.setText(estimate_text(total, price, unpriced) if history.available else "—")
            today = data["today"]
            self.cost_today.setText(estimate_text(today["total"], today["priceUsd"], today["unpricedTokens"]))
            self.cost_chart.set_days(history.recent if history.available else ())
            self.activity.set_history(history)
            self._set_live(values, state)
            status = "部分记录读取失败" if issues else time.strftime("更新于 %H:%M")
            self._complete(request, status, fresh=True)
        except (ValueError, KeyError, TypeError, AttributeError):
            self._complete(request, "Token Meter 返回的数据无法读取")

    def _complete(self, request, status, *, fresh=False):
        if not self.pending or request != self.request_id:
            return
        self.pending = False
        self.updated = time.monotonic()
        self.timeout.stop()
        self.status.setText(status)
        if not fresh:
            self._set_live(LIVE_EMPTY, "unavailable")
        self.refresh_btn.setEnabled(True)

    def _timed_out(self):
        self.meter.stop()
        self._complete(self.request_id, "读取超时，请重试")

    def stop(self):
        self.closed = True
        self.autorefresh.stop()
        self.timeout.stop()
        self.pending = False
        self.meter.stop()
