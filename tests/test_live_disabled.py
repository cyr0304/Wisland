"""Legacy live settings must never start a listener, even after reloading."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wisland.core import config
from wisland.live.service import LiveService


class LiveDisabledTests(unittest.TestCase):
    def test_legacy_enabled_settings_cannot_start_listening(self):
        self.addCleanup(config.cfg.load)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"live": {"translate": {"enabled": True, "live": True}}}),
                            encoding="utf-8")
            with patch.object(config, "CONFIG_PATH", path), patch(
                "wisland.core.bg.run_bg", side_effect=AssertionError("live background work")
            ):
                for _ in range(2):
                    config.cfg.load()
                    service = LiveService()
                    errors = []
                    service.error.connect(errors.append)
                    service.start()
                    service.toggle()
                    service.start_listen()
                    self.assertFalse(service.available()[0])
                    self.assertFalse(service.running)
                    self.assertFalse(service.downloading)
                    self.assertIsNone(service.clip("test"))
                    self.assertTrue(errors)
