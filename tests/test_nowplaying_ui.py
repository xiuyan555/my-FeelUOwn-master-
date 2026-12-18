from PyQt6.QtCore import QSize
from PyQt6.QtGui import (
    QColor,
    QImage,
    QPalette,
    QStandardItem,
    QStandardItemModel,
)
from PyQt6.QtWidgets import QTabBar

from feeluown.debug import mock_app
from feeluown.gui.components.nowplaying import (
    NowplayingCommentListView,
    NowplayingSimilarSongsView,
)
from feeluown.gui.uimain.nowplaying_overlay import NowplayingOverlay


def test_extract_ambient_color(qapp):
    image = QImage(2, 2, QImage.Format.Format_RGB32)
    image.fill(QColor(200, 100, 50))
    color = NowplayingOverlay._extract_ambient_color(image)
    assert (color.red(), color.green(), color.blue()) == (200, 100, 50)
    assert NowplayingOverlay._extract_ambient_color(None) is None


def test_nowplaying_overlay_is_opaque_and_has_builtin_tabs(qapp):
    with mock_app() as app:
        app.size.return_value = QSize(800, 600)
        app.live_lyric.current_lyrics = (None, None)
        overlay = NowplayingOverlay(app)
        overlay.show()
        qapp.processEvents()

        assert overlay.autoFillBackground() is True
        assert overlay.tabbar.shape() == QTabBar.Shape.RoundedNorth
        assert overlay._details.objectName() == "modernPlayerDetails"
        assert overlay.player_panel.return_btn.isVisible()
        assert overlay.lyric_view._empty_label.isVisible()

        image = overlay.grab().toImage()
        expected = overlay.palette().color(
            QPalette.ColorRole.Window
        ).name()
        assert image.pixelColor(4, 4).name() == expected

        overlay.lyric_view.set_lyric(None)
        assert overlay.lyric_view._empty_label.isVisible()
        overlay.hide()


def test_comment_placeholder_tracks_model_rows(qapp):
    with mock_app() as app:
        view = NowplayingCommentListView(app)
        model = QStandardItemModel()
        view.setModel(model)
        assert not view._empty_label.isHidden()
        model.appendRow(QStandardItem("comment"))
        assert view._empty_label.isHidden()
        model.removeRow(0)
        assert not view._empty_label.isHidden()


def test_similar_songs_placeholder_tracks_model_rows(qapp):
    with mock_app() as app:
        view = NowplayingSimilarSongsView(app)
        model = QStandardItemModel()
        view.setModel(model)
        assert not view._empty_label.isHidden()
        model.appendRow(QStandardItem("song"))
        assert view._empty_label.isHidden()
        model.removeRow(0)
        assert not view._empty_label.isHidden()
