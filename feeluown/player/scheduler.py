"""Scheduled playback (play / pause at a specified time)."""

from __future__ import annotations

import json
import logging
import math
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from feeluown.consts import DATA_DIR
from feeluown.i18n import t
from feeluown.library import ModelType
from feeluown.player.base_player import State

logger = logging.getLogger(__name__)

PlaybackAction = str  # "play" or "pause"
VALID_ACTIONS = ("play", "pause")


@dataclass
class ScheduledAction:
    identifier: str
    action: PlaybackAction
    timestamp: float
    daily: bool = False
    playlist_id: str = ""

    def next_run(self, now: Optional[float] = None) -> float:
        """Return the next occurrence as a unix timestamp."""
        if now is None:
            now = time.time()
        if self.timestamp > now or not self.daily:
            return self.timestamp
        local_now = datetime.fromtimestamp(now)
        original = datetime.fromtimestamp(self.timestamp)
        candidate = datetime.combine(local_now.date(), original.time())
        while candidate.timestamp() <= now:
            candidate += timedelta(days=1)
        return candidate.timestamp()

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.identifier,
            "action": self.action,
            "timestamp": self.timestamp,
            "daily": self.daily,
            "playlist_id": self.playlist_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "ScheduledAction":
        action = str(data.get("action", ""))
        if action not in VALID_ACTIONS:
            raise ValueError(f"invalid action: {action}")
        return cls(
            identifier=str(data.get("id") or uuid.uuid4().hex),
            action=action,
            timestamp=float(data["timestamp"]),
            daily=bool(data.get("daily", False)),
            playlist_id=str(data.get("playlist_id") or ""),
        )


def next_datetime_for_clock(
    hour: int,
    minute: int,
    now: Optional[datetime] = None,
) -> datetime:
    """Return the next local datetime matching ``hour:minute``."""
    now = now or datetime.now()
    target = now.replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    if target <= now:
        target += timedelta(days=1)
    return target


def countdown_timestamp(
    minutes: int,
    now: Optional[float] = None,
) -> float:
    if minutes <= 0:
        raise ValueError("countdown minutes must be positive")
    base = time.time() if now is None else now
    return base + minutes * 60


def format_remaining(seconds: float) -> str:
    minutes = max(1, int((seconds + 59) // 60))
    if minutes < 60:
        return t("timer-remaining-minutes", minutes=minutes)
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return t(
            "timer-remaining-hours-minutes",
            hours=hours,
            minutes=minutes,
        )
    days, hours = divmod(hours, 24)
    return t(
        "timer-remaining-days-hours",
        days=days,
        hours=hours,
    )


def format_run_time(timestamp: float, now: Optional[datetime] = None) -> str:
    target = datetime.fromtimestamp(timestamp)
    now = now or datetime.now()
    if target.date() == now.date():
        prefix = t("timer-today")
    elif target.date() == (now + timedelta(days=1)).date():
        prefix = t("timer-tomorrow")
    else:
        prefix = target.strftime("%m-%d")
    return f"{prefix} {target.strftime('%H:%M')}"


class ScheduledPlaybackManager(QObject):
    """Persist and trigger play / pause timers.

    Actions are stored as unix timestamps.  Only one internal QTimer is armed
    at a time (for the nearest action), which keeps timing precise without a
    per-action timer.
    """

    changed = pyqtSignal()
    triggered = pyqtSignal(object)
    tick = pyqtSignal()

    def __init__(self, app, path: Optional[str] = None, parent=None):
        super().__init__(parent=parent)
        self._app = app
        self.path = Path(path) if path else Path(DATA_DIR) / "scheduled_playback.json"
        self._actions: List[ScheduledAction] = []
        self._next_times: Dict[str, float] = {}
        self._now = time.time

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._ticker = QTimer(self)
        self._ticker.setInterval(1000)
        self._ticker.timeout.connect(self.tick.emit)
        self._initialized = False
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def initialize(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        self._arm()

    @property
    def actions(self) -> List[ScheduledAction]:
        return list(self._actions)

    @property
    def next_action(self) -> Optional[ScheduledAction]:
        if not self._actions:
            return None
        now = self._now()
        candidates = [
            (action, self._next_times.get(action.identifier, action.next_run(now)))
            for action in self._actions
        ]
        action, due = min(candidates, key=lambda item: item[1])
        if due <= now:
            # The timer is about to run.  Still return the action.
            return action
        return action

    @property
    def next_run_time(self) -> Optional[float]:
        if not self._actions:
            return None
        now = self._now()
        return min(
            self._next_times.get(action.identifier, action.next_run(now))
            for action in self._actions
        )

    def seconds_until_next(self) -> Optional[float]:
        ts = self.next_run_time
        if ts is None:
            return None
        return max(0.0, ts - self._now())

    def add_action(
        self,
        action: PlaybackAction,
        timestamp: float,
        daily: bool = False,
        playlist_id: str = "",
    ) -> ScheduledAction:
        if action not in VALID_ACTIONS:
            raise ValueError(f"invalid action: {action}")
        if timestamp <= self._now() and not daily:
            raise ValueError("scheduled time is in the past")
        scheduled = ScheduledAction(
            identifier=uuid.uuid4().hex,
            action=action,
            timestamp=float(timestamp),
            daily=daily,
            playlist_id=str(playlist_id or "") if action == "play" else "",
        )
        self._actions.append(scheduled)
        self._save()
        self._arm()
        self.changed.emit()
        return scheduled

    def remove_action(self, identifier: str) -> bool:
        for index, action in enumerate(self._actions):
            if action.identifier == identifier:
                del self._actions[index]
                self._save()
                self._arm()
                self.changed.emit()
                return True
        return False

    def clear(self) -> None:
        if not self._actions:
            return
        self._actions = []
        self._save()
        self._arm()
        self.changed.emit()

    def shutdown(self) -> None:
        self._timer.stop()
        self._ticker.stop()

    # ------------------------------------------------------------------
    # Timer handling
    # ------------------------------------------------------------------
    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        raw_actions = raw.get("actions") if isinstance(raw, dict) else None
        if not isinstance(raw_actions, list):
            return
        now = self._now()
        actions = []
        for item in raw_actions:
            if not isinstance(item, dict):
                continue
            try:
                action = ScheduledAction.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
            if not action.daily and action.timestamp <= now:
                continue
            actions.append(action)
        self._actions = actions
        if len(actions) != len(raw_actions):
            self._save()

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "actions": [action.to_dict() for action in self._actions],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("failed to save scheduled playback: %s", exc)

    def _arm(self) -> None:
        self._timer.stop()
        now = self._now()
        self._next_times = {}
        if not self._actions:
            self._ticker.stop()
            return
        for action in self._actions:
            self._next_times[action.identifier] = action.next_run(now)
        nearest = min(self._next_times.values())
        delay_ms = max(0, int(math.ceil((nearest - now) * 1000)))
        # QTimer intervals larger than 24 days overflow; daily actions are
        # always shorter, and one-off actions longer than this are irrelevant.
        self._timer.start(min(delay_ms, 2_147_000_000))
        self._ticker.start()

    def _on_timeout(self) -> None:
        now = self._now()
        due = [
            action for action in self._actions
            if self._next_times.get(
                action.identifier, action.next_run(now)
            ) <= now + 1e-6
        ]
        if not due:
            self._arm()
            return

        remaining = []
        for action in self._actions:
            if action in due and not action.daily:
                continue
            remaining.append(action)
        self._actions = remaining

        for action in due:
            try:
                self._run_action(action)
            except Exception:  # noqa: BLE001 - a timer must not kill the app
                logger.exception("failed to run scheduled action %s", action.action)
            self.triggered.emit(action)

        self._save()
        self._arm()
        self.changed.emit()

    def _run_action(self, action: ScheduledAction) -> None:
        if action.action == "play":
            self._run_play(action.playlist_id)
        else:
            self._run_pause()

    def _run_play(self, playlist_id: str = "") -> None:
        if playlist_id:
            self._start_playlist(playlist_id)
            return
        app = self._app
        player = app.player
        playlist = app.playlist
        if player.state == State.playing:
            self._notify("timer-action-play", "scheduled-play-already")
            return
        if player.state == State.paused:
            player.resume()
            self._notify("timer-action-play", "scheduled-play-started")
            return
        if playlist.current_song is not None:
            playlist.play_model(playlist.current_song)
            self._notify("timer-action-play", "scheduled-play-started")
            return
        songs = playlist.list()
        if songs:
            playlist.play_model(songs[0])
            self._notify("timer-action-play", "scheduled-play-started")
            return
        self._notify("timer-action-play", "scheduled-play-empty")

    def _find_collection(self, playlist_id: str):
        try:
            collections = self._app.coll_mgr.user_collections()
        except AttributeError:
            return None
        for collection in collections:
            if str(collection.identifier) == str(playlist_id):
                return collection
        return None

    def _start_playlist(self, playlist_id: str) -> None:
        collection = self._find_collection(playlist_id)
        if collection is None:
            self._notify(
                "timer-action-play",
                "scheduled-play-playlist-missing",
            )
            return
        songs = [
            model for model in collection.models
            if getattr(getattr(model, "meta", None), "model_type", None)
            == ModelType.song
        ]
        if not songs:
            self._notify(
                "timer-action-play",
                "scheduled-play-playlist-empty",
            )
            return
        playlist = self._app.playlist
        playlist.set_models(songs)
        playlist.play_model(songs[0])
        self._notify("timer-action-play", "scheduled-play-started")

    def _run_pause(self) -> None:
        app = self._app
        if app.player.state == State.playing:
            app.player.pause()
            self._notify("timer-action-pause", "scheduled-paused")
        else:
            self._notify("timer-action-pause", "scheduled-already-paused")

    def _notify(self, title_key: str, message_key: str) -> None:
        title = t(title_key)
        message = t(message_key)
        notify = getattr(self._app, "notify", None)
        if callable(notify):
            notify(title, message)
        else:
            self._app.show_msg(f"{title}: {message}")
