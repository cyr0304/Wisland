"""Codex quota readouts and the navigation's anchored detail panel."""
from datetime import datetime

from PySide6 import QtCore, QtGui, QtWidgets

from .theme import W, theme
from .usage_charts import BarMeter
from .widgets import Label, hbox, painter, vbox

Qt = QtCore.Qt
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class QuotaReadout(QtWidgets.QWidget):
    def __init__(self, title, *, details=False):
        super().__init__()
        self.title = title
        self.state = Label("等待读取", 11, align=RIGHT, level=2)
        self.value = Label("—", 15, W.DemiBold, align=RIGHT, num=True)
        self.value.font_.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
        self.value.setFixedWidth(58)
        self.bar = BarMeter(title)
        self.reset = Label("", 11, level=2) if details else None
        layout = vbox(hbox(Label(title, 13, W.DemiBold), None, self.state, self.value, spacing=6),
                      self.bar, spacing=4)
        if self.reset is not None:
            layout.addWidget(self.reset)
        self.setLayout(layout)

    def present(self, window, state):
        remaining = window.remaining
        if remaining is None:
            value = "—"
        elif 0 < remaining < 0.1:
            value = "<0.1%"
        elif 99.9 < remaining < 100:
            value = ">99.9%"
        else:
            value = f"{remaining:.1f}".rstrip("0").rstrip(".") + "%"
        self.value.setText(value)
        self.state.setText(state)
        self.setAccessibleName(f"{self.title}，{state} {value}")
        self.bar.set_remaining(remaining, stale=state == "上次剩余 · 已过期")
        if self.reset is not None:
            timestamp = ""
            if window.resets_at is not None:
                try:
                    timestamp = datetime.fromtimestamp(window.resets_at).strftime("%m-%d %H:%M 重置")
                except (OSError, OverflowError, ValueError):
                    pass
            self.reset.setText(timestamp)


def anchored_quota_rect(anchor, size, area, *, prefer_above):
    area = area.adjusted(6, 6, -6, -6)
    width = min(size.width(), area.width())
    height = min(size.height(), area.height())
    x = max(area.left(), min(anchor.center().x() - width // 2, area.right() - width + 1))
    above = anchor.top() - height - 6
    below = anchor.bottom() + 7
    room_above = above >= area.top()
    room_below = below + height - 1 <= area.bottom()
    if room_above and (prefer_above or not room_below):
        y = above
    else:
        y = max(area.top(), min(below, area.bottom() - height + 1))
    return QtCore.QRect(x, y, width, height)


class QuotaHover(QtWidgets.QWidget):
    """A child overlay so it uses the island's existing window and capture rules."""
    def __init__(self, parent, page):
        super().__init__(parent)
        self.page = page
        self.five_hour = QuotaReadout("5 小时额度", details=True)
        self.week = QuotaReadout("每周额度", details=True)
        heading = Label("Codex 额度", 13, W.DemiBold)
        for widget in (heading, self.five_hour, self.week):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setLayout(vbox(heading, self.five_hour, self.week, spacing=9, margins=(15, 11, 15, 12)))
        self.setFixedSize(268, self.layout().sizeHint().height())
        self._entered_at = None
        self._left_at = None
        self._refresh_timer = QtCore.QTimer(self, interval=1000, timeout=self._refresh)
        page.quota_changed.connect(self._present)
        theme.changed.connect(self.update)
        self.hide()

    def _refresh(self):
        self.page._refresh_account()
        self.page._present_quota()

    def _present(self, five_hour, week):
        self.five_hour.present(*five_hour)
        self.week.present(*week)

    def dismiss(self):
        self.hide()
        self._refresh_timer.stop()
        self._entered_at = self._left_at = None

    def track(self, anchor, cursor, area, prefer_above, *, now):
        if anchor is None:
            if self.isVisible() or self._entered_at is not None:
                self.dismiss()
            return False
        on_anchor = anchor.contains(cursor)
        if not self.isVisible():
            self._left_at = None
            if not on_anchor:
                self._entered_at = None
                return False
            if self._entered_at is None:
                self._entered_at = now
            if now - self._entered_at < 0.17:
                return False

        target = anchored_quota_rect(anchor, self.size(), area, prefer_above=prefer_above)
        parent = self.parentWidget()
        pos = parent.mapFromGlobal(target.topLeft())
        if pos != self.pos():
            self.move(pos)
        if not self.isVisible():
            self._refresh()
            self.show()
            self.raise_()
            self._refresh_timer.start()
        if on_anchor or target.contains(cursor):
            self._left_at = None
        elif self._left_at is None:
            self._left_at = now
        elif now - self._left_at >= 0.21:
            self.dismiss()
            return False
        return True

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def paintEvent(self, event):
        p = painter(self)
        rect = QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        fill = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
        rim = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if theme.dark:
            colors = ("#f3333946", "#f6252934", "#92dceaff", "#36a1b0c7")
        else:
            colors = ("#f7fcfdff", "#f2e9eff7", "#ffffffff", "#5295a5bb")
        for gradient, start, end in ((fill, *colors[:2]), (rim, *colors[2:])):
            gradient.setColorAt(0, QtGui.QColor(start))
            gradient.setColorAt(1, QtGui.QColor(end))
        p.setBrush(fill)
        p.setPen(QtGui.QPen(QtGui.QBrush(rim), 1))
        p.drawRoundedRect(rect, 16, 16)
