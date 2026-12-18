import logging
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QVBoxLayout, QPushButton, QSizePolicy, QWidget,
)
from feeluown.gui.widgets.cover_label import CoverLabelV2

from feeluown.utils.aio import run_afn
from feeluown.gui.widgets.volume_button import VolumeButton
from feeluown.gui.widgets.progress_slider import ProgressSlider
from feeluown.gui.widgets.labels import ProgressLabel, DurationLabel
from feeluown.gui.components import (
    LineSongLabel,
    MediaButtonsV2,
    LyricButton,
    WatchButton,
    LikeButton,
    NowplayingMVTextButton,
    PlaylistButton,
    SongSourceTag,
)
from feeluown.i18n import t
from feeluown.gui.helpers import IS_MACOS, ClickableMixin

if TYPE_CHECKING:
    from feeluown.app.gui_app import GuiApp

logger = logging.getLogger(__name__)


class ClickableCover(ClickableMixin, CoverLabelV2):
    def __init__(self, app, **kwargs):
        super().__init__(app=app, **kwargs)


class PlayerControlPanel(QFrame):
    def __init__(self, app: "GuiApp", parent=None):
        super().__init__(parent)
        self._app = app

        class IconButton(QPushButton):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)

        _button_width = 36

        # initialize sub widgets
        self._layout = QHBoxLayout(self)

        self.media_btns = MediaButtonsV2(
            app=self._app, spacing=8, button_width=_button_width, parent=self
        )
        self.previous_btn = self.media_btns.previous_btn
        self.pp_btn = self.media_btns.pp_btn
        self.next_btn = self.media_btns.next_btn
        self.volume_btn = VolumeButton(length=_button_width, parent=self)
        self.playlist_btn = PlaylistButton(self._app, length=_button_width, parent=self)
        #: mark song as favorite button
        self.like_btn = LikeButton(self._app, parent=self)
        self.mv_btn = NowplayingMVTextButton(app=self._app, parent=self)
        self.toggle_lyric_btn = LyricButton(
            self._app, height=22, parent=self
        )
        self.toggle_watch_btn = WatchButton(self._app, self)

        self.playlist_btn.setObjectName("playlist_btn")

        self.progress_slider = ProgressSlider(app=app, parent=self)

        self.playlist_btn.setToolTip(t("playlist-show"))

        self.song_title_label = LineSongLabel(self._app)
        self.song_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.song_source_label = SongSourceTag(self._app, parent=self)

        self.cover_label = ClickableCover(app)
        self.duration_label = DurationLabel(app, parent=self)
        self.position_label = ProgressLabel(app, parent=self)

        # we should enable focus since we want to have shortcut keys
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.volume_btn.change_volume_needed.connect(
            lambda volume: setattr(self._app.player, "volume", volume)
        )
        self._app.player.video_format_changed.connect(
            self.on_video_format_changed, aioqueue=True
        )
        player = self._app.player
        player.metadata_changed.connect(self.on_metadata_changed, aioqueue=True)
        player.volume_changed.connect(self.volume_btn.on_volume_changed, aioqueue=True)
        self.cover_label.clicked.connect(self.show_nowplaying_overlay)

        self._setup_ui()

    def _setup_ui(self):
        self.cover_label.setFixedSize(48, 48)
        self.song_source_label.setFixedHeight(20)
        self.song_title_label.setMinimumHeight(22)
        if IS_MACOS:
            self.progress_slider.setFixedHeight(25)  # half of parent height
        else:
            self.progress_slider.setFixedHeight(20)  # half of parent height
        self.position_label.setFixedWidth(44)
        self.duration_label.setFixedWidth(44)
        self.position_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.duration_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mv_btn.setFixedHeight(22)
        self.toggle_watch_btn.setFixedHeight(22)
        self.like_btn.setFixedSize(24, 24)

        self.progress_slider.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        # Left: cover and song identity.
        info_layout = QHBoxLayout()
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.setSpacing(12)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        text_layout.addWidget(self.song_title_label)
        text_layout.addWidget(
            self.song_source_label,
            alignment=Qt.AlignmentFlag.AlignLeft,
        )
        info_layout.addWidget(self.cover_label)
        info_layout.addLayout(text_layout, 1)
        info_widget = QWidget(self)
        info_widget.setLayout(info_layout)
        info_widget.setMinimumWidth(180)

        # Center: transport buttons above the progress bar.
        controls_layout = QHBoxLayout()
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.addStretch(1)
        controls_layout.addWidget(self.media_btns)
        controls_layout.addStretch(1)
        progress_layout = QHBoxLayout()
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.setSpacing(8)
        progress_layout.addWidget(self.position_label)
        progress_layout.addWidget(self.progress_slider, 1)
        progress_layout.addWidget(self.duration_label)
        center_layout = QVBoxLayout()
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(3)
        center_layout.addStretch(1)
        center_layout.addLayout(controls_layout)
        center_layout.addLayout(progress_layout)
        center_layout.addStretch(1)
        center_widget = QWidget(self)
        center_widget.setLayout(center_layout)
        center_widget.setMinimumWidth(260)

        # Right: secondary actions and queue.
        actions_layout = QHBoxLayout()
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(5)
        actions_layout.addWidget(self.like_btn)
        actions_layout.addWidget(self.mv_btn)
        actions_layout.addWidget(self.toggle_lyric_btn)
        actions_layout.addWidget(self.toggle_watch_btn)
        actions_layout.addSpacing(8)
        actions_layout.addWidget(self.volume_btn)
        actions_layout.addWidget(self.playlist_btn)
        actions_widget = QWidget(self)
        actions_widget.setLayout(actions_layout)

        self._layout.addWidget(info_widget, 2)
        self._layout.addWidget(center_widget, 3)
        self._layout.addWidget(actions_widget, 0)
        self._layout.setSpacing(18)
        self._layout.setContentsMargins(18, 0, 18, 0)

    def on_metadata_changed(self, metadata):
        metadata = metadata or {}
        released = metadata.get("released", "")
        if released:
            self.cover_label.setToolTip(t("album-released-at", released=released))
        else:
            self.cover_label.setToolTip("")
        # Set song artwork.
        artwork = metadata.get("artwork", "")
        source = metadata.get("source", "")
        artwork_uid = metadata.get("uri", artwork)
        if artwork:
            run_afn(
                self.cover_label.show_cover_with_source, artwork, source, artwork_uid
            )
        else:
            self.cover_label.show_img(None)

    def on_video_format_changed(self, video_format):
        if video_format is None:
            self.media_btns.toggle_video_btn.hide()
        else:
            self.media_btns.toggle_video_btn.show()

    def show_nowplaying_overlay(self):
        self._app.ui.nowplaying_overlay.show()
        self._app.ui.nowplaying_overlay.raise_()


class TopPanel(QFrame):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app

        self._layout = QHBoxLayout(self)
        self.pc_panel = PlayerControlPanel(self._app, self)
        self.setObjectName("top_panel")

        self.setFixedHeight(72)

        self._layout.addWidget(self.pc_panel)
