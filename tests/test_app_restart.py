"""Exercise the restart and quit actions with the real Qt event loop."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtTest, QtWidgets

from wisland import app as wisland_app


class AppRestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="wisland restart ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.lock = QtCore.QLockFile(str(self.root / "wisland.lock"))
        self.assertTrue(self.lock.tryLock(0))
        self.addCleanup(self.lock.unlock)
        original = self.app.quitOnLastWindowClosed()
        self.app.setQuitOnLastWindowClosed(False)
        self.addCleanup(self.app.setQuitOnLastWindowClosed, original)
        self.menu = QtWidgets.QMenu()
        self.tray = QtWidgets.QSystemTrayIcon()
        self.window = QtWidgets.QWidget()
        self.window.show()
        self.addCleanup(self.window.close)

    def _action(self, text):
        wisland_app._add_exit_actions(self.menu, self.app)
        return next(action for action in self.menu.actions() if action.text() == text)

    def test_restart_unlocks_before_launching_a_detached_replacement(self):
        marker = self.root / "started.txt"
        launcher = self.root / "run.pyw"
        launcher.write_text(
            "from pathlib import Path\n"
            "from PySide6.QtCore import QLockFile\n"
            "lock = QLockFile(str(Path.cwd() / 'wisland.lock'))\n"
            "if lock.tryLock(0):\n"
            "    lock.unlock()\n"
            "    Path('pending.txt').write_text('replacement acquired the lock', encoding='utf-8')\n"
            "    Path('pending.txt').replace('started.txt')\n",
            encoding="utf-8",
        )
        phases = []

        def save_settings():
            phases.append(self.lock.isLocked())

        self.app.aboutToQuit.connect(save_settings)
        self.addCleanup(self.app.aboutToQuit.disconnect, save_settings)
        with patch.object(wisland_app, "ROOT", self.root), patch.object(
            wisland_app, "_launch_command", return_value=(sys.executable, "-B", str(launcher))
        ):
            QtCore.QTimer.singleShot(0, self._action("重启 Wisland").trigger)
            self.assertEqual(wisland_app._run_app(self.app, self.lock, self.tray, self.window), 0)

        self.assertEqual(phases, [True])
        self.assertFalse(self.window.isVisible())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not marker.exists():
            QtTest.QTest.qWait(25)
        self.assertTrue(marker.exists())
        self.assertEqual(marker.read_text(encoding="utf-8"), "replacement acquired the lock")

    def test_quit_releases_lock_without_launching_a_replacement(self):
        with patch.object(wisland_app, "_launch_command", side_effect=AssertionError("quit must not relaunch")):
            QtCore.QTimer.singleShot(0, self._action("退出 wisland").trigger)
            self.assertEqual(wisland_app._run_app(self.app, self.lock, self.tray, self.window), 0)
        self.assertFalse(self.lock.isLocked())


if __name__ == "__main__":
    unittest.main()
