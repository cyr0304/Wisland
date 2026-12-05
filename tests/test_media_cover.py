"""Exercise the home cover click and resolve media windows by source."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtTest, QtWidgets

from wisland.core.config import cfg
from wisland.services import system
from wisland.services.system import WindowService
from wisland.ui.pages.home import MediaCard


class MediaCoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_cover_opens_the_current_source_only_inside_the_image(self):
        ctx = SimpleNamespace(media=Mock(), windows=Mock())
        ctx.windows.open_media_app.return_value = True
        card = MediaCard(ctx)
        self.addCleanup(card.close)
        card.resize(200, 156)
        card.show()
        self.app.processEvents()

        def click(x):
            QtTest.QTest.mouseClick(card.cover, QtCore.Qt.MouseButton.LeftButton, pos=QtCore.QPoint(x, 30))

        center = card.cover.width() // 2
        card.set_media({"is_audio": True, "title": "歌曲", "app_id": "kugou", "app_name": "酷狗音乐"})
        click(8)
        ctx.windows.open_media_app.assert_not_called()
        click(center)
        ctx.windows.open_media_app.assert_called_once_with("kugou", "酷狗音乐")

        card.set_media({"is_audio": True, "title": "另一首歌", "app_id": "cloudmusic.exe", "app_name": "网易云音乐"})
        click(center)
        ctx.windows.open_media_app.assert_called_with("cloudmusic.exe", "网易云音乐")
        card.set_media({})
        click(center)
        self.assertEqual(ctx.windows.open_media_app.call_count, 2)

    def test_running_window_and_configured_fallback_match_the_media_app(self):
        windows = WindowService()
        with patch.object(windows, "find_hidden_main_window", return_value=None), patch.object(
            windows, "restore_running", return_value=True
        ) as restore, patch(
            "wisland.services.system.launch"
        ) as launch:
            self.assertTrue(windows.open_media_app("kugou", "酷狗音乐"))
            restore.assert_called_once_with("kugou.exe")
            launch.assert_not_called()

        launcher = [
            {"path": "C:/Apps/Unrelated.exe"},
            {"path": "C:/Apps/CloudMusic.exe", "args": ["music"]},
        ]
        with patch.dict(cfg.data, launcher=launcher), patch.object(
            windows, "restore_running", return_value=False
        ), patch.object(windows, "find_hidden_main_window", return_value=None), patch(
            "wisland.services.system.launch", return_value=True
        ) as launch:
            self.assertFalse(windows.open_media_app("unknown_player", "未知播放器"))
            launch.assert_not_called()
            self.assertTrue(windows.open_media_app("cloudmusic.exe", "网易云音乐"))
            launch.assert_called_once_with("C:/Apps/CloudMusic.exe", ["music"])

    def test_hidden_kugou_uses_the_player_window_even_when_the_title_is_the_song(self):
        windows = WindowService()
        # 酷狗的桌面小窗和主窗口可以共用同一窗口类。
        player, widget, other_process = 13, 11, 12
        handles = (widget, other_process, player)
        iconic = False

        def enum_windows(callback, _param):
            for hwnd in handles:
                callback(hwnd, 0)
            return True

        def bounds(hwnd, rect):
            # Windows 可以给最小化窗口返回一个很小的图标矩形。
            width, height = (160, 28) if iconic and hwnd == player else (1400, 808)
            rect._obj.right = width
            rect._obj.bottom = height
            return True

        native = SimpleNamespace(
            EnumWindows=enum_windows,
            GetWindow=lambda *_: 0,
            GetWindowRect=bounds,
            GetWindowLongPtrW=lambda hwnd, _: 0x00040000 if hwnd != widget else 0,
            IsIconic=lambda hwnd: iconic and hwnd == player,
        )
        with patch.object(windows, "restore_running", return_value=False), patch.object(
            windows, "show_hidden", return_value=True
        ) as show, patch.object(windows, "_exe_for", side_effect=lambda pid: (
            "other.exe" if pid == other_process else "KuGou.exe"
        )), patch.object(system, "_u32", native), patch.object(
            system, "_pid", side_effect=lambda hwnd: hwnd
        ), patch.object(system, "_class", return_value="kugou_ui"), patch.object(
            system, "_title", return_value="正在播放的歌曲 · 歌手"
        ), patch.dict(cfg.data, launcher=[]):
            for iconic in (False, True):
                with self.subTest(minimized=iconic):
                    self.assertTrue(windows.open_media_app("kugou", "酷狗音乐"))
                    show.assert_called_once_with(player)
                    show.reset_mock()

    def test_activation_reports_failure_if_another_window_keeps_the_foreground(self):
        hwnd, other = 13, 15
        native = Mock()
        native.IsWindow.return_value = True
        native.IsIconic.return_value = False
        native.SetForegroundWindow.return_value = True
        native.GetForegroundWindow.return_value = other
        native.GetAncestor.return_value = other
        native.GetWindowThreadProcessId.return_value = 1
        with patch.object(system, "_u32", native), patch.object(
            system._k32, "GetCurrentThreadId", return_value=1
        ):
            self.assertFalse(WindowService().activate(hwnd))

    def test_activation_waits_for_the_target_to_receive_foreground(self):
        hwnd, other = 13, 15
        native = Mock()
        native.IsWindow.return_value = True
        native.IsIconic.return_value = False
        native.SetForegroundWindow.return_value = True
        native.GetForegroundWindow.return_value = other

        def process_pending_messages(*_):
            native.GetForegroundWindow.return_value = hwnd
            return 1

        native.SendMessageTimeoutW.side_effect = process_pending_messages
        with patch.object(system, "_u32", native):
            self.assertTrue(WindowService().activate(hwnd))
        native.AttachThreadInput.assert_not_called()
