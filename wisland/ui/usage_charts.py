"""Native Qt charts for the usage dashboard."""
from math import sqrt

from PySide6 import QtCore, QtGui, QtWidgets

from .theme import W, theme, ui_font
from .usage_history import ACTIVITY_WEEKS, ONE_DAY, compact_number, estimate_text
from .widgets import Label, painter, vbox

Qt = QtCore.Qt
Rect = QtCore.QRectF


def _month_day(day):
    return f"{day.month}月{day.day}日"


class BarMeter(QtWidgets.QWidget):
    def __init__(self, name):
        super().__init__()
        self.setFixedHeight(4)
        self.name = name
        self.remaining = None
        self.stale = False
        theme.changed.connect(self.update)

    def set_remaining(self, value, *, stale=False):
        if value == self.remaining and stale == self.stale and self.accessibleName():
            return
        self.remaining = value
        self.stale = stale
        self.setAccessibleName(f"{self.name}未知" if value is None else f"{self.name}剩余 {value:g}%")
        self.update()

    def paintEvent(self, _event):
        p = painter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.track())
        p.drawRoundedRect(Rect(self.rect()), 2, 2)
        if self.remaining:
            fill = QtGui.QColor("#91ddc7" if theme.dark else "#23785f")
            if self.stale:
                fill.setAlphaF(0.55)
            p.setBrush(fill)
            p.drawRoundedRect(Rect(0, 0, self.width() * self.remaining / 100, self.height()), 2, 2)


class ChartHoverCard(QtWidgets.QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        for attr in (Qt.WidgetAttribute.WA_TranslucentBackground, Qt.WidgetAttribute.WA_ShowWithoutActivating,
                     Qt.WidgetAttribute.WA_TransparentForMouseEvents):
            self.setAttribute(attr)
        self.date_label = Label("", 12, W.Medium, level=2)
        self.value_label = Label("", 13, W.DemiBold, num=True)
        self.setLayout(vbox(self.date_label, self.value_label, spacing=2, margins=(11, 7, 11, 8)))
        theme.changed.connect(self.update)

    def show_at(self, cursor, text):
        if self.isVisible() and self.accessibleName() == text:
            return
        date_text, _, value_text = text.partition("\n")
        self.date_label.setText(date_text)
        self.value_label.setText(value_text)
        self.value_label.setVisible(bool(value_text))
        self.setAccessibleName(text)
        self.resize(self.layout().sizeHint())

        screen = QtGui.QGuiApplication.screenAt(cursor) or self.screen()
        area = screen.availableGeometry().adjusted(4, 4, -4, -4)
        x = min(max(cursor.x() + 12, area.left()), area.right() - self.width() + 1)
        y = cursor.y() + 17
        if y + self.height() > area.bottom() + 1:
            y = cursor.y() - self.height() - 9
        self.move(x, max(area.top(), y))
        self.show()

    def paintEvent(self, _event):
        p = painter(self)
        p.setPen(QtGui.QPen(theme.text(0.16 if theme.dark else 0.14), 1))
        p.setBrush(QtGui.QColor("#282A30" if theme.dark else "#F9FAFD"))
        p.drawRoundedRect(Rect(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), 13, 13)


class UsageChart(QtWidgets.QWidget):
    def __init__(self, height, name):
        super().__init__()
        self.setFixedHeight(height)
        self.setAccessibleName(name)
        self.hover_card = ChartHoverCard(self)
        self.setMouseTracking(True)
        theme.changed.connect(self.update)

    def event(self, event):
        if event.type() == QtCore.QEvent.Type.ToolTip:
            if not self._update_hover_card(event.pos(), event.globalPos()):
                event.ignore()
            return True
        return super().event(event)

    def _update_hover_card(self, pos, global_pos):
        tip = self.tooltip_at(pos)
        if tip:
            self.hover_card.show_at(global_pos, tip)
        else:
            self.hover_card.hide()
        return bool(tip)

    def _refresh_hover_card(self):
        if self.hover_card.isVisible():
            cursor = QtGui.QCursor.pos()
            self._update_hover_card(self.mapFromGlobal(cursor), cursor)

    def mouseMoveEvent(self, event):
        if self.hover_card.isVisible():
            self._update_hover_card(event.position().toPoint(), event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        self.hover_card.hide()
        super().mousePressEvent(event)

    def leaveEvent(self, event):
        self.hover_card.hide()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self.hover_card.hide()
        super().hideEvent(event)

    def empty(self, p):
        p.setFont(ui_font(12))
        p.setPen(theme.text2())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无按日记录")


class CostChart(UsageChart):
    def __init__(self):
        super().__init__(65, "近 30 天每日 API 成本估算")
        self.days = ()

    def tooltip_at(self, pos):
        if not self.days or not self.rect().contains(pos):
            return None
        day = self.days[pos.x() * len(self.days) // self.width()]
        return f"{_month_day(day.date)}\n{estimate_text(day.total, day.price, day.unpriced)}"

    def set_days(self, days):
        if days != self.days:
            self.days = days
            self._refresh_hover_card()
            self.update()

    def paintEvent(self, _event):
        p = painter(self)
        if not self.days:
            self.empty(p)
            return
        step = self.width() / len(self.days)
        maximum = max((day.price for day in self.days), default=0) or 1
        bottom = self.height() - 5
        p.setPen(Qt.PenStyle.NoPen)
        for index, day in enumerate(self.days):
            height = max(2, day.price / maximum * (bottom - 4))
            p.setBrush(theme.down() if index == len(self.days) - 1 and day.price else
                       theme.text(0.30 + 0.54 * day.price / maximum if day.price else 0.16))
            p.drawRoundedRect(Rect(index * step + 1.5, bottom - height, step - 3, height), 2, 2)


class ActivityChart(UsageChart):
    GRID_TOP = 2
    ROW_HEIGHT = 12
    PLOT_TOP = 8
    PLOT_BOTTOM = 86

    def __init__(self):
        super().__init__(109, "Token 活动 · 每天")
        self.mode = "daily"
        self.series = (), (), ()
        self.axis_font = ui_font(10, num=True)

    def set_history(self, history):
        series = ((history.calendar, history.weekly, history.cumulative) if history.available else ((), (), ()))
        if series != self.series:
            self.series = series
            self._refresh_hover_card()
            self.update()

    def set_mode(self, mode):
        self.hover_card.hide()
        self.mode = mode
        caption = {"daily": "每天", "weekly": "每周", "cumulative": "累计"}[mode]
        self.setAccessibleName(f"Token 活动 · {caption}")
        self.update()

    def tooltip_at(self, pos):
        calendar, weekly, cumulative = self.series
        if not calendar or not self.rect().contains(pos):
            return None
        left, _ = self._cumulative_axis() if self.mode == "cumulative" else (0, ())
        if pos.x() < left:
            return None
        column = (pos.x() - left) * ACTIVITY_WEEKS // (self.width() - left)
        if self.mode == "daily":
            row = (pos.y() - self.GRID_TOP) // self.ROW_HEIGHT
            index = column * 7 + row
            if 0 <= row < 7 and index < len(calendar):
                day = calendar[index]
                return f"{_month_day(day.date)}\n{compact_number(day.total)} Tokens"
            return None
        if pos.y() > self.PLOT_BOTTOM + 3 or column >= len(weekly):
            return None
        week = weekly[column]
        end = min(week.date + 6 * ONE_DAY, calendar[-1].date)
        if self.mode == "weekly":
            return f"{_month_day(week.date)} 至 {_month_day(end)}\n{compact_number(week.total)} Tokens"
        return f"截至 {_month_day(end)}\n{compact_number(cumulative[column].total)} Tokens"

    def _cumulative_axis(self):
        rows = self.series[2]
        total = rows[-1].total if rows else 0
        ticks = (0,)
        if total:
            target = (total + 3) // 4
            order = 10 ** (len(str(target)) - 1)
            spacing = next(order * factor for factor in (1, 2, 5, 10) if order * factor >= target)
            upper = ((total + spacing - 1) // spacing) * spacing
            ticks = tuple(range(0, upper + 1, spacing))
        metrics = QtGui.QFontMetrics(self.axis_font)
        label_width = max(metrics.horizontalAdvance(compact_number(tick)) for tick in ticks)
        return min(label_width + 9, max(0, self.width() - 1)), ticks

    def paintEvent(self, _event):
        p = painter(self)
        calendar, weekly, cumulative = self.series
        if not calendar:
            self.empty(p)
            return
        left, ticks = self._cumulative_axis() if self.mode == "cumulative" else (0, ())
        step = (self.width() - left) / ACTIVITY_WEEKS
        p.setPen(Qt.PenStyle.NoPen)
        if self.mode == "daily":
            self._draw_daily(p, calendar, step)
        elif self.mode == "weekly":
            self._draw_weekly(p, weekly, step)
        else:
            self._draw_cumulative(p, cumulative, left, step, ticks)
        p.setFont(self.axis_font)
        p.setPen(theme.text2())
        previous_month = None
        last_label = -28.0
        for index, week in enumerate(weekly):
            month = min(week.date + 6 * ONE_DAY, calendar[-1].date).month
            if month != previous_month:
                x = min(left + index * step + 1, self.width() - 27)
                if x >= last_label + 27:
                    p.drawText(Rect(x, 93, 27, 16), Qt.AlignmentFlag.AlignVCenter, f"{month}月")
                    last_label = x
            previous_month = month

    def _draw_daily(self, p, calendar, step):
        row_height = self.ROW_HEIGHT
        maximum = max(day.total for day in calendar) or 1
        for index, day in enumerate(calendar):
            strength = 0.24 + 0.69 * sqrt(day.total / maximum) if day.total else 0.11
            p.setBrush(theme.text(strength))
            x, y = index // 7 * step, index % 7 * row_height + self.GRID_TOP
            p.drawRoundedRect(Rect(x + 1, y + 1, step - 2, row_height - 2), 3, 3)

    def _draw_weekly(self, p, rows, step):
        maximum = max(day.total for day in rows) or 1
        bottom, plot_height = self.PLOT_BOTTOM, self.PLOT_BOTTOM - 5
        for index, week in enumerate(rows):
            x = index * step
            y = bottom - week.total / maximum * plot_height
            p.setBrush(theme.down() if index == len(rows) - 1 and week.total else
                       theme.text(0.62 if week.total else 0.12))
            p.drawRoundedRect(Rect(x + 1, min(y, bottom - 2), step - 2, max(2, bottom - y)), 2, 2)

    def _draw_cumulative(self, p, rows, left, step, ticks):
        bottom = self.PLOT_BOTTOM
        pixels_per_token = (bottom - self.PLOT_TOP) / (ticks[-1] or 1)
        p.setFont(self.axis_font)
        right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for tick in ticks:
            y = bottom - tick * pixels_per_token
            p.setPen(theme.text(0.14))
            p.drawLine(QtCore.QLineF(left, y, self.width() - 1, y))
            p.setPen(theme.text2())
            p.drawText(Rect(0, y - 7, left - 5, 14), right_align, compact_number(tick))

        points = [QtCore.QPointF(left + (index + 0.5) * step, bottom - week.total * pixels_per_token)
                  for index, week in enumerate(rows)]
        color = theme.down()
        area = QtGui.QPolygonF([*points, QtCore.QPointF(points[-1].x(), bottom),
                                QtCore.QPointF(points[0].x(), bottom)])
        gradient = QtGui.QLinearGradient(0, self.PLOT_TOP, 0, bottom)
        gradient.setColorAt(0, color)
        gradient.setColorAt(1, QtGui.QColor(color.red(), color.green(), color.blue(), 18))
        p.setPen(Qt.PenStyle.NoPen)
        p.setOpacity(0.28)
        p.setBrush(gradient)
        p.drawPolygon(area)
        p.setOpacity(1)
        p.setPen(QtGui.QPen(color, 1.7))
        p.drawPolyline(QtGui.QPolygonF(points))
