from types import SimpleNamespace

from PyQt6.QtCore import Qt
from PyQt6.QtCore import QMimeData, QUrl

from feeluown.gui.base_renderer import TabBarRendererMixin
from feeluown.gui.components.recognition import _local_path_from_mime
from feeluown.gui.widgets.feature_btns import (
    MicrophoneButton,
    ThemeButton,
    TimerButton,
)


def test_feature_buttons_accept_keyboard_focus(qapp):
    for button_cls in (TimerButton, ThemeButton, MicrophoneButton):
        button = button_cls(length=30)
        button.setFocus()
        assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus


def test_recognition_local_path_from_mime(tmp_path, qapp):
    audio_path = tmp_path / "song.wav"
    audio_path.write_bytes(b"not-really-audio")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(audio_path))])
    assert _local_path_from_mime(mime) == str(audio_path)
    assert _local_path_from_mime(QMimeData()) is None


def test_tabbar_renderer_uses_page_tabbar(qapp):
    class DummyRightPanel:
        def __init__(self):
            self.tabbar = None

        def set_page_tabbar(self, tabbar):
            self.tabbar = tabbar

    class DummyRenderer(TabBarRendererMixin):
        def __init__(self, app):
            self._app = app
            self.tabs = [("歌曲",), ("专辑",)]
            self.tab_index = 0

        def render_by_tab_index(self, index):
            pass

    panel = DummyRightPanel()
    app = SimpleNamespace(ui=SimpleNamespace(right_panel=panel))
    renderer = DummyRenderer(app)
    renderer.render_tab_bar()
    assert panel.tabbar is not None
    assert panel.tabbar.count() == 2
