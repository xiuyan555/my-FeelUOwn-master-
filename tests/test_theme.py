from types import SimpleNamespace

import pytest
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QWidget

from feeluown.gui.accent import ACCENTS, build_accent_qss
from feeluown.gui.theme import ThemeManager


class FakeApp(QWidget):
    pass


class ConfigFakeApp(FakeApp):
    config = SimpleNamespace(THEME="light", ACCENT="violet")


def test_all_accents_generate_qss():
    for theme in ("light", "dark"):
        for accent in ACCENTS:
            qss = build_accent_qss(theme, accent)
            if accent == "blue":
                assert qss == ""
            else:
                assert "Accent color overlay" in qss


def test_accent_switching_light_and_dark(qapp):
    app = FakeApp()
    original_qss = qapp.styleSheet()
    original_palette = QPalette(qapp.palette())
    try:
        manager = ThemeManager(app)
        manager.load_theme("light")
        assert manager.theme == "light"

        manager.set_accent("violet")
        qss = qapp.styleSheet()
        assert manager.accent == "violet"
        assert "#7c5cd6" in qss
        assert "Accent color overlay" in qss

        manager.set_theme("dark")
        dark_qss = qapp.styleSheet()
        assert manager.theme == "dark"
        assert manager.accent == "violet"
        assert "#a38bf0" in dark_qss
        assert "Accent color overlay" in dark_qss

        manager.set_accent("blue")
        assert manager.accent == "blue"
        assert "Accent color overlay" not in qapp.styleSheet()
        with pytest.raises(ValueError):
            manager.set_accent("not-a-color")
    finally:
        qapp.setStyleSheet(original_qss)
        qapp.setPalette(original_palette)


def test_accent_config_is_used_by_autoload(qapp):
    app = ConfigFakeApp()
    original_qss = qapp.styleSheet()
    original_palette = QPalette(qapp.palette())
    try:
        manager = ThemeManager(app)
        manager.autoload()
        assert manager.theme == "light"
        assert manager.accent == "violet"
        assert "#7c5cd6" in qapp.styleSheet()
    finally:
        qapp.setStyleSheet(original_qss)
        qapp.setPalette(original_palette)
