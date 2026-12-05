"""Verify the shared audio-only media filter and command routing."""
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from wisland.core.config import cfg
from wisland.services.media import MediaService


class Session:
    def __init__(self, app_id, kind, *, status=4, properties_kind=None):
        self.source_app_user_model_id = app_id
        self.playback = SimpleNamespace(playback_status=status, playback_type=kind, controls=None)
        self.properties = SimpleNamespace(playback_type=properties_kind if properties_kind is not None else kind,
                                          title=app_id, artist="", album_title="", thumbnail=None)
        self.try_toggle_play_pause_async = AsyncMock(return_value=False)

    def get_playback_info(self):
        return self.playback

    async def try_get_media_properties_async(self):
        return self.properties


class AudioMediaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.service = MediaService()
        self.kugou = Session("kugou", 1, status=5)
        self.bilibili = Session("com.bilibili.bilibiliPC", 1)
        self.video = Session("Chrome", 2)

    async def test_shared_media_feed_prefers_paused_audio_over_playing_mislabeled_video(self):
        sessions = (self.bilibili, self.video, self.kugou)
        self.service._mgr = SimpleNamespace(get_sessions=lambda: sessions)
        with patch.dict(cfg.data, media={"netease_log": False}):
            await self.service._poll()
            self.assertEqual(self.service.state["title"], "kugou")
            self.assertFalse(self.service.state["playing"])
            self.service._mgr = SimpleNamespace(get_sessions=lambda: sessions[:2])
            await self.service._poll()
        self.assertFalse(self.service.state["has_session"])
        self.assertEqual(self.service.state["title"], "")

    async def test_media_ignores_missing_kind_and_any_explicit_video_kind(self):
        mixed = Session("chrome", 1, properties_kind=2)
        unknown = Session("Firefox", 0)
        session, _, _ = await self.service._choose((mixed, unknown))
        self.assertIsNone(session)

    async def test_x_web_app_music_classification_does_not_displace_browser_audio(self):
        music = Session("Chrome", 1, status=5)
        music.properties.album_title = "Music album"
        for app_id in ("Chrome._crx_lodlkdfmihmddehnfgiljnadcf",
                       "Chrome._crx_lodlkdfmihgonocnmddehnfgiljnadcf"):
            with self.subTest(app_id=app_id):
                x_video = Session(app_id, 1)
                chosen, _, _ = await self.service._choose((x_video, music))
                self.assertIs(chosen, music)

    async def test_ordinary_chrome_needs_album_metadata_to_accept_music_classification(self):
        unclassified = Session("Chrome", 1)
        unclassified.properties.artist = "Post author"
        unclassified.properties.album_title = "  "
        music = Session("Chrome", 1, status=5)
        music.properties.album_title = "Music album"
        chosen, _, _ = await self.service._choose((unclassified, music))
        self.assertIs(chosen, music)

        self.service._loop = asyncio.get_running_loop()
        self.service._session = unclassified
        self.service.play_pause()
        await asyncio.sleep(0.2)
        unclassified.try_toggle_play_pause_async.assert_not_awaited()

    async def test_playback_rechecks_media_type_before_sending_command(self):
        self.service._loop = asyncio.get_running_loop()
        with patch.object(self.service, "_poll", new_callable=AsyncMock), patch(
            "wisland.services.media.media_key", create=True
        ) as global_media_key:
            for target in (None, self.bilibili, self.video, self.kugou):
                self.service._session = target
                self.service.play_pause()
                await asyncio.sleep(0.2)
        self.kugou.try_toggle_play_pause_async.assert_awaited_once()
        self.bilibili.try_toggle_play_pause_async.assert_not_awaited()
        self.video.try_toggle_play_pause_async.assert_not_awaited()
        global_media_key.assert_not_called()
