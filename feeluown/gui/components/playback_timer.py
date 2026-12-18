"""Dialog for managing scheduled playback actions."""

from __future__ import annotations

from typing import List

from PyQt6.QtCore import QTime, QTimer
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from feeluown.i18n import t
from feeluown.player.scheduler import (
    ScheduledAction,
    countdown_timestamp,
    format_remaining,
    format_run_time,
    next_datetime_for_clock,
)


class PlaybackTimerDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent=parent)
        self._app = app
        self._manager = app.playback_scheduler
        self.setObjectName("timerDialog")
        self.setWindowTitle(t("timer-dialog-title"))
        self.setMinimumWidth(500)
        self._action_rows: List[QWidget] = []
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._update_status)
        self._setup_ui()
        self._manager.changed.connect(self._refresh_actions)
        self._refresh_actions()
        self._update_status()
        self._tick_timer.start()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel(t("timer-dialog-title"), self)
        title.setObjectName("dialogTitle")
        subtitle = QLabel(t("timer-dialog-subtitle"), self)
        subtitle.setObjectName("timerStatus")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(
            self._create_add_card(
                "play",
                t("timer-play-group"),
                t("timer-add-play"),
            )
        )
        layout.addWidget(
            self._create_add_card(
                "pause",
                t("timer-pause-group"),
                t("timer-add-pause"),
            )
        )
        layout.addWidget(self._create_countdown_card())

        active_title = QLabel(t("timer-active-title"), self)
        active_title.setObjectName("timerActionTitle")
        layout.addWidget(active_title)

        self._actions_card = QFrame(self)
        self._actions_card.setObjectName("timerCard")
        self._actions_layout = QVBoxLayout(self._actions_card)
        self._actions_layout.setContentsMargins(14, 10, 14, 10)
        self._actions_layout.setSpacing(8)
        layout.addWidget(self._actions_card)

        self._status_label = QLabel(self)
        self._status_label.setObjectName("timerStatus")
        layout.addWidget(self._status_label)

        close_btn = QPushButton(t("close"), self)
        close_btn.setObjectName("secondaryButton")
        close_btn.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _user_playlists(self):
        try:
            return list(self._app.coll_mgr.user_collections())
        except AttributeError:
            return []

    def _create_add_card(self, kind: str, title_text: str, button_text: str):
        card = QFrame(self)
        card.setObjectName("timerCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        title = QLabel(title_text, card)
        title.setObjectName("timerActionTitle")
        outer.addWidget(title)

        row = QHBoxLayout()
        row.setSpacing(10)
        time_edit = QTimeEdit(card)
        time_edit.setDisplayFormat("HH:mm")
        time_edit.setTime(QTime.currentTime().addSecs(3600))
        time_edit.setWrapping(False)
        time_edit.setMinimumWidth(96)
        daily = QCheckBox(t("timer-daily"), card)
        add_btn = QPushButton(button_text, card)
        add_btn.setObjectName("primaryButton")
        if kind == "play":
            self._play_add_btn = add_btn
        else:
            self._pause_add_btn = add_btn
        row.addWidget(time_edit)
        row.addWidget(daily)
        row.addStretch(1)
        row.addWidget(add_btn)
        outer.addLayout(row)

        playlist_combo = None
        if kind == "play":
            source_row = QHBoxLayout()
            source_row.setSpacing(8)
            source_label = QLabel(t("timer-play-source"), card)
            source_label.setObjectName("timerStatus")
            playlist_combo = QComboBox(card)
            playlist_combo.addItem(t("timer-play-queue"), "")
            for collection in self._user_playlists():
                playlist_combo.addItem(
                    collection.name,
                    str(collection.identifier),
                )
            self._play_source_combo = playlist_combo
            source_row.addWidget(source_label)
            source_row.addWidget(playlist_combo, 1)
            outer.addLayout(source_row)

        def add_action():
            value = time_edit.time()
            target = next_datetime_for_clock(value.hour(), value.minute())
            playlist_id = (
                playlist_combo.currentData()
                if playlist_combo is not None
                else ""
            )
            self._manager.add_action(
                kind,
                target.timestamp(),
                daily=daily.isChecked(),
                playlist_id=playlist_id,
            )
            self._app.show_msg(t("timer-set-succ"))

        add_btn.clicked.connect(add_action)
        return card

    def _create_countdown_card(self):
        card = QFrame(self)
        card.setObjectName("timerCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        title = QLabel(t("timer-countdown-group"), card)
        title.setObjectName("timerActionTitle")
        outer.addWidget(title)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._countdown_spin = QSpinBox(card)
        self._countdown_spin.setRange(1, 720)
        self._countdown_spin.setValue(30)
        self._countdown_spin.setMinimumWidth(70)
        unit = QLabel(t("timer-countdown-minutes"), card)
        self._countdown_action_combo = QComboBox(card)
        self._countdown_action_combo.addItem(
            t("timer-action-play"), "play"
        )
        self._countdown_action_combo.addItem(
            t("timer-action-pause"), "pause"
        )
        self._countdown_action_combo.setCurrentIndex(1)
        add_btn = QPushButton(t("timer-countdown-add"), card)
        add_btn.setObjectName("primaryButton")
        self._countdown_add_btn = add_btn
        row.addWidget(self._countdown_spin)
        row.addWidget(unit)
        row.addWidget(self._countdown_action_combo)
        row.addStretch(1)
        row.addWidget(add_btn)
        outer.addLayout(row)

        def add_countdown():
            action = self._countdown_action_combo.currentData()
            timestamp = countdown_timestamp(self._countdown_spin.value())
            self._manager.add_action(action, timestamp)
            self._app.show_msg(t("timer-set-succ"))

        add_btn.clicked.connect(add_countdown)
        return card

    # ------------------------------------------------------------------
    # State refresh
    # ------------------------------------------------------------------
    def _clear_action_rows(self):
        while self._actions_layout.count():
            item = self._actions_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._action_rows.clear()

    def _refresh_actions(self, *_):
        self._clear_action_rows()
        actions = self._manager.actions
        if not actions:
            empty = QLabel(t("timer-empty"), self._actions_card)
            empty.setObjectName("timerStatus")
            self._actions_layout.addWidget(empty)
            self._action_rows.append(empty)
        else:
            for action in sorted(actions, key=lambda item: item.next_run()):
                self._add_action_row(action)
        self._update_status()

    def _add_action_row(self, action: ScheduledAction):
        row_widget = QWidget(self._actions_card)
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        action_label = (
            t("timer-action-play")
            if action.action == "play"
            else t("timer-action-pause")
        )
        target = format_run_time(action.next_run())
        text = f"{action_label} · {target}"
        if action.playlist_id:
            playlist_name = next(
                (
                    collection.name
                    for collection in self._user_playlists()
                    if str(collection.identifier) == action.playlist_id
                ),
                "",
            )
            if playlist_name:
                text += f" · {playlist_name}"
        if action.daily:
            text += f" · {t('timer-daily-tag')}"
        label = QLabel(text, row_widget)
        cancel = QPushButton(t("timer-cancel"), row_widget)
        cancel.setObjectName("secondaryButton")
        cancel.setToolTip(t("timer-cancel-tooltip"))
        cancel.clicked.connect(
            lambda _checked=False, identifier=action.identifier:
            self._manager.remove_action(identifier)
        )
        row.addWidget(label, 1)
        row.addWidget(cancel)
        self._actions_layout.addWidget(row_widget)
        self._action_rows.append(row_widget)

    def _update_status(self):
        if not hasattr(self, "_status_label"):
            return
        next_action = self._manager.next_action
        if next_action is None:
            self._status_label.setText(t("timer-status-none"))
            return
        timestamp = next_action.next_run()
        remaining = self._manager.seconds_until_next() or 0
        self._status_label.setText(
            t(
                "timer-status-next",
                time=format_run_time(timestamp),
                remaining=format_remaining(remaining),
            )
        )

    def closeEvent(self, event):
        self._tick_timer.stop()
        try:
            self._manager.changed.disconnect(self._refresh_actions)
        except TypeError:
            pass
        super().closeEvent(event)
