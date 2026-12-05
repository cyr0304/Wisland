"""Read-only diagnostics for the Wisland media classification boundary."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace as Record

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wisland.core.config import cfg
from wisland.services.media import MediaService, _Manager, _is_audio, _playback_type


async def synthetic():
    cfg.set("media.netease_log", False, save=False)
    service = MediaService()
    print("playback_type, metadata_type, status, has_title, accepted, qualifies_for_auto_show")
    for info_type, metadata_type, status, title in (
        (1, None, 4, "sample"), (None, 1, 4, "sample"), (2, None, 4, "sample"),
        (1, 2, 4, "sample"), (None, None, 4, "sample"), (1, None, 5, "sample"), (1, None, 4, ""),
    ):
        async def props():
            return Record(playback_type=metadata_type, title=title, artist="", album_title="", thumbnail=None)

        session = Record(source_app_user_model_id="Chrome",
                         get_playback_info=lambda: Record(playback_type=info_type, playback_status=status,
                                                          controls=None),
                         try_get_media_properties_async=props)
        service._mgr = Record(get_sessions=lambda: [session])
        await service._poll()
        state = service.state
        print(info_type, metadata_type, status, bool(title), state["has_session"],
              bool(state["playing"] and state["title"]))


async def windows():
    manager = await _Manager.request_async()
    sessions = manager.get_sessions()
    print(f"Windows media sessions: {len(sessions)}")
    for session in sessions:
        info = session.get_playback_info()
        props = await session.try_get_media_properties_async()
        print(session.source_app_user_model_id, int(info.playback_status) if info else None,
              _playback_type(info), _playback_type(props), bool(props and props.title),
              _is_audio(session, info, props))


async def main():
    await synthetic()
    if "--windows" in sys.argv:
        await asyncio.wait_for(windows(), timeout=5)


if __name__ == "__main__":
    asyncio.run(main())
