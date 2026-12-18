import asyncio
import types
from types import SimpleNamespace

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QWidget

from feeluown.gui.base_renderer import TabBarRendererMixin
from feeluown.gui.components.search import (
    SearchPageTabController,
    SearchResultRenderer,
    Tabs,
)
from feeluown.gui.uimain.page_view import RightPanel
from feeluown.gui.widgets.magicbox import KeyType
from feeluown.library import SearchType


class DummyRightPanel:
    def __init__(self):
        self.tabbars = []

    def set_page_tabbar(self, tabbar):
        self.tabbars.append(tabbar)


class DummyBrowser:
    def __init__(self):
        self.local_storage = {}
        self.calls = []

    def goto(self, **kwargs):
        self.calls.append(kwargs)


def test_search_page_creates_one_shared_tabbar(qapp):
    right_panel = DummyRightPanel()
    browser = DummyBrowser()
    app = SimpleNamespace(
        ui=SimpleNamespace(right_panel=right_panel),
        browser=browser,
    )
    controller = SearchPageTabController(app, "hello", 0)

    controller.render_tab_bar()

    assert len(right_panel.tabbars) == 1
    tabbar = right_panel.tabbars[0]
    assert tabbar.count() == len(Tabs)
    assert tabbar.currentIndex() == 0

    # Clicking the playlists tab should navigate the whole search page,
    # without requiring each provider result to own a tab bar.
    tabbar.tabBarClicked.emit(3)
    assert browser.local_storage[KeyType] == SearchType.pl.value
    assert browser.calls[-1]["page"] == "/search"
    assert browser.calls[-1]["query"] == {
        "q": "hello",
        "type": SearchType.pl.value,
    }

    tabbar.deleteLater()


def test_search_result_renderer_does_not_replace_page_tabbar(qapp):
    right_panel = DummyRightPanel()
    app = SimpleNamespace(ui=SimpleNamespace(right_panel=right_panel))
    renderer = SearchResultRenderer("hello", 0)
    renderer._app = app

    asyncio.run(renderer.render())

    assert not issubclass(SearchResultRenderer, TabBarRendererMixin)
    assert right_panel.tabbars == []


def test_clear_page_tabbar_waits_for_mouse_release(qapp, monkeypatch):
    # Exercise the removal logic without constructing the full RightPanel.
    panel = SimpleNamespace()
    panel._page_tabbar = QWidget()
    panel._page_tabbar_layout = QHBoxLayout(panel._page_tabbar)
    panel._delete_tabbar_later = types.MethodType(
        RightPanel._delete_tabbar_later, panel
    )

    tabbar = QWidget(panel._page_tabbar)
    panel._page_tabbar_layout.addWidget(tabbar)
    destroyed = []
    tabbar.destroyed.connect(lambda *_: destroyed.append(True))

    monkeypatch.setattr(
        QApplication,
        "mouseButtons",
        staticmethod(lambda: Qt.MouseButton.LeftButton),
    )
    RightPanel.clear_page_tabbar(panel)
    QApplication.processEvents()
    assert destroyed == []

    monkeypatch.setattr(
        QApplication,
        "mouseButtons",
        staticmethod(lambda: Qt.MouseButton.NoButton),
    )
    QTest.qWait(150)
    assert destroyed == [True]
