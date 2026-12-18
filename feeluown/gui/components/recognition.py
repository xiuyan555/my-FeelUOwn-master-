"""Song recognition dialog: microphone capture, file decoding and results."""

from __future__ import annotations

import logging
import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (
    QObject,
    QPoint,
    QPointF,
    QRectF,
    QTimer,
    QUrl,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtMultimedia import (
        QAudioDecoder,
        QAudioFormat,
        QAudioSource,
        QMediaDevices,
    )

    MULTIMEDIA_AVAILABLE = True
except (ImportError, OSError):  # pragma: no cover - platform dependent
    QAudioDecoder = None  # type: ignore[assignment]
    QAudioFormat = None  # type: ignore[assignment]
    QAudioSource = None  # type: ignore[assignment]
    QMediaDevices = None  # type: ignore[assignment]
    MULTIMEDIA_AVAILABLE = False

from feeluown.i18n import t
from feeluown.gui.components.playlist_actions import (
    add_song_to_playlist,
    create_playlist,
)
from feeluown.gui.widgets.magicbox import KeySourceIn
from feeluown.recognition import (
    RecognitionHistory,
    RecognitionResult,
    fetch_cover,
    recognize_pcm,
)
from feeluown.recognition.matcher import find_best_song
from feeluown.recognition.audio import (
    convert_pcm_to_16k_mono_int16,
    duration_seconds,
    read_wav_as_16k_mono_int16,
)
from feeluown.utils.aio import run_afn

logger = logging.getLogger(__name__)

RECORD_SECONDS = 8.0
MIN_PCM_SECONDS = 3.0
MAX_DECODE_SECONDS = 12.0


def _local_path_from_mime(mime) -> Optional[str]:
    if not mime.hasUrls():
        return None
    for url in mime.urls():
        if not url.isLocalFile():
            continue
        path = os.path.abspath(url.toLocalFile())
        if path and os.path.isfile(path):
            return path
    return None


class _RecognitionSignals(QObject):
    worker_finished = pyqtSignal(int, object)
    worker_failed = pyqtSignal(int, str)
    file_decoded = pyqtSignal(int, object)
    file_failed = pyqtSignal(int, str)
    cover_loaded = pyqtSignal(object, object)


def _qt_sample_format_name(sample_format) -> Optional[str]:
    if QAudioFormat is None:
        return None
    mapping = {
        QAudioFormat.SampleFormat.UInt8: "uint8",
        QAudioFormat.SampleFormat.Int16: "int16",
        QAudioFormat.SampleFormat.Int32: "int32",
        QAudioFormat.SampleFormat.Float: "float32",
    }
    return mapping.get(sample_format)


class _MicrophoneRecorder(QObject):
    finished = pyqtSignal(bytes)
    failed = pyqtSignal(str)
    progress = pyqtSignal(float)

    def __init__(self, duration: float, parent=None):
        super().__init__(parent)
        self.duration = duration
        self._source = None
        self._io = None
        self._buffer = bytearray()
        self._format = None
        self._started_at = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def start(self):
        if not MULTIMEDIA_AVAILABLE:
            self.failed.emit(t("recognition-multimedia-unavailable"))
            return
        device = QMediaDevices.defaultAudioInput()
        if device is None or device.isNull():
            self.failed.emit(t("recognition-no-microphone"))
            return
        audio_format = QAudioFormat()
        audio_format.setSampleRate(16000)
        audio_format.setChannelCount(1)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(audio_format):
            audio_format = device.preferredFormat()
        try:
            source = QAudioSource(device, audio_format, self)
        except (RuntimeError, TypeError) as exc:
            self.failed.emit(t("recognition-start-failed", message=str(exc)))
            return
        self._format = audio_format
        self._source = source
        self._buffer = bytearray()
        try:
            io = source.start()
        except RuntimeError as exc:
            self._source = None
            self.failed.emit(t("recognition-start-failed", message=str(exc)))
            return
        if io is None:
            self._source = None
            self.failed.emit(t("recognition-start-failed", message=str(source.error())))
            return
        self._io = io
        io.readyRead.connect(self._read_available)
        self._started_at = time.monotonic()
        self._timer.start()

    def _read_available(self):
        if self._io is None:
            return
        try:
            data = bytes(self._io.readAll())
        except RuntimeError:
            data = b""
        if data:
            self._buffer.extend(data)

    def _tick(self):
        self._read_available()
        elapsed = time.monotonic() - self._started_at
        self.progress.emit(min(1.0, elapsed / self.duration))
        if elapsed >= self.duration:
            self._finish()

    def _release(self):
        source = self._source
        io = self._io
        self._source = None
        self._io = None
        if io is not None:
            try:
                io.readyRead.disconnect(self._read_available)
            except (TypeError, RuntimeError):
                pass
        if source is not None:
            try:
                source.stop()
            except RuntimeError:
                pass
            source.deleteLater()

    def cancel(self):
        self._timer.stop()
        self._release()
        self._buffer.clear()
        self.deleteLater()

    def _finish(self):
        if self._source is None:
            return
        self._read_available()
        self._timer.stop()
        audio_format = self._format
        raw = bytes(self._buffer)
        self._buffer.clear()
        self._release()
        self.deleteLater()
        if not raw:
            self.failed.emit(t("recognition-no-microphone"))
            return
        try:
            if (
                audio_format is not None
                and audio_format.sampleRate() == 16000
                and audio_format.channelCount() == 1
                and audio_format.sampleFormat()
                == QAudioFormat.SampleFormat.Int16
            ):
                pcm = raw[: len(raw) - len(raw) % 2]
            else:
                sample_format = _qt_sample_format_name(
                    audio_format.sampleFormat()
                )
                if sample_format is None:
                    raise ValueError("unsupported sample format")
                pcm = convert_pcm_to_16k_mono_int16(
                    raw,
                    audio_format.sampleRate(),
                    audio_format.channelCount(),
                    sample_format,
                )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(
                t("recognition-start-failed", message=str(exc))
            )
            return
        self.finished.emit(pcm)


class _AudioFileDecoder(QObject):
    finished = pyqtSignal(bytes)
    failed = pyqtSignal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self._buffer = bytearray()
        self._done = False
        self._decoder = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._max_bytes = int((MAX_DECODE_SECONDS + 0.5) * 16000 * 2)

    def start(self):
        if not MULTIMEDIA_AVAILABLE:
            self.failed.emit(t("recognition-multimedia-unavailable"))
            return
        decoder = QAudioDecoder(self)
        self._decoder = decoder
        audio_format = QAudioFormat()
        audio_format.setSampleRate(16000)
        audio_format.setChannelCount(1)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        decoder.setAudioFormat(audio_format)
        decoder.setSource(QUrl.fromLocalFile(self.path))
        decoder.bufferReady.connect(self._on_buffer_ready)
        decoder.finished.connect(self._on_finished)
        decoder.error.connect(self._on_error)
        self._timer.start(30000)
        decoder.start()

    def cancel(self):
        self._done = True
        self._timer.stop()
        if self._decoder is not None:
            try:
                self._decoder.stop()
            except RuntimeError:
                pass
            self._decoder.deleteLater()
            self._decoder = None
        self.deleteLater()

    def _on_buffer_ready(self):
        if self._done or self._decoder is None:
            return
        decoder = self._decoder
        while decoder.bufferAvailable():
            buffer = decoder.read()
            if not buffer.isValid():
                continue
            data = bytes(buffer.constData().asstring(buffer.byteCount()))
            self._buffer.extend(data)
            if len(self._buffer) >= self._max_bytes:
                self._finish()
                return

    def _on_finished(self):
        if self._done:
            return
        self._finish()

    def _on_error(self, *_args):
        if self._done:
            return
        self._done = True
        self._timer.stop()
        message = ""
        if self._decoder is not None:
            message = self._decoder.errorString()
        self.failed.emit(message or t("recognition-file-decode-failed"))
        self.deleteLater()

    def _on_timeout(self):
        if self._done:
            return
        self._done = True
        self.failed.emit(t("recognition-file-decode-failed"))
        self.deleteLater()

    def _finish(self):
        if self._done:
            return
        self._done = True
        self._timer.stop()
        if self._decoder is not None:
            try:
                self._decoder.stop()
            except RuntimeError:
                pass
            self._decoder.deleteLater()
            self._decoder = None
        self.finished.emit(bytes(self._buffer))
        self.deleteLater()


def _decode_with_external_tools(path: str) -> bytes:
    if path.lower().endswith(".wav"):
        return read_wav_as_16k_mono_int16(path, MAX_DECODE_SECONDS)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(t("recognition-decoder-unavailable"))
    command = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        path,
        "-t",
        str(int(MAX_DECODE_SECONDS)),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "s16le",
        "-",
    ]
    kwargs = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "check": True,
        "timeout": 30,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = subprocess.run(command, **kwargs)  # type: ignore[call-overload]
    return result.stdout


class _RecognitionVisualizer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(188, 188)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._mode = "idle"
        self._progress = 0.0
        self._phase = 0.0
        self._cover = None
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(30)
        self._anim_timer.timeout.connect(self._advance)

    def set_mode(self, mode: str, cover_data: Optional[bytes] = None):
        self._mode = mode
        self._cover = None
        if cover_data:
            image = QImage()
            if image.loadFromData(cover_data):
                pixmap = QPixmap.fromImage(image)
                if not pixmap.isNull():
                    self._cover = pixmap
        if mode in ("listening", "analyzing"):
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()
        self.update()

    def set_progress(self, progress: float):
        self._progress = max(0.0, min(1.0, progress))
        self.update()

    def _advance(self):
        self._phase += 0.12
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        palette = self.palette()
        side = min(self.width(), self.height()) - 8
        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )
        radius = side * 0.22
        base = palette.color(QPalette.ColorRole.Base)
        alt = palette.color(QPalette.ColorRole.AlternateBase)
        highlight = palette.color(QPalette.ColorRole.Highlight)
        accent = palette.color(QPalette.ColorRole.HighlightedText)
        mid = palette.color(QPalette.ColorRole.Mid)

        background = QLinearGradient(rect.topLeft(), rect.bottomRight())
        start = QColor(alt)
        start.setAlpha(255)
        background.setColorAt(0.0, start)
        end = QColor(base)
        background.setColorAt(1.0, end)
        painter.setPen(QPen(QColor(mid.red(), mid.green(), mid.blue(), 130), 1))
        painter.setBrush(background)
        painter.drawRoundedRect(rect, radius, radius)

        if self._mode == "result" and self._cover is not None:
            self._paint_cover(painter, rect, radius, accent, mid)
            return

        center = rect.center()
        if self._mode in ("listening", "analyzing"):
            ring_radius = side * 0.34
            ring_rect = QRectF(
                center.x() - ring_radius,
                center.y() - ring_radius,
                ring_radius * 2,
                ring_radius * 2,
            )
            track_pen = QPen(mid, 4.0)
            track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(track_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(ring_rect)
            arc_pen = QPen(accent, 4.0)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            if self._mode == "listening":
                painter.drawArc(
                    ring_rect,
                    90 * 16,
                    int(-360 * 16 * self._progress),
                )
            else:
                start_angle = int(-self._phase * 70) * 16
                painter.drawArc(ring_rect, start_angle, 100 * 16)

        bar_color = QColor(accent)
        bar_color.setAlpha(235)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bar_color)
        bar_width = side * 0.055
        gap = side * 0.075
        count = 5
        total_width = count * bar_width + (count - 1) * gap
        left = center.x() - total_width / 2
        max_height = side * 0.30
        for index in range(count):
            if self._mode in ("listening", "analyzing"):
                wave = 0.5 + 0.5 * math.sin(
                    self._phase + index * 1.15
                )
                height = max_height * (0.28 + 0.72 * wave)
            elif self._mode == "result":
                height = max_height * (0.35 + 0.10 * math.sin(index * 0.9))
            else:
                height = max_height * (0.30 + 0.14 * abs(2 - index))
            bar_rect = QRectF(
                left + index * (bar_width + gap),
                center.y() - height / 2,
                bar_width,
                height,
            )
            painter.drawRoundedRect(
                bar_rect, bar_width / 2, bar_width / 2
            )

        if self._mode == "idle":
            halo = QColor(highlight)
            halo.setAlpha(105)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(center, side * 0.31, side * 0.31)
            painter.setBrush(accent)
            bar_color.setAlpha(255)
            painter.setBrush(bar_color)
            for index in range(count):
                height = max_height * (0.28 + 0.14 * abs(2 - index))
                bar_rect = QRectF(
                    left + index * (bar_width + gap),
                    center.y() - height / 2,
                    bar_width,
                    height,
                )
                painter.drawRoundedRect(
                    bar_rect, bar_width / 2, bar_width / 2
                )

    def _paint_cover(self, painter, rect, radius, accent, mid):
        side = min(rect.width(), rect.height()) * 0.78
        center = rect.center()
        target = QRectF(
            center.x() - side / 2,
            center.y() - side / 2,
            side,
            side,
        )
        path = QPainterPath()
        path.addRoundedRect(target, side * 0.12, side * 0.12)
        painter.save()
        painter.setClipPath(path)
        painter.drawPixmap(target.toRect(), self._cover)
        painter.restore()
        badge_radius = side * 0.11
        badge_center = target.bottomRight()
        palette = self.palette()
        badge_bg = palette.color(QPalette.ColorRole.Highlight)
        badge_ink = palette.color(QPalette.ColorRole.HighlightedText)
        painter.setPen(QPen(mid, 2))
        painter.setBrush(badge_bg)
        painter.drawEllipse(badge_center, badge_radius, badge_radius)
        pen = QPen(badge_ink, 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(
            QPointF(
                badge_center.x() - badge_radius * 0.42,
                badge_center.y(),
            ),
            QPointF(
                badge_center.x() - badge_radius * 0.08,
                badge_center.y() + badge_radius * 0.32,
            ),
        )
        painter.drawLine(
            QPointF(
                badge_center.x() - badge_radius * 0.08,
                badge_center.y() + badge_radius * 0.32,
            ),
            QPointF(
                badge_center.x() + badge_radius * 0.42,
                badge_center.y() - badge_radius * 0.30,
            ),
        )


class RecognitionDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent=parent)
        self._app = app
        self.setObjectName("recognitionDialog")
        self.setWindowTitle(t("recognition-title"))
        self.setAcceptDrops(True)
        self.setMinimumWidth(500)
        self.resize(520, 640)
        self._state = "idle"
        self._result: Optional[RecognitionResult] = None
        self._generation = 0
        self._decode_token = 0
        self._matching = False
        self._matched_song = None
        self._match_generation = 0
        self._recorder: Optional[_MicrophoneRecorder] = None
        self._decoder: Optional[_AudioFileDecoder] = None
        self._history = RecognitionHistory()
        self._signals = _RecognitionSignals(self)
        self._signals.worker_finished.connect(self._on_worker_finished)
        self._signals.worker_failed.connect(self._on_worker_failed)
        self._signals.file_decoded.connect(self._on_file_decoded)
        self._signals.file_failed.connect(self._on_file_failed)
        self._signals.cover_loaded.connect(self._on_cover_loaded)
        self._setup_ui()
        self._set_idle_ui()
        self._refresh_history()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header_title = QLabel(t("recognition-title"), self)
        header_title.setObjectName("recognitionTitle")
        header.addWidget(header_title)
        header.addStretch(1)
        layout.addLayout(header)

        subtitle = QLabel(t("recognition-subtitle"), self)
        subtitle.setObjectName("recognitionSubtitle")
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        self._visualizer = _RecognitionVisualizer(self)
        layout.addWidget(
            self._visualizer,
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        layout.addSpacing(4)

        self._title_label = QLabel(self)
        self._title_label.setObjectName("recognitionSongTitle")
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setWordWrap(True)
        layout.addWidget(self._title_label)

        self._artist_label = QLabel(self)
        self._artist_label.setObjectName("recognitionArtist")
        self._artist_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._artist_label.setWordWrap(True)
        layout.addWidget(self._artist_label)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self._primary_btn = QPushButton(t("recognition-start"), self)
        self._primary_btn.setObjectName("primaryButton")
        self._primary_btn.setMinimumHeight(36)
        self._primary_btn.clicked.connect(self._on_primary_clicked)
        self._file_btn = QPushButton(t("recognition-choose-file"), self)
        self._file_btn.setObjectName("secondaryButton")
        self._file_btn.setMinimumHeight(36)
        self._file_btn.clicked.connect(self._choose_file)
        actions.addWidget(self._primary_btn)
        actions.addWidget(self._file_btn)
        layout.addSpacing(6)
        layout.addLayout(actions)

        self._result_actions = QWidget(self)
        result_layout = QVBoxLayout(self._result_actions)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(6)

        match_layout = QHBoxLayout()
        match_layout.setContentsMargins(0, 0, 0, 0)
        match_layout.setSpacing(8)
        self._play_match_btn = QPushButton(
            t("recognition-play-match"), self._result_actions
        )
        self._play_match_btn.setObjectName("primaryButton")
        self._play_match_btn.setMinimumHeight(34)
        self._add_playlist_btn = QPushButton(
            t("recognition-add-playlist"), self._result_actions
        )
        self._add_playlist_btn.setObjectName("secondaryButton")
        self._add_playlist_btn.setMinimumHeight(34)
        match_layout.addWidget(self._play_match_btn)
        match_layout.addWidget(self._add_playlist_btn)
        match_layout.addStretch(1)
        result_layout.addLayout(match_layout)

        links_layout = QHBoxLayout()
        links_layout.setContentsMargins(0, 0, 0, 0)
        links_layout.setSpacing(4)
        self._search_btn = QPushButton(t("recognition-search"), self._result_actions)
        self._search_btn.setObjectName("secondaryButton")
        self._copy_btn = QPushButton(t("recognition-copy"), self._result_actions)
        self._copy_btn.setObjectName("linkButton")
        self._open_btn = QPushButton(
            t("recognition-open-shazam"), self._result_actions
        )
        self._open_btn.setObjectName("linkButton")
        links_layout.addWidget(self._search_btn)
        links_layout.addWidget(self._copy_btn)
        links_layout.addWidget(self._open_btn)
        links_layout.addStretch(1)
        result_layout.addLayout(links_layout)
        self._play_match_btn.clicked.connect(
            lambda: self._on_match_action("play")
        )
        self._add_playlist_btn.clicked.connect(
            lambda: self._on_match_action("add")
        )
        self._search_btn.clicked.connect(self._search_result)
        self._copy_btn.clicked.connect(self._copy_result)
        self._open_btn.clicked.connect(self._open_shazam)
        self._result_actions.hide()
        layout.addWidget(self._result_actions)

        layout.addSpacing(6)
        self._history_header = QWidget(self)
        history_header_layout = QHBoxLayout(self._history_header)
        history_header_layout.setContentsMargins(0, 0, 0, 0)
        history_header_layout.setSpacing(6)
        self._history_title = QLabel(t("recognition-history"), self)
        self._history_title.setObjectName("timerActionTitle")
        self._history_clear_btn = QPushButton(
            t("recognition-clear-history"), self._history_header
        )
        self._history_clear_btn.setObjectName("linkButton")
        self._history_export_btn = QPushButton(
            t("recognition-export-history"), self._history_header
        )
        self._history_export_btn.setObjectName("linkButton")
        self._history_import_btn = QPushButton(
            t("recognition-import-history"), self._history_header
        )
        self._history_import_btn.setObjectName("linkButton")
        history_header_layout.addWidget(self._history_title)
        history_header_layout.addStretch(1)
        history_header_layout.addWidget(self._history_import_btn)
        history_header_layout.addWidget(self._history_export_btn)
        history_header_layout.addWidget(self._history_clear_btn)
        self._history_import_btn.clicked.connect(self._import_history)
        self._history_export_btn.clicked.connect(self._export_history)
        self._history_clear_btn.clicked.connect(self._clear_history)
        layout.addWidget(self._history_header)
        self._history_list = QListWidget(self)
        self._history_list.setObjectName("recognitionHistory")
        self._history_list.setMaximumHeight(110)
        self._history_list.setAcceptDrops(False)
        self._history_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self._history_list.itemClicked.connect(self._on_history_clicked)
        self._history_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self._history_list.customContextMenuRequested.connect(
            self._on_history_menu
        )
        layout.addWidget(self._history_list)

        layout.addStretch(1)
        footer = QLabel(t("recognition-footer"), self)
        footer.setObjectName("recognitionHint")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)

    def _set_busy_ui(self, primary_text: str, primary_enabled: bool, file_enabled: bool):
        self._primary_btn.setText(primary_text)
        self._primary_btn.setEnabled(primary_enabled)
        self._file_btn.setEnabled(file_enabled)
        self._result_actions.hide()
        self._reset_match_state()

    def _set_idle_ui(self):
        self._state = "idle"
        self._result = None
        self._primary_btn.setText(t("recognition-start"))
        self._primary_btn.setEnabled(True)
        self._file_btn.setEnabled(True)
        self._result_actions.hide()
        self._title_label.setText(t("recognition-idle-title"))
        self._artist_label.setText(t("recognition-idle-description"))
        self._visualizer.set_mode("idle")
        self._reset_match_state()

    def _set_error_ui(self, title: str, message: str):
        self._state = "error"
        self._result = None
        self._primary_btn.setText(t("recognition-start"))
        self._primary_btn.setEnabled(True)
        self._file_btn.setEnabled(True)
        self._result_actions.hide()
        self._title_label.setText(title)
        self._artist_label.setText(message)
        self._visualizer.set_mode("idle")
        self._reset_match_state()

    def _reset_match_state(self):
        self._match_generation += 1
        self._matching = False
        self._matched_song = None
        self._reset_match_buttons()

    def _reset_match_buttons(self):
        if not hasattr(self, "_play_match_btn"):
            return
        self._play_match_btn.setText(t("recognition-play-match"))
        has_result = self._state == "result" and self._result is not None
        self._play_match_btn.setEnabled(has_result)
        self._add_playlist_btn.setEnabled(has_result)
        self._search_btn.setEnabled(
            has_result and bool(self._result.query)
        )
        self._copy_btn.setEnabled(has_result)
        self._open_btn.setEnabled(
            has_result and bool(self._result.web_url)
        )

    # ------------------------------------------------------------------
    # History and result display
    # ------------------------------------------------------------------
    def _refresh_history(self):
        self._history_list.clear()
        for result in self._history.items:
            text = result.title
            if result.artist:
                text += f" — {result.artist}"
            item = QListWidgetItem(text)
            item.setToolTip(result.query)
            self._history_list.addItem(item)
        has_items = bool(self._history.items)
        self._history_header.setVisible(True)
        self._history_export_btn.setVisible(has_items)
        self._history_clear_btn.setVisible(has_items)
        self._history_list.setVisible(has_items)

    def _on_history_clicked(self, item):
        row = self._history_list.row(item)
        if 0 <= row < len(self._history.items):
            self._show_result(self._history.items[row], add_history=False)

    def _on_history_menu(self, pos):
        item = self._history_list.itemAt(pos)
        if item is None:
            return
        row = self._history_list.row(item)
        menu = QMenu(self)
        delete_action = menu.addAction(
            t("recognition-delete-history-entry")
        )
        delete_action.triggered.connect(
            lambda _checked=False, index=row:
            self._remove_history_item(index)
        )
        menu.exec(self._history_list.viewport().mapToGlobal(pos))

    def _remove_history_item(self, row: int):
        if self._history.remove_at(row):
            self._refresh_history()

    def _clear_history(self):
        if not self._history.items:
            return
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            t("recognition-clear-history"),
            t("recognition-clear-history-confirm"),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            self,
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self._history.clear()
            self._refresh_history()

    def _export_history(self):
        if not self._history.items:
            return
        default_path = str(
            Path.home() / "feeluown-recognition-history.json"
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            t("recognition-export-history"),
            default_path,
            "JSON (*.json)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            count = self._history.export(path)
        except OSError as exc:
            QMessageBox.warning(
                self,
                t("recognition-export-history"),
                t("recognition-export-failed", message=exc),
            )
            return
        self._app.show_msg(
            t("recognition-exported", count=count, path=path)
        )

    def _import_history(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            t("recognition-import-history"),
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            count = self._history.import_file(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                t("recognition-import-history"),
                t("recognition-import-failed", message=exc),
            )
            return
        if count == 0:
            self._app.show_msg(t("recognition-import-empty"))
            return
        self._refresh_history()
        self._app.show_msg(t("recognition-imported", count=count))

    def _show_result(self, result: RecognitionResult, add_history: bool):
        if add_history:
            self._history.add(result)
            self._refresh_history()
        self._result = result
        self._state = "result"
        self._reset_match_state()
        self._title_label.setText(result.title)
        self._artist_label.setText(self._format_metadata(result))
        self._primary_btn.setText(t("recognition-start"))
        self._primary_btn.setEnabled(True)
        self._file_btn.setEnabled(True)
        self._result_actions.show()
        self._search_btn.setEnabled(bool(result.query))
        self._copy_btn.setEnabled(True)
        self._open_btn.setEnabled(bool(result.web_url))
        self._visualizer.set_mode("result", result.cover_data)
        if not result.cover_data and result.cover_url:
            self._load_cover_async(result)

    def _format_metadata(self, result: RecognitionResult) -> str:
        parts = []
        if result.artist:
            parts.append(result.artist)
        if result.album:
            parts.append(t("recognition-album", album=result.album))
        if result.genre:
            parts.append(result.genre)
        if result.released:
            parts.append(result.released)
        return " · ".join(parts) if parts else t("unknown")

    def _load_cover_async(self, result: RecognitionResult):
        url = result.cover_url
        if not url:
            return

        def worker():
            data = fetch_cover(url)
            if data:
                self._signals.cover_loaded.emit(result, data)

        threading.Thread(target=worker, daemon=True).start()

    def _on_cover_loaded(self, result, data):
        if result is self._result and data:
            result.cover_data = data
            self._visualizer.set_mode("result", data)

    # ------------------------------------------------------------------
    # Microphone flow
    # ------------------------------------------------------------------
    def _on_primary_clicked(self):
        if self._state == "listening":
            self._cancel_current()
            return
        if self._state in ("analyzing", "decoding"):
            return
        self._start_recording()

    def _start_recording(self):
        if not MULTIMEDIA_AVAILABLE:
            self._set_error_ui(
                t("recognition-error-title"),
                t("recognition-multimedia-unavailable"),
            )
            return
        self._generation += 1
        self._decode_token += 1
        self._result = None
        self._state = "listening"
        self._title_label.setText(
            t("recognition-listening", seconds=int(RECORD_SECONDS))
        )
        self._artist_label.setText(t("recognition-listening-hint"))
        self._set_busy_ui(
            t("recognition-cancel"), True, False
        )
        self._visualizer.set_mode("listening")
        self._visualizer.set_progress(0.0)
        recorder = _MicrophoneRecorder(RECORD_SECONDS, self)
        self._recorder = recorder
        recorder.progress.connect(self._on_recording_progress)
        recorder.finished.connect(self._on_recording_finished)
        recorder.failed.connect(self._on_recording_failed)
        recorder.start()

    def _cancel_current(self):
        self._generation += 1
        self._decode_token += 1
        if self._recorder is not None:
            self._recorder.cancel()
            self._recorder = None
        if self._decoder is not None:
            self._decoder.cancel()
            self._decoder = None
        self._set_idle_ui()

    def _on_recording_progress(self, progress: float):
        if self._state != "listening":
            return
        self._visualizer.set_progress(progress)
        remaining = max(0, int(round(RECORD_SECONDS * (1.0 - progress))))
        self._title_label.setText(
            t("recognition-listening", seconds=remaining)
        )

    def _on_recording_finished(self, pcm: bytes):
        self._recorder = None
        if self._state != "listening":
            return
        if duration_seconds(pcm) < MIN_PCM_SECONDS:
            self._set_error_ui(
                t("recognition-error-title"),
                t("recognition-short-recording"),
            )
            return
        self._start_analysis(pcm)

    def _on_recording_failed(self, message: str):
        self._recorder = None
        if self._state != "listening":
            return
        self._set_error_ui(t("recognition-error-title"), message)

    def _start_analysis(self, pcm: bytes):
        if duration_seconds(pcm) < MIN_PCM_SECONDS:
            self._set_error_ui(
                t("recognition-error-title"),
                t("recognition-short-recording"),
            )
            return
        self._generation += 1
        generation = self._generation
        self._state = "analyzing"
        self._title_label.setText(t("recognition-analyzing"))
        self._artist_label.setText(t("recognition-analyzing-hint"))
        self._set_busy_ui(t("recognition-analyzing"), False, False)
        self._visualizer.set_mode("analyzing")

        def worker():
            try:
                result = recognize_pcm(pcm)
                if result is not None and result.cover_url:
                    result.cover_data = fetch_cover(result.cover_url)
            except Exception as exc:  # noqa: BLE001
                logger.info("song recognition failed: %s", exc)
                self._signals.worker_failed.emit(generation, str(exc))
                return
            self._signals.worker_finished.emit(generation, result)

        threading.Thread(target=worker, daemon=True).start()

    def _on_worker_finished(self, generation: int, result):
        if generation != self._generation or self._state != "analyzing":
            return
        if result is None:
            self._state = "no_match"
            self._result = None
            self._title_label.setText(t("recognition-no-match"))
            self._artist_label.setText(t("recognition-no-match-hint"))
            self._primary_btn.setText(t("recognition-start"))
            self._primary_btn.setEnabled(True)
            self._file_btn.setEnabled(True)
            self._visualizer.set_mode("idle")
            return
        self._show_result(result, add_history=True)

    def _on_worker_failed(self, generation: int, message: str):
        if generation != self._generation or self._state != "analyzing":
            return
        self._set_error_ui(t("recognition-error-title"), message)

    # ------------------------------------------------------------------
    # File flow
    # ------------------------------------------------------------------
    def _choose_file(self):
        if self._state in ("listening", "analyzing", "decoding"):
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            t("recognition-choose-file"),
            "",
            t("recognition-file-filter"),
        )
        if not path:
            return
        self._start_file_decode(path)

    def _start_file_decode(self, path: str):
        self._generation += 1
        self._decode_token += 1
        token = self._decode_token
        self._pending_file_path = path
        self._result = None
        self._state = "decoding"
        self._title_label.setText(t("recognition-decoding"))
        self._artist_label.setText(path)
        self._set_busy_ui(t("recognition-decoding"), False, False)
        self._visualizer.set_mode("analyzing")

        if not MULTIMEDIA_AVAILABLE:
            self._start_external_decode(token)
            return
        decoder = _AudioFileDecoder(path, self)
        self._decoder = decoder
        decoder.finished.connect(
            lambda pcm, token=token: self._on_file_decoded(token, pcm)
        )
        decoder.failed.connect(
            lambda message, token=token: self._on_file_decode_failed(
                token, message
            )
        )
        decoder.start()

    def _on_file_decoded(self, token: int, pcm: bytes):
        if token != self._decode_token or self._state != "decoding":
            return
        self._decoder = None
        if duration_seconds(pcm) < MIN_PCM_SECONDS:
            self._set_error_ui(
                t("recognition-error-title"),
                t("recognition-file-too-short"),
            )
            return
        self._start_analysis(pcm)

    def _on_file_decode_failed(self, token: int, message: str):
        if token != self._decode_token or self._state != "decoding":
            return
        self._decoder = None
        self._start_external_decode(token)

    def _start_external_decode(self, token: int):
        path = getattr(self, "_pending_file_path", "")
        if not path:
            self._set_error_ui(
                t("recognition-error-title"),
                t("recognition-file-decode-failed"),
            )
            return

        def worker():
            try:
                pcm = _decode_with_external_tools(path)
            except Exception as exc:  # noqa: BLE001
                logger.info("audio file decode failed: %s", exc)
                self._signals.file_failed.emit(token, str(exc))
            else:
                self._signals.file_decoded.emit(token, pcm)

        threading.Thread(target=worker, daemon=True).start()

    def _on_file_failed(self, token: int, message: str):
        if token != self._decode_token or self._state != "decoding":
            return
        self._set_error_ui(
            t("recognition-error-title"),
            t("recognition-file-decode-failed-message", message=message),
        )

    # ------------------------------------------------------------------
    # Result actions
    # ------------------------------------------------------------------
    def _on_match_action(self, action: str):
        result = self._result
        if (
            result is None
            or self._state != "result"
            or self._matching
        ):
            return
        if self._matched_song is not None:
            self._handle_matched_song(action, self._matched_song)
            return
        self._match_generation += 1
        generation = self._match_generation
        self._matching = True
        self._play_match_btn.setEnabled(False)
        self._add_playlist_btn.setEnabled(False)
        self._search_btn.setEnabled(False)
        self._copy_btn.setEnabled(False)
        self._open_btn.setEnabled(False)
        self._play_match_btn.setText(t("recognition-matching"))
        self._app.show_msg(t("recognition-matching-msg"))
        try:
            run_afn(self._match_song, generation, action, result)
        except RuntimeError as exc:
            logger.warning("cannot start matching task: %s", exc)
            self._matching = False
            self._reset_match_buttons()
            self._app.show_msg(
                t("recognition-search-failed", message=str(exc))
            )

    async def _match_song(self, generation: int, action: str, result):
        source_in = self._app.browser.local_storage.get(KeySourceIn, None)
        if isinstance(source_in, str):
            source_in = [
                item for item in source_in.split(",") if item
            ]
        try:
            song, score = await find_best_song(
                self._app.library, result, source_in=source_in
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("matching recognized song failed")
            if generation == self._match_generation:
                self._matching = False
                self._reset_match_buttons()
                self._app.show_msg(
                    t("recognition-search-failed", message=str(exc))
                )
            return
        if generation != self._match_generation:
            return
        logger.info("recognition match score %.2f", score)
        self._matching = False
        if result is not self._result or self._state != "result":
            self._reset_match_buttons()
            return
        if song is None:
            self._reset_match_buttons()
            self._app.show_msg(t("recognition-no-match-provider"))
            return
        self._matched_song = song
        self._reset_match_buttons()
        self._handle_matched_song(action, song)

    def _handle_matched_song(self, action: str, song):
        if action == "play":
            self._play_matched_song(song)
        else:
            self._show_playlist_menu(song)

    def _play_matched_song(self, song):
        title = (
            getattr(song, "title", "")
            or getattr(song, "title_display", "")
        )
        artist = (
            getattr(song, "artists_name", "")
            or getattr(song, "artists_name_display", "")
        )
        self._app.playlist.play_model(song)
        self._app.show_msg(
            t("recognition-play-started", title=title, artist=artist)
        )
        self.hide()

    def _show_playlist_menu(self, song):
        try:
            collections = list(self._app.coll_mgr.user_collections())
        except AttributeError:
            collections = []
        if not collections:
            create_playlist(self._app, self, songs=[song])
            return
        menu = QMenu(self)
        for collection in collections:
            action = menu.addAction(collection.name)
            action.triggered.connect(
                lambda _checked=False, coll=collection:
                add_song_to_playlist(self._app, coll, song)
            )
        menu.addSeparator()
        new_action = menu.addAction(t("playlist-new-and-add"))
        new_action.triggered.connect(
            lambda _checked=False:
            create_playlist(self._app, self, songs=[song])
        )
        menu.exec(
            self._add_playlist_btn.mapToGlobal(
                QPoint(0, self._add_playlist_btn.height())
            )
        )

    def _search_result(self):
        result = self._result
        if result is None:
            return
        self._app.browser.goto(page="/search", query={"q": result.query})
        self.hide()

    def _copy_result(self):
        result = self._result
        if result is None:
            return
        text = result.query
        if result.web_url:
            text += f"\n{result.web_url}"
        QGuiApplication.clipboard().setText(text)
        self._app.show_msg(t("recognition-copied"))

    def _open_shazam(self):
        result = self._result
        if result is None or not result.web_url:
            return
        QDesktopServices.openUrl(QUrl(result.web_url))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def _can_accept_drop(self) -> bool:
        return self._state not in ("listening", "analyzing", "decoding")

    def dragEnterEvent(self, event):
        if (
            self._can_accept_drop()
            and _local_path_from_mime(event.mimeData()) is not None
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        path = _local_path_from_mime(event.mimeData())
        if path is None or not self._can_accept_drop():
            event.ignore()
            return
        event.acceptProposedAction()
        self._start_file_decode(path)

    def showEvent(self, event):
        super().showEvent(event)

    def closeEvent(self, event):
        if self._matching:
            self._match_generation += 1
            self._matching = False
            self._reset_match_buttons()
        if self._state in ("listening", "analyzing", "decoding"):
            self._generation += 1
            self._decode_token += 1
            if self._recorder is not None:
                self._recorder.cancel()
                self._recorder = None
            if self._decoder is not None:
                self._decoder.cancel()
                self._decoder = None
            self._set_idle_ui()
        super().closeEvent(event)

    def reject(self):
        self.close()
