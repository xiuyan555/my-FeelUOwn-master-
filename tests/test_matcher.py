import asyncio
from types import SimpleNamespace

from feeluown.recognition.matcher import (
    MATCH_THRESHOLD,
    choose_best_song,
    find_best_song,
    normalize_text,
    score_candidate,
    text_similarity,
)


class FakeSong:
    def __init__(self, title, artists_name, source="fake", identifier="1"):
        self.title = title
        self.artists_name = artists_name
        self.source = source
        self.identifier = identifier


def test_normalize_text_ignores_case_and_punctuation():
    assert normalize_text("  Hello, World!  ") == "hello world"
    assert normalize_text("ＡＢＣ") == "abc"
    assert normalize_text(None) == ""


def test_text_similarity_basics():
    assert text_similarity("Hello", "hello") == 1.0
    assert text_similarity("Hello", "") == 0.0
    assert text_similarity("Hello", "Completely Different") < 0.5


def test_choose_best_song_prefers_title_and_artist():
    songs = [
        FakeSong("Hello", "Someone Else", identifier="1"),
        FakeSong("Hello, World!", "Adele", identifier="2"),
        FakeSong("World", "Adele", identifier="3"),
    ]
    song, score = choose_best_song("Hello, World!", "Adele", songs)
    assert song is songs[1]
    assert score >= MATCH_THRESHOLD


def test_choose_best_song_rejects_uncertain_match():
    songs = [
        FakeSong("Totally Different", "Another Artist"),
    ]
    song, score = choose_best_song("Hello", "Adele", songs)
    assert song is None
    assert score < MATCH_THRESHOLD


def test_score_candidate_is_bounded():
    assert 0.0 <= score_candidate("a", "b", "a", "b") <= 1.0
    assert score_candidate("Hello", "Adele", "Hello", "Adele") == 1.0


def test_find_best_song_uses_provider_search():
    received = {}
    song = FakeSong("Hello", "Adele")

    class FakeLibrary:
        async def a_search(self, keyword, **kwargs):
            received["keyword"] = keyword
            received["kwargs"] = kwargs
            yield SimpleNamespace(songs=[song], err_msg="")
            yield SimpleNamespace(songs=[], err_msg="provider failed")

    result = SimpleNamespace(
        query="Hello Adele",
        title="Hello",
        artist="Adele",
    )
    found, score = asyncio.run(
        find_best_song(FakeLibrary(), result, source_in=["fake"])
    )
    assert found is song
    assert score >= MATCH_THRESHOLD
    assert received["keyword"] == "Hello Adele"
    assert received["kwargs"]["source_in"] == ["fake"]


def test_find_best_song_tolerates_empty_result():
    class FakeLibrary:
        async def a_search(self, keyword, **kwargs):
            if False:
                yield None

    result = SimpleNamespace(query="x", title="x", artist="")
    found, score = asyncio.run(
        find_best_song(FakeLibrary(), result)
    )
    assert found is None
    assert score == 0.0
