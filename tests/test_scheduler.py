from datetime import datetime
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QSystemTrayIcon

from feeluown.app.gui_app import GuiApp
from feeluown.i18n import t
from feeluown.library import ModelType
from feeluown.player.base_player import State
from feeluown.player.scheduler import (
    ScheduledPlaybackManager,
    countdown_timestamp,
    next_datetime_for_clock,
)


class FakePlayer:
    def __init__(self, state=State.paused):
        self.state = state
        self.calls = []

    def resume(self):
        self.calls.append("resume")
        self.state = State.playing

    def pause(self):
        self.calls.append("pause")
        self.state = State.paused


def _make_app(player):
    playlist = SimpleNamespace(current_song=None, list=lambda: [])
    return SimpleNamespace(
        player=player,
        playlist=playlist,
        show_msg=lambda message: player.calls.append(("message", message)),
    )


def test_next_datetime_for_clock_rolls_over():
    now = datetime(2024, 1, 1, 23, 30)
    target = next_datetime_for_clock(7, 0, now=now)
    assert target == datetime(2024, 1, 2, 7, 0)
    target = next_datetime_for_clock(23, 45, now=now)
    assert target == datetime(2024, 1, 1, 23, 45)


def test_countdown_timestamp():
    assert countdown_timestamp(30, now=100.0) == 1900.0
    with pytest.raises(ValueError):
        countdown_timestamp(0, now=100.0)


def test_scheduled_play_is_one_shot(qapp, tmp_path):
    player = FakePlayer(State.paused)
    app = _make_app(player)
    now = [1_000_000.0]
    manager = ScheduledPlaybackManager(
        app, path=str(tmp_path / "scheduled.json")
    )
    manager._now = lambda: now[0]
    manager.initialize()
    action = manager.add_action("play", now[0] + 5)
    assert manager.next_action is action
    now[0] += 6
    manager._on_timeout()
    assert "resume" in player.calls
    assert manager.actions == []
    manager.shutdown()


def test_scheduled_pause_can_repeat_daily(qapp, tmp_path):
    player = FakePlayer(State.playing)
    app = _make_app(player)
    now = [2_000_000.0]
    manager = ScheduledPlaybackManager(
        app, path=str(tmp_path / "scheduled.json")
    )
    manager._now = lambda: now[0]
    manager.initialize()
    manager.add_action("pause", now[0] + 10, daily=True)
    now[0] += 11
    manager._on_timeout()
    assert "pause" in player.calls
    assert len(manager.actions) == 1
    assert manager.next_run_time is not None
    assert manager.next_run_time > now[0]
    manager.shutdown()


def test_scheduled_time_in_the_past_is_rejected(qapp, tmp_path):
    manager = ScheduledPlaybackManager(
        _make_app(FakePlayer()),
        path=str(tmp_path / "scheduled.json"),
    )
    with pytest.raises(ValueError):
        manager.add_action("play", 0.0)
    manager.shutdown()


def test_scheduled_action_uses_notify_when_available(qapp, tmp_path):
    player = FakePlayer(State.paused)
    notifications = []
    app = SimpleNamespace(
        player=player,
        playlist=SimpleNamespace(current_song=None, list=lambda: []),
        show_msg=lambda message: None,
        notify=lambda title, message: notifications.append((title, message)),
    )
    now = [3_000_000.0]
    manager = ScheduledPlaybackManager(
        app, path=str(tmp_path / "scheduled.json")
    )
    manager._now = lambda: now[0]
    manager.initialize()
    manager.add_action("play", now[0] + 5)
    now[0] += 6
    manager._on_timeout()
    assert notifications == [
        (t("timer-action-play"), t("scheduled-play-started"))
    ]
    manager.shutdown()


def test_gui_app_notify_updates_message_and_tray():
    messages = []
    tray_calls = []

    class FakeTray:
        def supportsMessages(self):
            return True

        def showMessage(self, *args):
            tray_calls.append(args)

    app = SimpleNamespace(
        show_msg=messages.append,
        tray=FakeTray(),
        config=SimpleNamespace(NOTIFY_DURATION=3000),
    )
    GuiApp.notify(app, "Timer", "Done")
    assert messages == [
        t("notification-format", title="Timer", message="Done")
    ]
    assert tray_calls == [
        (
            "Timer",
            "Done",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )
    ]


def test_scheduled_play_from_collection(qapp, tmp_path):
    class FakeCollection:
        identifier = 123
        models = [
            SimpleNamespace(meta=SimpleNamespace(model_type=ModelType.song),
                            name="song-a"),
            SimpleNamespace(meta=SimpleNamespace(model_type=ModelType.song),
                            name="song-b"),
        ]

    class FakePlaylist:
        def __init__(self):
            self.current_song = None
            self.loaded = []
            self.played = []

        def list(self):
            return self.loaded

        def set_models(self, songs):
            self.loaded = list(songs)

        def play_model(self, song):
            self.current_song = song
            self.played.append(song)

    playlist = FakePlaylist()
    notifications = []
    app = SimpleNamespace(
        player=FakePlayer(State.playing),
        playlist=playlist,
        coll_mgr=SimpleNamespace(
            user_collections=lambda: [FakeCollection()]
        ),
        show_msg=lambda message: None,
        notify=lambda title, message: notifications.append((title, message)),
    )
    now = [4_000_000.0]
    manager = ScheduledPlaybackManager(
        app, path=str(tmp_path / "scheduled.json")
    )
    manager._now = lambda: now[0]
    manager.initialize()
    action = manager.add_action(
        "play", now[0] + 5, playlist_id="123"
    )
    assert action.playlist_id == "123"
    now[0] += 6
    manager._on_timeout()
    assert [song.name for song in playlist.loaded] == ["song-a", "song-b"]
    assert playlist.played == [playlist.loaded[0]]
    assert notifications == [
        (t("timer-action-play"), t("scheduled-play-started"))
    ]
    manager.shutdown()


def test_scheduled_action_round_trips_playlist_id():
    from feeluown.player.scheduler import ScheduledAction

    action = ScheduledAction(
        identifier="a",
        action="play",
        timestamp=123.0,
        playlist_id="456",
    )
    restored = ScheduledAction.from_dict(action.to_dict())
    assert restored.playlist_id == "456"
