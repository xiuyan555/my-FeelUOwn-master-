"""Shared prompt-based actions for local playlist management."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Optional

from PyQt6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from feeluown.collection import CollectionAlreadyExists
from feeluown.collection import Collection
from feeluown.i18n import t

logger = logging.getLogger(__name__)


def _warn(parent, title: str, message: str) -> None:
    QMessageBox.warning(parent, title, message)


def create_playlist(
    app,
    parent=None,
    songs: Optional[Iterable] = None,
    prompt_title: Optional[str] = None,
) -> Optional[Collection]:
    """Prompt for a title, create a local playlist, optionally add songs."""
    parent = parent or app
    title, accepted = QInputDialog.getText(
        parent,
        prompt_title or t("playlist-new-title"),
        t("playlist-name-prompt"),
    )
    if not accepted:
        return None
    title = (title or "").strip()
    if not title:
        _warn(parent, t("warn"), t("playlist-empty-title"))
        return None
    try:
        collection = app.coll_mgr.create_playlist(title)
    except CollectionAlreadyExists:
        _warn(parent, t("warn"), t("playlist-title-exists", title=title))
        return None
    except (ValueError, OSError) as exc:
        _warn(parent, t("warn"), t("playlist-save-failed", message=exc))
        return None

    song_list = list(songs) if songs else []
    if song_list:
        # Collection.add prepends each item.  Add in reverse order so the
        # resulting playlist keeps the queue order the user just saved.
        for song in reversed(song_list):
            try:
                collection.add(song)
            except Exception:  # noqa: BLE001 - one bad model must not abort
                logger.exception("failed to add a song to new playlist")
    app.coll_mgr.refresh()
    if song_list:
        app.show_msg(
            t(
                "playlist-save-succ",
                count=len(song_list),
                title=title,
            )
        )
    else:
        app.show_msg(t("playlist-created", title=title))
    return collection


def rename_playlist(app, collection: Collection, parent=None) -> bool:
    parent = parent or app
    title, accepted = QInputDialog.getText(
        parent,
        t("playlist-rename"),
        t("playlist-rename-prompt"),
        text=collection.name,
    )
    if not accepted:
        return False
    title = (title or "").strip()
    if not title:
        _warn(parent, t("warn"), t("playlist-empty-title"))
        return False
    if title == collection.name:
        return False
    try:
        app.coll_mgr.rename_playlist(collection, title)
    except CollectionAlreadyExists:
        _warn(parent, t("warn"), t("playlist-title-exists", title=title))
        return False
    except (ValueError, OSError) as exc:
        _warn(parent, t("warn"), t("playlist-save-failed", message=exc))
        return False
    app.coll_mgr.refresh()
    app.show_msg(t("playlist-renamed", title=title))
    return True


def delete_playlist(app, collection: Collection, parent=None) -> bool:
    parent = parent or app
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        t("info"),
        t("playlist-delete-confirm", title=collection.name),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        parent,
    )
    box.setDefaultButton(QMessageBox.StandardButton.No)
    if box.exec() != QMessageBox.StandardButton.Yes:
        return False
    try:
        app.coll_mgr.remove(collection)
    except OSError as exc:
        _warn(parent, t("error"), t("playlist-save-failed", message=exc))
        return False
    app.coll_mgr.refresh()
    app.show_msg(t("playlist-deleted", title=collection.name))
    return True


def add_song_to_playlist(app, collection: Collection, song) -> bool:
    """Add *song* to *collection*.  Return True when a new item was added."""
    if song in collection.models:
        app.show_msg(t("playlist-add-existing", title=collection.name))
        return False
    try:
        collection.add(song)
    except Exception as exc:  # noqa: BLE001
        logger.exception("failed to add song to local playlist")
        app.show_msg(
            t("playlist-add-failed", title=collection.name)
        )
        logger.debug("playlist add error: %s", exc)
        return False
    app.show_msg(t("playlist-add-succ", title=collection.name))
    return True


def import_playlist(app, parent=None) -> Optional[Collection]:
    parent = parent or app
    path, _ = QFileDialog.getOpenFileName(
        parent,
        t("playlist-import"),
        "",
        t("playlist-file-filter"),
    )
    if not path:
        return None
    try:
        collection = app.coll_mgr.import_playlist(path)
    except (OSError, ValueError) as exc:
        _warn(parent, t("error"), t("playlist-import-failed", message=exc))
        return None
    app.coll_mgr.refresh()
    try:
        loaded = app.coll_mgr.get(collection.identifier) or collection
    except KeyError:
        loaded = collection
    title = getattr(loaded, "name", None) or Path(path).stem
    app.show_msg(t("playlist-imported", title=title))
    return loaded


def export_playlist(app, collection: Collection, parent=None) -> bool:
    parent = parent or app
    default_path = f"{collection.name}.fuo"
    path, _ = QFileDialog.getSaveFileName(
        parent,
        t("playlist-export"),
        default_path,
        t("playlist-file-filter"),
    )
    if not path:
        return False
    try:
        target = app.coll_mgr.export_playlist(collection, path)
    except OSError as exc:
        _warn(parent, t("error"), t("playlist-export-failed", message=exc))
        return False
    app.show_msg(t("playlist-exported", path=target))
    return True
