import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wisland.core import config
from wisland.core.config import DEFAULTS
from wisland.services import stocks


class PersonalSettingsTests(unittest.TestCase):
    def test_market_presets_include_requested_symbols(self):
        required = {"sz300308", "sh600487", "sz399006", "sh000688", "hk09988",
                    "hk03690", "usNVDA", "usANT", "usTSLA", "usGOOGL"}
        self.assertLessEqual(required, set(DEFAULTS["stocks"]["watchlist"]))
        self.assertEqual(stocks.DEFAULT_WATCHLIST, DEFAULTS["stocks"]["watchlist"])

    def test_clipboard_and_old_translation_hotkeys_are_disabled(self):
        self.assertEqual(set(DEFAULTS["hotkeys"]), {"toggle"})

    def test_existing_watchlist_gets_presets_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"stocks": {"watchlist": ["sh600519", "usNVDA.OQ"]},
                                        "hotkeys": {"clipboard": "Ctrl+Alt+V"}}), encoding="utf-8")
            with patch.object(config, "CONFIG_PATH", path):
                settings = config.Config()
                entries = settings.get("stocks.watchlist")
                self.assertEqual(entries[:2], ["sh600519", "usNVDA.OQ"])
                self.assertNotIn("usNVDA", entries)
                self.assertIsNone(settings.get("hotkeys.clipboard"))
                self.assertIn("sh688256", entries)
                settings.set("stocks.watchlist", ["sh600519"])
                self.assertEqual(config.Config().get("stocks.watchlist"), ["sh600519"])

    def test_launcher_keeps_personal_entries(self):
        from wisland.ui.pages.home import launcher_items

        own = {"name": "个人文件夹", "path": os.path.expanduser("~")}
        items = launcher_items([own])
        self.assertEqual(items[0], own)
        self.assertEqual([item["name"] for item in items[1:]], ["任务管理器", "PowerShell"])
        self.assertTrue(items[-1]["console"])
        self.assertEqual(launcher_items(items), items)

    def test_translation_directions_and_multiline_result(self):
        from wisland.services import bilingual

        with patch.object(bilingual, "offline_available", return_value=False), \
                patch.object(bilingual.httpx, "post") as request:
            request.return_value.json.return_value = [[["第一行\n"], ["第二行"]]]
            self.assertEqual(bilingual.translate("First\nSecond", "en"), "第一行\n第二行")
            self.assertEqual(request.call_args.kwargs["params"]["tl"], "zh-CN")
            self.assertEqual(request.call_args.kwargs["data"]["q"], "First\nSecond")
            bilingual.translate("你好", "zh-CN")
            self.assertEqual(request.call_args.kwargs["params"]["tl"], "en")

    def test_translation_with_local_model_does_not_make_a_network_request(self):
        from wisland.services import bilingual

        with patch.object(bilingual, "offline_available", return_value=True, create=True), \
                patch.object(bilingual, "_translate_offline", return_value="草莓", create=True), \
                patch.object(bilingual.httpx, "post", side_effect=AssertionError("unexpected network request")):
            self.assertEqual(bilingual.translate("strawberry", "en"), "草莓")

    def test_stock_startup_keeps_watchlist_visible_until_quotes_arrive(self):
        import httpx
        from PySide6.QtWidgets import QApplication
        from wisland.ui.pages.info import StocksPage

        app = QApplication.instance() or QApplication([])
        service = stocks.StockService()
        page = StocksPage(SimpleNamespace(stocks=service))
        service.updated.connect(page.set_data)
        self.addCleanup(service.stop)
        self.addCleanup(service._client.close)
        with patch.object(service, "watchlist", return_value=["sh000001", "hk00700"]), \
                patch.object(stocks, "run_bg"):
            page.on_show()
            self.assertEqual([row["code"] for row in page.list.rows], ["sh000001"])
            self.assertIsNone(page.list.rows[0]["price"])
            self.assertIn("加载", page.status.text())
            service.start()
            service._on_err(httpx.ConnectTimeout("network not ready"))
            self.assertEqual([row["code"] for row in page.list.rows], ["sh000001"])
            self.assertIn("重试", page.err.text())
            service._on_data({"markets": {"a": [{"code": "sh000001", "price": 100}]},
                              "status": {}, "ok": True, "time": 1})
            self.assertEqual(page.list.rows[0]["price"], 100)
            self.assertTrue(page.err.isHidden())
        app.processEvents()

    def test_token_meter_uses_compact_counts(self):
        from wisland.ui.pages.usage import token_line

        self.assertEqual(token_line({"total": 1000, "input": 900, "output": 100, "cached": 600}),
                         "1K tokens · 输入 900 · 输出 100 · 缓存读取 600")
        self.assertEqual(token_line({"total": 15_180_000, "input": 1_250_000_000,
                                     "output": 12_700, "cached": 0}),
                         "15.18M tokens · 输入 1.25B · 输出 12.7K · 缓存读取 0")

    def test_token_meter_live_values_match_the_original_meter(self):
        from wisland.ui.pages.usage import live_values

        today = {"total": 15_180_000, "input": 100, "cached": 96}
        live = {"available": True, "outputRate": 38.733333, "priceUsd": 3.6, "unpricedTokens": 0}
        self.assertEqual(live_values(today, live), ("38.73 tok/s", "15.18M tok", "96%", "$3.60"))
        partial = {**live, "priceUsd": 0.004, "unpricedTokens": 10}
        self.assertEqual(live_values({**today, "input": 0}, partial)[2:], ("—", "<$0.01*"))
        self.assertEqual(live_values(today, {**live, "unpricedTokens": today["total"]})[-1], "—")
        self.assertEqual(live_values(today, {**live, "available": False}), ("—", "—", "—", "—"))

    def test_usage_card_formats_its_own_api_estimate(self):
        from wisland.ui.pages.usage import period_price

        week = {"total": 100, "priceUsd": 12.75, "unpricedTokens": 10}
        self.assertEqual(period_price(week), "API 估算 $12.75*")
        self.assertEqual(period_price({**week, "unpricedTokens": 100}), "API 估算 —")
        self.assertEqual(period_price({"total": 0, "priceUsd": 0, "unpricedTokens": 0}), "API 估算 $0.00")
        self.assertEqual(period_price(None), "API 估算 —")

    def test_collapsed_music_reserves_room_for_today_usage(self):
        from wisland.ui.compact import CompactView

        view = CompactView()
        clock_size = view.size_hint()
        view.set_view("music")
        self.assertEqual(view.size_hint()[0], 190)
        view.set_media({"title": "WATCH ME", "artist": "K/DA", "playing": True})
        self.assertGreaterEqual(view.size_hint()[0], 334 + 140)
        self.assertTrue(view.set_today_usage("15.18M tok", "$3.60"))
        self.assertEqual(view.today_usage, "今日 15.18M tok · API $3.60")
        self.assertFalse(view.set_today_usage("15.18M tok", "$3.60"))
        view.set_view("clock")
        self.assertEqual(view.size_hint(), clock_size)


if __name__ == "__main__":
    unittest.main()
