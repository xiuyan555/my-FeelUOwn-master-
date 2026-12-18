# -*- coding: utf-8 -*-

from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtGui import QGuiApplication, QPalette, QColor
from feeluown.gui.accent import (
    ACCENTS,
    DEFAULT_ACCENT,
    accent_palette,
    build_accent_qss,
)
from feeluown.gui.helpers import get_qapp

if TYPE_CHECKING:
    from feeluown.app.gui_app import GuiApp

logger = logging.getLogger(__name__)


Auto = AUTO = "auto"
Dark = DARK = "dark"
Light = LIGHT = "light"
MacOSDark = MACOS_DARK = "macos_dark"  # for Linux/Windows Users

# Themes that are worth exposing to users in the UI.  ``macos_dark`` is kept
# for backward compatibility with existing configuration files.
UI_THEMES = (AUTO, LIGHT, DARK)
VALID_THEMES = (AUTO, LIGHT, DARK, MacOSDark)

LIGHT_COLORS = {
    "Window": "#f5f7fb",
    "WindowText": "#233047",
    "Base": "#ffffff",
    "AlternateBase": "#f6f8fc",
    "Text": "#233047",
    "Button": "#edf2f8",
    "ButtonText": "#233047",
    "BrightText": "#ffffff",
    "Highlight": "#dce9ff",
    "HighlightedText": "#245dc9",
    "Link": "#346de0",
    "LinkVisited": "#745bc0",
    "ToolTipBase": "#ffffff",
    "ToolTipText": "#233047",
    "PlaceholderText": "#8995a8",
    "Mid": "#d7dfeb",
    "Midlight": "#e8edf5",
    "Light": "#ffffff",
    "Dark": "#aab7ca",
    "Shadow": "#b9c4d4",
}

DARK_COLORS = {
    "Window": "#141821",
    "WindowText": "#e6edf7",
    "Base": "#1b202b",
    "AlternateBase": "#202634",
    "Text": "#e6edf7",
    "Button": "#242c3a",
    "ButtonText": "#e6edf7",
    "BrightText": "#ffffff",
    "Highlight": "#2c4a7a",
    "HighlightedText": "#dbe9ff",
    "Link": "#7cb0ff",
    "LinkVisited": "#b39ddb",
    "ToolTipBase": "#222a38",
    "ToolTipText": "#e6edf7",
    "PlaceholderText": "#8390a5",
    "Mid": "#3b4658",
    "Midlight": "#2a3342",
    "Light": "#354052",
    "Dark": "#0f131b",
    "Shadow": "#070a0f",
}

Roles = [
    "AlternateBase",
    "Background",
    "Base",
    "BrightText",
    "Button",
    "ButtonText",
    "Dark",
    "Foreground",
    "Highlight",
    "HighlightedText",
    "Light",
    "Link",
    "LinkVisited",
    "Mid",
    "Midlight",
    "NoRole",
    "PlaceholderText",
    "Shadow",
    "Text",
    "ToolTipBase",
    "ToolTipText",
    "Window",
    "WindowText",
]

Groups = ["Disabled", "Active", "Inactive"]


def read_resource(filename):
    filepath = os.path.abspath(__file__)
    dirname = os.path.dirname(filepath)
    qssfilepath = os.path.join(dirname, "assets/themes/{}".format(filename))
    with open(qssfilepath, encoding="UTF-8") as f:
        s = f.read()
    return s


class ThemeManager(QObject):
    """Colors and styles manager.

    Themes are applied at runtime through the toolbar or settings dialog.
    ``theme`` is the currently effective (resolved) theme, while
    ``requested_theme`` can be ``auto``.
    """

    theme_changed = pyqtSignal(str)

    def __init__(self, app: GuiApp, parent=None):
        super().__init__(parent=parent)
        self._app = app
        self.theme = None
        self.requested_theme = AUTO
        self.accent = DEFAULT_ACCENT
        self._loading = False
        self._fallback_palette = QPalette()

    def initialize(self):
        self._fallback_palette = QPalette(get_qapp().palette())
        # XXX: I don't know why we should autoload twice
        # to make it work well on Linux(GNOME)
        self.autoload()
        self._app.started.connect(self._reload_current_theme, weak=False)
        qapp = get_qapp()
        qapp.paletteChanged.connect(self.on_palette_changed)
        try:
            qapp.styleHints().colorSchemeChanged.connect(
                self.on_color_scheme_changed
            )
        except (AttributeError, TypeError):
            pass

    def _reload_current_theme(self, *_):
        self.load_theme(self.requested_theme)

    def on_palette_changed(self, palette: QPalette):
        if self._loading:
            return
        if self.requested_theme == AUTO:
            self.load_theme(AUTO)

    def on_color_scheme_changed(self, _scheme):
        if self._loading:
            return
        if self.requested_theme == AUTO:
            self.load_theme(AUTO)

    def autoload(self):
        accent = getattr(self._app.config, "ACCENT", DEFAULT_ACCENT)
        if accent in ACCENTS:
            self.accent = accent
        theme = self._app.config.THEME
        if theme not in VALID_THEMES:
            theme = AUTO
        self.load_theme(theme)

    def set_theme(self, theme: str) -> None:
        """Switch to *theme* and update all affected widgets immediately."""
        if theme not in VALID_THEMES:
            raise ValueError(f"unknown theme: {theme}")
        self.load_theme(theme)

    def set_accent(self, accent: str) -> None:
        """Change the accent color without changing the light/dark mode."""
        if accent not in ACCENTS:
            raise ValueError(f"unknown accent: {accent}")
        if accent == self.accent:
            return
        self.accent = accent
        self.load_theme(self.requested_theme)

    def load_theme(self, theme):
        if theme not in VALID_THEMES:
            theme = LIGHT
        self._loading = True
        try:
            actual = self.guess_system_theme() if theme == AUTO else theme
            if actual == DARK:
                self.load_dark()
            elif actual == MacOSDark:
                self.load_macos_dark()
            else:
                actual = LIGHT
                self.load_light()
            self.requested_theme = theme
            self.theme = actual
        finally:
            self._loading = False
        self.theme_changed.emit(actual)

    # ------------------------------------------------------------------
    # System theme detection
    # ------------------------------------------------------------------
    def guess_theme_by_palette(self, palette):
        bg_color = palette.color(QPalette.ColorRole.Window)
        if bg_color.lightness() > 150:
            return LIGHT
        return DARK

    def guess_system_theme(self):
        try:
            scheme = QGuiApplication.styleHints().colorScheme()
        except AttributeError:
            scheme = None
        if scheme == Qt.ColorScheme.Dark:
            return DARK
        if scheme == Qt.ColorScheme.Light:
            return LIGHT
        return self.guess_theme_by_palette(self._fallback_palette)

    # ------------------------------------------------------------------
    # Built-in themes
    # ------------------------------------------------------------------
    def _apply_palette(
        self,
        colors,
        disabled_text="#96a1b1",
        theme_actual=LIGHT,
    ):
        qapp = get_qapp()
        palette = QPalette(qapp.palette())
        for role_name, value in colors.items():
            role = getattr(QPalette.ColorRole, role_name, None)
            if role is not None:
                palette.setColor(role, QColor(value))
        for role in (
            QPalette.ColorRole.Text,
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.ButtonText,
        ):
            palette.setColor(
                QPalette.ColorGroup.Disabled, role, QColor(disabled_text)
            )
        if self.accent != DEFAULT_ACCENT:
            for role_name, value in accent_palette(
                theme_actual, self.accent
            ).items():
                palette.setColor(
                    getattr(QPalette.ColorRole, role_name),
                    QColor(value),
                )
        qapp.setPalette(palette)
        self._app.setPalette(palette)

    def _apply_qss(self, filename, theme_actual):
        common = read_resource("common.qss")
        theme_qss = read_resource(filename)
        accent_qss = build_accent_qss(theme_actual, self.accent)
        if accent_qss:
            theme_qss += "\n" + accent_qss
        get_qapp().setStyleSheet(common + "\n" + theme_qss)

    def load_light(self):
        self._apply_palette(LIGHT_COLORS, theme_actual=LIGHT)
        self._apply_qss("light.qss", LIGHT)

    def load_dark(self):
        self._apply_palette(
            DARK_COLORS, disabled_text="#69758a", theme_actual=DARK
        )
        self._apply_qss("dark.qss", DARK)

    def load_macos_dark(self):
        """
        So many DEs on Linux! To make it compatible, we give them macOS
        dark theme colors!

        Users can also design a theme colors by themselves, we provide
        dump_colors/load_colors function for convenience.
        """
        content = read_resource("macos_dark.colors")
        colors = json.loads(content)
        try:
            get_qapp().paletteChanged.disconnect(self.on_palette_changed)
        except TypeError:
            pass
        palette = load_colors(colors)
        if self.accent != DEFAULT_ACCENT:
            palette = QPalette(palette)
            for role_name, value in accent_palette(
                DARK, self.accent
            ).items():
                palette.setColor(
                    getattr(QPalette.ColorRole, role_name),
                    QColor(value),
                )
            get_qapp().setPalette(palette)
        self._app.setPalette(palette)
        self._apply_qss("dark.qss", DARK)
        get_qapp().paletteChanged.connect(self.on_palette_changed)

    def get_pressed_color(self):
        """pressed color for button-like widgets."""
        if self.theme in (DARK, MacOSDark):
            return "#3e3e3e"
        return "#DDD"

    def get_icon(self, name):
        """get icon by name, similar to QIcon.fromTheme"""
        theme_kind = self.theme or self.guess_system_theme()
        if name == "tray":
            if theme_kind in (DARK, MacOSDark):
                return "icons:tray-dark.png"
            return "icons:tray-light.png"
        return None


def dump_colors():
    json_ = defaultdict(dict)  # type: ignore[var-annotated]
    palette = QGuiApplication.palette()
    for group_attr in Groups:
        group = getattr(QPalette.ColorGroup, group_attr)
        for role_attr in Roles:
            role = getattr(QPalette.ColorRole, role_attr)
            json_[group_attr][role_attr] = palette.color(group, role).name()
    return json_


def load_colors(colors):
    palette = QGuiApplication.palette()
    for group_attr, value in colors.items():
        for role_attr, color_name in value.items():
            try:
                role = getattr(QPalette.ColorRole, role_attr)
                group = getattr(QPalette.ColorGroup, group_attr)
                palette.setColor(group, role, QColor(color_name))
            except AttributeError:
                pass
    QGuiApplication.setPalette(palette)
    return palette
