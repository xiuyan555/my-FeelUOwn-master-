from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QWidget,
    QCheckBox,
    QVBoxLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QLineEdit,
    QLabel,
    QComboBox,
)

from feeluown.i18n import t
from feeluown.gui.accent import (
    ACCENTS,
    ACCENT_LABEL_KEYS,
    DEFAULT_ACCENT,
)
from feeluown.gui.theme import AUTO, DARK, LIGHT, MacOSDark
from feeluown.gui.widgets.magicbox import KeySourceIn
from feeluown.gui.widgets.header import MidHeader
from feeluown.gui.components import LyricButton, NetworkStatusButton, WatchButton


class _ProviderCheckBox(QCheckBox):
    def set_identifier(self, identifier):
        self.identifier = identifier  # pylint: disable=W0201


class SearchProvidersFilter(QWidget):
    checked_btn_changed = pyqtSignal(list)

    def __init__(self, providers):
        super().__init__()
        self.providers = providers

        self._btns = []
        self._layout = QHBoxLayout(self)

        for provider in self.providers:
            btn = _ProviderCheckBox(provider.name, self)
            btn.set_identifier(provider.identifier)
            btn.clicked.connect(self.on_btn_clicked)
            self._layout.addWidget(btn)
            self._btns.append(btn)

        # HELP: we add spacing between checkboxes because they
        # will overlay each other on macOS by default. Why?
        self._layout.setSpacing(10)
        self._layout.addStretch(0)

    def get_checked_providers(self):
        identifiers = []
        for btn in self._btns:
            if btn.isChecked():
                identifiers.append(btn.identifier)
        return identifiers

    def set_checked_providers(self, providers):
        for provider in providers:
            for btn in self._btns:
                if provider == btn.identifier:
                    btn.setChecked(True)
                    break

    def on_btn_clicked(self, _):
        self.checked_btn_changed.emit(self.get_checked_providers())


class PlayerSettings(QWidget):
    def __init__(self, app, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._app = app
        self.lyric_btn = LyricButton(app, height=16)
        self.watch_btn = WatchButton(app, height=16)

        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.lyric_btn)
        btn_layout.addWidget(self.watch_btn)
        btn_layout.addStretch(0)

        standby_label = QLabel(t("standby-providers-label"))
        self.standby_edit = QLineEdit(self)
        self.standby_edit.setPlaceholderText(t("standby-providers-placeholder"))
        self._refresh_standby_edit()
        self.standby_edit.editingFinished.connect(self._on_standby_editing_finished)

        standby_layout = QHBoxLayout()
        standby_layout.addWidget(standby_label)
        standby_layout.addWidget(self.standby_edit)

        self._layout = QVBoxLayout(self)
        self._layout.addLayout(btn_layout)
        self._layout.addLayout(standby_layout)
        self._layout.setSpacing(5)
        self._layout.setContentsMargins(0, 0, 0, 0)

    def _refresh_standby_edit(self):
        val = self._app.config.PROVIDERS_STANDBY
        if val is None:
            self.standby_edit.setText("*")
        else:
            self.standby_edit.setText(",".join(val))

    def _on_standby_editing_finished(self):
        text = self.standby_edit.text().strip()
        if not text:
            self._app.config.PROVIDERS_STANDBY = []
            self._app.library.set_providers_standby([])
        elif text == "*":
            self._app.config.PROVIDERS_STANDBY = None
            self._app.library.set_providers_standby(None)
        else:
            providers = [p.strip() for p in text.split(",") if p.strip()]
            self._app.config.PROVIDERS_STANDBY = providers
            self._app.library.set_providers_standby(providers)


class NetworkSettings(QWidget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.network_status_button = NetworkStatusButton()
        self._layout = QHBoxLayout(self)
        self._layout.addWidget(self.network_status_button)
        self._layout.addStretch(0)


class ThemeSettings(QWidget):
    """Theme selector shown in the settings dialog."""

    THEMES = (AUTO, LIGHT, DARK)
    LABEL_KEYS = {
        AUTO: "theme-auto",
        LIGHT: "theme-light",
        DARK: "theme-dark",
    }

    def __init__(self, app, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._app = app
        self.combo = QComboBox(self)
        for theme in self.THEMES:
            self.combo.addItem(t(self.LABEL_KEYS[theme]), theme)
        self.accent_combo = QComboBox(self)
        for accent in ACCENTS:
            self.accent_combo.addItem(
                t(ACCENT_LABEL_KEYS[accent]), accent
            )
        self._sync()
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        self.accent_combo.currentIndexChanged.connect(
            self._on_accent_changed
        )
        self._app.theme_mgr.theme_changed.connect(self._on_theme_changed)

        hint = QLabel(t("settings-theme-desc"), self)
        hint.setWordWrap(True)
        theme_row = QHBoxLayout()
        theme_row.addWidget(self.combo)
        theme_row.addWidget(hint, 1)
        accent_row = QHBoxLayout()
        accent_label = QLabel(t("settings-accent"), self)
        accent_row.addWidget(accent_label)
        accent_row.addWidget(self.accent_combo)
        accent_row.addStretch(1)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.addLayout(theme_row)
        self._layout.addLayout(accent_row)

    def _sync(self, *_):
        current = self._app.theme_mgr.requested_theme
        if current == MacOSDark:
            current = DARK
        index = self.combo.findData(current)
        if index >= 0:
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(index)
            self.combo.blockSignals(False)
        accent = getattr(
            self._app.theme_mgr, "accent", DEFAULT_ACCENT
        )
        accent_index = self.accent_combo.findData(accent)
        if accent_index >= 0:
            self.accent_combo.blockSignals(True)
            self.accent_combo.setCurrentIndex(accent_index)
            self.accent_combo.blockSignals(False)

    def _on_index_changed(self, index):
        theme = self.combo.itemData(index)
        if theme:
            self._app.theme_mgr.set_theme(theme)

    def _on_theme_changed(self, _theme):
        self._sync()

    def _on_accent_changed(self, index):
        accent = self.accent_combo.itemData(index)
        if accent:
            self._app.theme_mgr.set_accent(accent)


class AISettings(QWidget):
    def __init__(self, app, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self._app = app
        self._prompt_editor = QPlainTextEdit(self)
        self._save_btn = QPushButton(t("save-config"), self)

        self._layout = QHBoxLayout(self)
        self._layout.addWidget(self._prompt_editor)
        self._layout.addWidget(self._save_btn)
        self._prompt_editor.setPlainText(self._app.config.AI_RADIO_PROMPT)
        self._prompt_editor.setMaximumHeight(96)

        self._save_btn.clicked.connect(self.save_prompt)

    def save_prompt(self):
        self._app.config.AI_RADIO_PROMPT = self._prompt_editor.toPlainText()


class SettingsDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent=parent)
        self._app = app

        self.setWindowTitle(t("app-config"))
        self.render()

    def render(self):
        source_in_str = self._app.browser.local_storage.get(KeySourceIn)
        if source_in_str is not None:
            source_in = source_in_str.split(",")
        else:
            source_in = [p.identifier for p in self._app.library.list()]
        toolbar = SearchProvidersFilter(self._app.library.list())
        toolbar.set_checked_providers(source_in)
        toolbar.checked_btn_changed.connect(self.update_source_in)

        self._layout = QVBoxLayout(self)
        self._layout.addWidget(MidHeader(t("search-providers")))
        self._layout.addWidget(toolbar)
        self._layout.addWidget(MidHeader(t("settings-theme")))
        self._layout.addWidget(ThemeSettings(self._app, self))
        self._layout.addWidget(MidHeader(t("ai-radio-prompt")))
        self._layout.addWidget(AISettings(self._app))
        self._layout.addWidget(MidHeader(t("network")))
        network_settings = NetworkSettings()
        self.network_status_button = network_settings.network_status_button
        self._layout.addWidget(network_settings)
        self._layout.addWidget(MidHeader(t("player")))
        self._layout.addWidget(PlayerSettings(self._app))
        self._layout.addStretch(0)

    def update_source_in(self, source_in):
        self._app.browser.local_storage[KeySourceIn] = ",".join(source_in)
