"""Wisland 的中英互译页。"""
from __future__ import annotations

import httpx
from PySide6 import QtGui

from ...core.bg import run_bg
from ...services.bilingual import offline_available, translate
from ..theme import G
from ..widgets import Label, PillButton, Segmented, TextEdit, hbox, vbox
from .base import Page


class TranslatePage(Page):
    key, glyph, title, height = "trans", G.TRANSLATE, "翻译", 340

    def __init__(self, ctx):
        super().__init__(ctx)
        self.direction = Segmented(["中 → 英", "英 → 中"])
        self.direction.changed.connect(self._input_changed)
        self.source = TextEdit("输入中文", px=13)
        self.source.focus_wanted.connect(self.want_focus)
        self.source.submit.connect(self.submit)
        self.source.textChanged.connect(self._input_changed)
        self.result = TextEdit("译文", px=13)
        self.result.setReadOnly(True)
        self.result.focus_wanted.connect(self.want_focus)
        self.status = Label(self._provider_name(), 11, level=3)
        self.go = PillButton("翻译", primary=True)
        self.go.clicked.connect(self.submit)
        self.copy = PillButton("复制译文")
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self._copy)
        self.request_id = 0
        self.setLayout(vbox(hbox(self.direction, None, self.go), (self.source, 1), (self.result, 1),
                            hbox(self.status, None, self.copy), spacing=8))

    def _source_language(self):
        return "en" if self.direction.index else "zh-CN"

    def _provider_name(self):
        return "本机离线翻译" if offline_available(self._source_language()) else "由 Google 翻译提供"

    def _input_changed(self, *_):
        self.request_id += 1
        self.source.setPlaceholderText("输入英文" if self.direction.index else "输入中文")
        self.status.setText(self._provider_name() if self.go.isEnabled() else "等待上一条请求结束…")
        self.result.clear()
        self.copy.setEnabled(False)

    def submit(self):
        if not self.go.isEnabled():
            return
        self.request_id += 1
        request = self.request_id
        self.go.setEnabled(False)
        self.copy.setEnabled(False)
        self.result.clear()
        self.status.setText("正在翻译…")
        run_bg(translate, self.source.toPlainText(), self._source_language(),
               on_done=lambda value: self._finish(request, value),
               on_error=lambda exc: self._finish(request, error=exc))

    def _finish(self, request, value="", error=None):
        self.go.setEnabled(True)
        if request != self.request_id:
            self.status.setText(self._provider_name())
            return
        if error:
            if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429:
                self.status.setText("Google 翻译限流，请稍后重试")
            elif isinstance(error, httpx.HTTPError):
                self.status.setText("翻译请求失败，请检查网络后重试")
            else:
                self.status.setText(str(error))
            return
        self.result.setPlainText(value)
        self.status.setText(self._provider_name())
        self.copy.setEnabled(True)

    def _copy(self):
        QtGui.QGuiApplication.clipboard().setText(self.result.toPlainText())
        self.status.setText("已复制译文")
