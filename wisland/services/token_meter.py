"""Drive the original Codex Token Meter engine in a persistent local process."""
from __future__ import annotations

import json
import subprocess
import threading

from ..core.bg import CREATE_NO_WINDOW
from ..core.config import ROOT

EXPORTER = ROOT / "wisland" / "integrations" / "token_meter" / "CodexTokenExport.exe"


class TokenMeter:
    def __init__(self):
        self._process = None
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()

    def snapshot(self):
        with self._io_lock:
            with self._lock:
                process = self._process
                if process is None or process.poll() is not None:
                    process = subprocess.Popen([str(EXPORTER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                               stderr=subprocess.DEVNULL, encoding="utf-8", creationflags=CREATE_NO_WINDOW)
                    self._process = process
            try:
                process.stdin.write("refresh\n")
                process.stdin.flush()
                return json.loads(process.stdout.readline())
            except (OSError, ValueError):
                self._stop(process)
                raise

    def _stop(self, expected=None):
        with self._lock:
            process = self._process
            if process is None or (expected is not None and process is not expected):
                return
            self._process = None
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass

    def stop(self):
        self._stop()
