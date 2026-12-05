"""主页和用量页共用的 Codex 实时栏。"""
from PySide6 import QtGui, QtWidgets

from .theme import W, theme
from .widgets import Card, Label, hbox

LIVE_CAPTIONS = ("30秒输出", "今日", "缓存", "API")
LIVE_EMPTY = ("—",) * len(LIVE_CAPTIONS)
API_ESTIMATE_TIP = "按 CodexTokenMeter 内置 API 价目估算，* 表示部分 Token 暂无价目"


class LiveUsageBar(Card):
    def __init__(self):
        super().__init__(radius=11)
        self.setFixedHeight(36)
        self.dot = Label("●", 8)
        self.state = "unavailable"
        self.labels = [Label("—", 12, W.DemiBold, num=True) for _ in LIVE_CAPTIONS]
        self.labels[0].setToolTip("近 30 秒本机日志记录的平均输出速度")
        self.labels[2].setToolTip("今日缓存读取 Token ÷ 今日输入 Token")
        self.labels[3].setToolTip(API_ESTIMATE_TIP)
        brand = QtWidgets.QWidget()
        brand.setLayout(hbox(self.dot, Label("Codex", 12, W.DemiBold), None, spacing=3))
        sections = [brand]
        self.dividers = []
        for caption, value in zip(LIVE_CAPTIONS, self.labels):
            divider = QtWidgets.QWidget()
            divider.setFixedSize(1, 16)
            self.dividers.append(divider)
            group = QtWidgets.QWidget()
            group.setLayout(hbox(Label(caption, 12, level=2), value, None, spacing=4))
            sections.extend((divider, group))
        self.setLayout(hbox(*sections, spacing=8, margins=(12, 0, 10, 0)))
        theme.changed.connect(self._style)
        self._style()
        self.set_values(LIVE_EMPTY, "unavailable")

    def _style(self):
        for divider in self.dividers:
            divider.setStyleSheet(f"background:{theme.qss_color(theme.text(0.16))}")
        self.labels[0].set_color(QtGui.QColor("#a6c3f2" if theme.dark else "#2457a7"))
        self.labels[3].set_color(QtGui.QColor("#a9dabb" if theme.dark else "#197043"))
        self._style_dot()

    def _style_dot(self):
        colors = {"active": self.labels[3].color, "idle": self.labels[0].color, "unavailable": theme.text3()}
        self.dot.set_color(colors[self.state])

    def set_values(self, values, state):
        for caption, label, value in zip(LIVE_CAPTIONS, self.labels, values):
            label.setText(value)
            label.setAccessibleName(f"{caption} {value}")
        if self.state != state:
            self.state = state
            self._style_dot()
