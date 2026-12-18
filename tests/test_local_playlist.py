from pathlib import Path

import pytest
import tomlkit

from feeluown.collection import (
    CollectionAlreadyExists,
    Collection,
    CollectionManager,
)
from feeluown.library import BriefSongModel


def test_local_playlist_lifecycle(app_mock, tmp_path):
    app_mock.config.COLLECTIONS_DIR = None
    manager = CollectionManager(app_mock)
    manager.default_dir = str(tmp_path)

    manager.create_playlist("周末")
    manager.scan()
    assert [item.name for item in manager.user_collections()] == ["周末"]

    target = manager.user_collections()[0]
    assert manager.rename_playlist(target, "通勤") is True
    manager.refresh()
    assert [item.name for item in manager.user_collections()] == ["通勤"]

    with pytest.raises(CollectionAlreadyExists):
        manager.create_playlist("通勤")

    manager.create_playlist("另一个")
    manager.refresh()
    target = [
        item for item in manager.user_collections()
        if item.name == "通勤"
    ][0]
    with pytest.raises(CollectionAlreadyExists):
        manager.rename_playlist(target, "另一个")

    for collection in list(manager.user_collections()):
        manager.remove(collection)
    manager.refresh()
    assert manager.user_collections() == []


def test_local_playlist_rejects_empty_title(app_mock, tmp_path):
    app_mock.config.COLLECTIONS_DIR = None
    manager = CollectionManager(app_mock)
    manager.default_dir = str(tmp_path)
    with pytest.raises(ValueError):
        manager.create_playlist("   ")


def test_create_playlist_preserves_saved_queue_order(monkeypatch):
    from PyQt6.QtWidgets import QInputDialog

    from feeluown.gui.components.playlist_actions import create_playlist

    class FakeCollection:
        def __init__(self):
            self.items = []

        def add(self, item):
            # Real Collection.add prepends items.
            self.items.insert(0, item)

    class FakeManager:
        def __init__(self):
            self.collection = FakeCollection()
            self.refreshed = 0

        def create_playlist(self, title):
            self.title = title
            return self.collection

        def refresh(self):
            self.refreshed += 1

    class FakeApp:
        def __init__(self):
            self.coll_mgr = FakeManager()
            self.messages = []

        def show_msg(self, message):
            self.messages.append(message)

    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *args, **kwargs: ("My Queue", True)),
    )
    app = FakeApp()
    songs = ["song-a", "song-b", "song-c"]
    result = create_playlist(app, songs=songs)
    assert result is app.coll_mgr.collection
    assert app.coll_mgr.title == "My Queue"
    assert app.coll_mgr.collection.items == songs
    assert app.coll_mgr.refreshed == 1


def test_collection_reorder_preserves_metadata(tmp_path):
    path = tmp_path / "songs.fuo"
    path.write_text(
        "+++\n"
        "title = 'Old'\n"
        "created = 2020-01-01T00:00:00\n"
        "+++\n"
        "fuo://fake/songs/2\n"
        "fuo://fake/songs/1\n",
        encoding="utf-8",
    )
    song_a = BriefSongModel(
        source="fake",
        identifier="1",
        title="Alpha",
        artists_name="Artist A",
    )
    song_b = BriefSongModel(
        source="fake",
        identifier="2",
        title="Beta",
        artists_name="Artist B",
    )
    collection = Collection(str(path))
    collection.name = "Old"
    collection._metadata = tomlkit.parse(
        "title = 'Old'\ncreated = 2020-01-01T00:00:00\n"
    )
    collection.models = [song_b, song_a]
    assert collection.reorder([song_a, song_b]) is True
    text = path.read_text(encoding="utf-8")
    assert text.index("fuo://fake/songs/1") < text.index(
        "fuo://fake/songs/2"
    )
    assert "Old" in text and "updated" in text
    assert collection.models == [song_a, song_b]
    with pytest.raises(ValueError):
        collection.reorder([song_a])


def test_import_and_export_playlist(app_mock, tmp_path):
    app_mock.config.COLLECTIONS_DIR = None
    manager = CollectionManager(app_mock)
    collections_dir = tmp_path / "collections"
    collections_dir.mkdir()
    manager.default_dir = str(collections_dir)

    source_dir = tmp_path / "external"
    source_dir.mkdir()
    source = source_dir / "Shared.fuo"
    source.write_text(
        "+++\ntitle = 'Shared'\n+++\n"
        "fuo://fake/songs/1\n",
        encoding="utf-8",
    )
    imported = manager.import_playlist(str(source))
    assert Path(imported.fpath).is_file()
    assert Path(imported.fpath).parent == collections_dir
    second = manager.import_playlist(str(source))
    assert second.fpath != imported.fpath
    assert Path(second.fpath).name == "Shared-2.fuo"

    target = tmp_path / "backup" / "saved"
    target.parent.mkdir()
    exported = manager.export_playlist(imported, str(target))
    assert exported.endswith("saved.fuo")
    assert Path(exported).is_file()

    bad = source_dir / "bad.txt"
    bad.write_text("not a playlist", encoding="utf-8")
    with pytest.raises(ValueError):
        manager.import_playlist(str(bad))


def test_collection_remove_does_not_match_id_prefixes(tmp_path):
    path = tmp_path / "songs.fuo"
    path.write_text(
        "+++\ntitle = 'Songs'\n+++\n"
        "fuo://fake/songs/1\n"
        "fuo://fake/songs/10\n",
        encoding="utf-8",
    )
    song_1 = BriefSongModel(
        source="fake", identifier="1", title="One"
    )
    song_10 = BriefSongModel(
        source="fake", identifier="10", title="Ten"
    )
    collection = Collection(str(path))
    collection._metadata = tomlkit.parse("title = 'Songs'\n")
    collection.name = "Songs"
    collection.models = [song_1, song_10]

    collection.remove(song_1)
    assert collection.models == [song_10]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "fuo://fake/songs/1" not in lines
    assert "fuo://fake/songs/10" in lines


def test_collection_remove_many_writes_once(tmp_path):
    path = tmp_path / "songs.fuo"
    path.write_text(
        "+++\ntitle = 'Batch'\n+++\n"
        "fuo://fake/songs/1\n"
        "fuo://fake/songs/2\n"
        "fuo://fake/songs/3\n",
        encoding="utf-8",
    )
    songs = [
        BriefSongModel(
            source="fake", identifier=str(number), title=str(number)
        )
        for number in (1, 2, 3)
    ]
    collection = Collection(str(path))
    collection._metadata = tomlkit.parse("title = 'Batch'\n")
    collection.name = "Batch"
    collection.models = list(songs)

    assert collection.remove_many([songs[0], songs[1]]) == 2
    assert collection.models == [songs[2]]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "fuo://fake/songs/1" not in lines
    assert "fuo://fake/songs/2" not in lines
    assert "fuo://fake/songs/3" in lines
    assert "title = \"Batch\"" in lines or "title = 'Batch'" in lines
    assert collection.remove_many([songs[0]]) == 0
