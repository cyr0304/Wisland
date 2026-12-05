"""实时聆听已停用。保留旧调用入口，防止历史配置重新启动它。"""
from PySide6 import QtCore

_DISABLED = "实时翻译已停用"


class LiveService(QtCore.QObject):
    status = QtCore.Signal(str)
    error = QtCore.Signal(str)
    partial = QtCore.Signal(str)
    segment = QtCore.Signal(str, str)
    live_zh = QtCore.Signal(str, str)
    final_zh = QtCore.Signal(str, str)
    level = QtCore.Signal(float)
    running_changed = QtCore.Signal(bool)
    downloading_changed = QtCore.Signal(bool)

    running = False
    downloading = False

    def available(self) -> tuple[bool, str]:
        return False, _DISABLED

    def toggle(self):
        self.start_listen()

    def start_listen(self):
        self.error.emit(_DISABLED)

    def clip(self, sid: str):
        return None

    def start(self):
        pass

    def stop(self, wait: bool = False):
        pass
