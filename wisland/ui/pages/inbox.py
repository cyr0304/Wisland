"""Inbox table and local mailbox authorization settings."""
from __future__ import annotations

from html import escape
from pathlib import Path
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...services.gmail_auth import desktop_client
from ...services.inbox_client import PROVIDER_NAMES, WEB_INBOX, webmail_url
from ..theme import G, theme, ui_font
from ..widgets import IconButton, Label, PillButton, hbox, vbox

GOOGLE_CLIENTS = "https://console.cloud.google.com/auth/clients"
GOOGLE_PASSWORDS = "https://myaccount.google.com/apppasswords"
QT = QtCore.Qt


class InboxPanel(QtWidgets.QWidget):
    def __init__(self, inbox, parent=None):
        super().__init__(parent)
        self.inbox = inbox
        self.status = Label("", 11, level=2)
        self.notice = Label("", 12, level=2, align=QT.AlignmentFlag.AlignCenter)
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels(["邮箱", "发件人", "主题", "收件时间"])
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setAlternatingRowColors(True)
        self.table.setFont(ui_font(12))
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setIndentation(0)
        head = self.table.header()
        head.setStretchLastSection(False)
        head.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        head.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for col, width in ((0, 76), (1, 145), (3, 110)):
            self.table.setColumnWidth(col, width)
        self.table.itemClicked.connect(lambda item, _: self._open_item(item))
        for key in (QT.Key.Key_Return, QT.Key.Key_Enter):
            shortcut = QtGui.QShortcut(key, self.table, context=QT.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda: self._open_item(self.table.currentItem()))
        self.setLayout(vbox((self.table, 1), (self.notice, 1), self.status, spacing=5))
        theme.changed.connect(self._style)
        inbox.updated.connect(self.refresh)
        self._style()
        self.refresh()

    @staticmethod
    def open_webmail(url):
        return bool(url and QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)))

    def _open_item(self, item):
        if item is not None:
            self.open_webmail(item.data(0, QT.ItemDataRole.UserRole))

    def _style(self):
        self.table.setStyleSheet(
            f"QTreeWidget{{background:transparent;alternate-background-color:{theme.qss_color(theme.card())};"
            f"color:{theme.qss_color(theme.text())};border:none;outline:0}}"
            f"QTreeWidget::item{{padding:4px}}"
            f"QTreeWidget::item:selected{{background:{theme.qss_color(theme.hover())}}}"
            f"QHeaderView,QHeaderView::section{{background:{theme.qss_color(theme.card())};"
            f"color:{theme.qss_color(theme.text2())};padding:4px;border:none}}")

    def refresh(self):
        rows = self.inbox.items()
        current = self.table.currentItem()
        selected = current.data(1, QT.ItemDataRole.UserRole) if current else None
        previous_y = self.table.verticalScrollBar().value()
        self.table.setUpdatesEnabled(False)
        self.table.clear()
        for row in rows:
            date = time.strftime("%m-%d %H:%M", time.localtime(row.received)) if row.received else "—"
            item = QtWidgets.QTreeWidgetItem([PROVIDER_NAMES[row.provider], row.sender, row.subject, date])
            item.setData(0, QT.ItemDataRole.UserRole,
                         webmail_url(row.provider, self.inbox.account(row.provider), row.web_message_id))
            item.setData(1, QT.ItemDataRole.UserRole, f"{row.provider}:{row.key}")
            item.setToolTip(0, "在默认浏览器中打开")
            item.setToolTip(2, f"<qt>{escape(row.subject)}</qt>")
            item.setToolTip(1, f"<qt>{escape(row.sender)}</qt>")
            if row.unread:
                font = self.table.font()
                font.setBold(True)
                item.setFont(2, font)
            self.table.addTopLevelItem(item)
            if item.data(1, QT.ItemDataRole.UserRole) == selected:
                self.table.setCurrentItem(item)
        self.table.verticalScrollBar().setValue(previous_y)
        self.table.setUpdatesEnabled(True)
        self.table.setVisible(bool(rows))
        self.notice.setVisible(not rows)
        self.notice.setText("暂无邮件" if self.inbox.has_account() else "在邮箱设置中连接 QQ 邮箱或 Gmail")
        self.status.setText("  ·  ".join(f"{name} {self.inbox.status(provider)}" for provider, name in PROVIDER_NAMES.items()))


class InboxSettings(QtWidgets.QDialog):
    def __init__(self, inbox):
        super().__init__()
        self.inbox = inbox
        self.setWindowTitle("Wisland 邮箱设置")
        self.setMinimumWidth(565)
        self.forms = {}
        self.oauth = QtWidgets.QPushButton("用 Google 登录（导入桌面 OAuth JSON）")
        self.oauth.clicked.connect(self._choose_google_client)
        root = QtWidgets.QVBoxLayout(self)
        root.addWidget(QtWidgets.QLabel("收件箱只显示发件人、主题和收件时间。"))
        for provider, name in PROVIDER_NAMES.items():
            group = QtWidgets.QGroupBox(name)
            form = QtWidgets.QFormLayout(group)
            info = QtWidgets.QLabel()
            info.setTextFormat(QT.TextFormat.PlainText)
            info.setWordWrap(True)
            form.addRow(info)
            if provider == "gmail":
                form.addRow(self.oauth, self._link("Google Cloud 客户端", GOOGLE_CLIENTS))
            user = QtWidgets.QLineEdit()
            user.setAccessibleName(f"{name}地址")
            user.setPlaceholderText("完整邮箱地址")
            secret = QtWidgets.QLineEdit()
            secret.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
            secret_label = "IMAP 授权码" if provider == "qq" else "应用专用密码"
            secret.setAccessibleName(secret_label)
            secret.setPlaceholderText(secret_label)
            form.addRow("邮箱地址", user)
            form.addRow(secret_label, secret)
            connect = QtWidgets.QPushButton("用授权码连接" if provider == "qq" else "用应用专用密码连接")
            connect.clicked.connect(lambda _, p=provider: self._password(p))
            secret.returnPressed.connect(lambda p=provider: self._password(p))
            cancel = QtWidgets.QPushButton("取消连接")
            cancel.clicked.connect(lambda _, p=provider: self.inbox.cancel_connection(p))
            remove = QtWidgets.QPushButton("断开连接")
            remove.clicked.connect(lambda _, p=provider: self.inbox.disconnect(p))
            help_link = (self._link("打开 QQ 邮箱", WEB_INBOX["qq"]) if provider == "qq" else
                         self._link("Google 应用专用密码", GOOGLE_PASSWORDS))
            form.addRow(hbox(connect, cancel, remove, None, help_link, spacing=6))
            self.forms[provider] = user, secret, connect, cancel, remove, info
            root.addWidget(group)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        root.addWidget(buttons)
        inbox.updated.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _link(text, url):
        button = QtWidgets.QPushButton(text)
        button.setFlat(True)
        button.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)))
        return button

    def _password(self, provider):
        user, secret, *_ = self.forms[provider]
        self.inbox.connect_password(provider, user.text(), secret.text())
        secret.clear()

    def _choose_google_client(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "导入 Google 桌面 OAuth 客户端", "", "JSON (*.json)")
        if not path:
            return
        try:
            client_id, client_secret = desktop_client(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            self.forms["gmail"][-1].setText("请选择可读取的 Google 桌面应用 OAuth 客户端 JSON。")
            return
        self.inbox.connect_google(client_id, client_secret)

    def _refresh(self):
        for provider, (user, secret, connect, cancel, remove, info) in self.forms.items():
            address = self.inbox.account(provider)
            busy = self.inbox.connecting(provider)
            info.setText(f"{address} · {self.inbox.status(provider)}" if address else self.inbox.status(provider))
            if address and not user.text():
                user.setText(address)
            user.setEnabled(not busy)
            secret.setEnabled(not busy)
            connect.setEnabled(not busy)
            cancel.setVisible(busy)
            remove.setEnabled(bool(address) and not busy)
        self.oauth.setEnabled(not self.inbox.connecting("gmail"))


def inbox_controls(inbox, settings):
    refresh = IconButton(G.REFRESH, 26, 12, "刷新收件箱")
    refresh.clicked.connect(inbox.refresh)
    configure = PillButton("邮箱设置", height=26)
    configure.clicked.connect(settings)
    return refresh, configure
