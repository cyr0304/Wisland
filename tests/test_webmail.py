import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

from wisland.core.config import cfg
from wisland.services.inbox import InboxService
from wisland.services.inbox_client import InboxItem, fetch_gmail, fetch_imap
from wisland.services.notify import NotifyService
from wisland.ui.island import Island
from wisland.ui.pages.base import Page
from wisland.ui.pages.home import MessagesPage
from wisland.ui.pages.inbox import InboxPanel


class WebmailTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        self.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        accounts = {
            "gmail": {"user": "test+secondary@example.com", "password": "fixture-secret", "method": "imap"},
            "qq": {"user": "123456@qq.com", "password": "another-secret", "method": "imap"},
        }
        with patch("wisland.services.inbox.load_accounts", return_value=accounts):
            self.inbox = InboxService()

    def test_inbox_row_opens_account_specific_gmail_from_a_single_left_click(self):
        row = InboxItem("18f3445d6e789abc", "gmail", "https://fake.example/", "javascript:danger", 1, True)
        self.inbox._rows["gmail"] = [row]
        panel = InboxPanel(self.inbox)
        self.addCleanup(panel.close)
        panel.resize(620, 300)
        panel.show()
        self.app.processEvents()
        rect = panel.table.visualItemRect(panel.table.topLevelItem(0))
        with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as opened:
            QtTest.QTest.mouseClick(panel.table.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=rect.center())
        opened.assert_called_once()
        url = urlsplit(opened.call_args.args[0].toString())
        self.assertEqual((url.scheme, url.netloc), ("https", "mail.google.com"))
        self.assertEqual(parse_qs(url.query), {"authuser": ["test+secondary@example.com"]})

    def test_enter_on_selected_inbox_row_opens_webmail(self):
        self.inbox._rows["qq"] = [InboxItem("7:19", "qq", "From", "Subject", 1, True)]
        panel = InboxPanel(self.inbox)
        self.addCleanup(panel.close)
        panel.resize(620, 300)
        panel.show()
        panel.table.setFocus()
        panel.table.setCurrentItem(panel.table.topLevelItem(0))
        self.app.processEvents()
        with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as opened:
            QtTest.QTest.keyClick(panel.table, QtCore.Qt.Key.Key_Return)
        opened.assert_called_once()
        self.assertEqual(opened.call_args.args[0].toString(), "https://mail.qq.com/")

    def test_gmail_id_opens_message_and_ignores_untrusted_payload_fields(self):
        notice = {"kind": "mail", "source": "inbox", "provider": "gmail",
                  "account": "test+secondary@example.com", "message_id": "18f3445d6e789abc",
                  "url": "https://fake.example/"}
        self.assertEqual(self.inbox.notice_url(notice),
                         "https://mail.google.com/mail/u/?authuser=test%2Bsecondary%40example.com#all/18f3445d6e789abc")
        notice["message_id"] = "https://fake.example/"
        self.assertEqual(self.inbox.notice_url(notice),
                         "https://mail.google.com/mail/u/?authuser=test%2Bsecondary%40example.com#inbox")

    def test_qq_and_unknown_alerts_never_open_an_email_url(self):
        self.assertEqual(self.inbox.notice_url({"kind": "mail", "source": "imap", "provider": "qq",
                                                "url": "https://fake.example/"}), "https://mail.qq.com/")
        self.assertIsNone(self.inbox.notice_url({"kind": "mail", "source": "imap", "provider": "https://fake.example/"}))
        self.assertIsNone(self.inbox.notice_url({"kind": "mail", "source": "toast"}))

    def test_gmail_imap_fetch_uses_extension_id_without_changing_seen_state(self):
        header = b"From: sender@example.com\r\nSubject: New\r\n\r\n"
        server = MagicMock()
        server.capabilities = ("IMAP4REV1", "X-GM-EXT-1")
        server.select.return_value = ("OK", [b"1"])
        server.response.return_value = ("UIDVALIDITY", [b"5"])
        server.fetch.return_value = ("OK", [
            (b'1 (UID 9 X-GM-MSGID 1278455344230334865 FLAGS () INTERNALDATE "01-Jan-2026 10:00:00 +0000" BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {49}',
             header), b")"])
        with patch("wisland.services.inbox_client._open_mailbox", return_value=server):
            row = fetch_imap("gmail", "fixture@gmail.com", "fixture-password")[0]
        self.assertEqual(row.web_message_id, "11bdfc5cae0c8191")
        self.assertIn("X-GM-MSGID", server.fetch.call_args.args[1])
        self.assertIn("BODY.PEEK", server.fetch.call_args.args[1])
        server.select.assert_called_once_with("INBOX", readonly=True)

    def test_gmail_api_message_id_can_be_used_as_a_web_message_id(self):
        message_id = "18f3445d6e789abc"

        def respond(request):
            if request.url.path.endswith("/messages"):
                return httpx.Response(200, json={"messages": [{"id": message_id}]})
            return httpx.Response(200, json={"id": message_id, "internalDate": "1000", "payload": {"headers": []}})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            row = fetch_gmail(client, "fixture-secret")[0]
        self.assertEqual(row.web_message_id, message_id)

    def test_single_new_message_has_its_own_destination_but_batch_uses_inbox(self):
        old = InboxItem("old", "gmail", "Sender", "Old", 1, True)
        row = InboxItem("new", "gmail", "Sender", "New", 2, True, "18f3445d6e789abc")
        second = InboxItem("newer", "gmail", "Sender", "Newer", 3, True, "18f3445d6e789abd")
        for messages, fragment, count in (([row], "all/18f3445d6e789abc", 1), ([row, second], "inbox", 2)):
            with self.subTest(count=count):
                self.inbox._rows["gmail"] = [old]
                cancel = threading.Event()
                self.inbox._jobs["gmail"] = ("refresh", cancel)
                signal = QtTest.QSignalSpy(self.inbox.received_notice)
                self.inbox._done("gmail", "refresh", cancel, ({"user": "test+secondary@example.com"}, [old, *messages], None))
                self.assertEqual(signal.count(), 1)
                notice, amount = signal.at(0)
                self.assertEqual(amount, count)
                self.assertEqual(urlsplit(self.inbox.notice_url(notice)).fragment, fragment)
                self.assertNotIn("subject", notice)
                self.assertNotIn("sender", notice)

    def test_messages_starts_on_notifications_with_an_account(self):
        with patch.object(self.inbox, "refresh_if_due") as refresh:
            page = MessagesPage(SimpleNamespace(inbox=self.inbox, notify=NotifyService()))
            self.addCleanup(page.close)
            page.on_show()
            self.assertTrue(self.inbox.has_account())
            self.assertEqual(page.stack.currentIndex(), 0)
            refresh.assert_not_called()

    def test_messages_reopens_on_notifications_after_visiting_inbox(self):
        with patch.object(self.inbox, "refresh_if_due"):
            page = MessagesPage(SimpleNamespace(inbox=self.inbox, notify=NotifyService()))
            self.addCleanup(page.close)
            page.on_show()
            page._open("mail")
            self.assertEqual(page.stack.currentIndex(), 1)
            page.on_hide()
            page.on_show()
            self.assertEqual(page.stack.currentIndex(), 0)

    def test_mail_alert_can_show_inbox_while_opening_messages(self):
        with patch.object(self.inbox, "refresh_if_due"):
            page = MessagesPage(SimpleNamespace(inbox=self.inbox, notify=NotifyService()))
            self.addCleanup(page.close)
            page.on_show()
            page.on_hide()
            self.assertFalse(page.open_mail_notice({"kind": "mail", "source": "toast"}))
            page.on_show()
            self.assertEqual(page.stack.currentIndex(), 1)

    def test_notification_history_click_opens_qq_and_unknown_mail_opens_local_inbox(self):
        notify = NotifyService()
        page = MessagesPage(SimpleNamespace(inbox=self.inbox, notify=notify))
        self.addCleanup(page.close)
        page.resize(650, 345)
        page._select_view(0)
        page.show()
        notify._emit({"kind": "mail", "source": "inbox", "provider": "qq", "name": "QQ", "time": 1.0}, 2)
        notify._emit({"kind": "mail", "source": "toast", "name": "Email", "time": 2.0})
        page.refresh()
        self.app.processEvents()
        with patch("PySide6.QtGui.QDesktopServices.openUrl", return_value=True) as opened:
            QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(60, 45))
            opened.assert_called_once()
            self.assertEqual(opened.call_args.args[0].toString(), "https://mail.qq.com/")
            self.assertEqual(page.stack.currentIndex(), 0)
            self.assertEqual(notify.counts["mail"], 1)
            self.assertEqual(len(notify.history), 2)
            QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(60, 15))
            self.assertEqual(opened.call_count, 1)
        self.assertEqual(page.stack.currentIndex(), 1)
        self.assertEqual(notify.counts["mail"], 0)

    def test_clicking_a_notification_row_marks_only_that_row_read_once(self):
        notify = NotifyService()
        page = MessagesPage(SimpleNamespace(inbox=self.inbox, notify=notify))
        self.addCleanup(page.close)
        page.resize(650, 345)
        page._select_view(0)
        page.show()
        notice = {"kind": "wechat", "source": "toast", "name": "WeChat", "time": 1.0}
        notify._emit(dict(notice))
        notify._emit(dict(notice))
        notify._emit({"kind": "qq", "source": "toast", "name": "QQ", "time": 2.0})
        page.refresh()
        self.app.processEvents()

        point = QtCore.QPoint(60, 45)
        QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.RightButton, pos=point)
        self.assertEqual(notify.counts, {"wechat": 2, "qq": 1})
        QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(notify.counts, {"wechat": 1, "qq": 1})
        self.assertEqual(len(notify.history), 3)
        QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(notify.counts, {"wechat": 1, "qq": 1})
        QtTest.QTest.mouseClick(page.hist, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(60, 75))
        self.assertEqual(notify.counts, {"wechat": 0, "qq": 1})

    def test_reading_a_copy_of_a_notification_clears_its_badge_only_once(self):
        notify = NotifyService()
        emitted = QtTest.QSignalSpy(notify.notified)
        changed = QtTest.QSignalSpy(notify.counts_changed)
        notice = {"kind": "mail", "source": "toast", "name": "Email", "time": 1.0}
        notify._emit(notice, 2)
        notify._emit(notice)
        first = emitted.at(0)[0]
        notify.mark_read(first)
        self.assertEqual(changed.at(changed.count() - 1)[0], {"mail": 1})
        updates = changed.count()
        notify.mark_read(first)
        self.assertEqual(changed.count(), updates)
        notify.clear("mail")
        self.assertEqual([row["unread_count"] for row in notify.history], [0, 0])

    def test_compact_mail_requires_press_and_release_on_the_same_alert(self):
        settings = {"edge": "top", "edge_strip": False, "expand_mode": "hover", "hover_expand_ms": 0}
        with patch.dict(cfg.data, island=settings):
            island = Island([Page()])
            self.addCleanup(island.deleteLater)
            self.addCleanup(island.timer.stop)
            island.timer.stop()
            point = island.body.center()
            keyboard = QtCore.Qt.KeyboardModifier.NoModifier
            left = QtCore.Qt.MouseButton.LeftButton
            released = QtCore.Qt.MouseButton.NoButton
            notice = {"kind": "mail", "provider": "qq"}
            island.activity({"title": "New mail", "mail_notice": notice}, 10)
            with patch.object(QtGui.QCursor, "pos", return_value=point.toPoint() + island._win_origin):
                island._poll_hover()
                island._poll_hover()
            self.assertFalse(island.expanded)
            self.assertEqual(island.cursor().shape(), QtCore.Qt.CursorShape.PointingHandCursor)
            emitted = QtTest.QSignalSpy(island.mail_activity_requested)
            for changed in (True, False):
                press = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, point, point + island._win_origin,
                                          left, left, keyboard)
                island.mousePressEvent(press)
                if changed:
                    island.activity({"title": "Another mail", "mail_notice": notice}, 10)
                release = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonRelease, point, point + island._win_origin,
                                            left, released, keyboard)
                island.mouseReleaseEvent(release)
                self.assertEqual(emitted.count(), int(not changed))
            self.assertEqual(emitted.at(0)[0], notice)
            self.assertFalse(island._click_timer.isActive())
