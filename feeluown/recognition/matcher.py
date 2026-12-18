"""Match recognized song metadata against search results from providers."""

from __future__ import annotations

import logging
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Iterable, Optional, Tuple

logger = logging.getLogger(__name__)

# Combined metadata score needed before we play a provider result directly.
# A high threshold is intentional: a wrong auto-play is worse than asking the
# user to pick from the search page.
MATCH_THRESHOLD = 0.72


def normalize_text(text: Any) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold()
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def text_similarity(first: Any, second: Any) -> float:
    a = normalize_text(first)
    b = normalize_text(second)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def score_candidate(
    title: str,
    artist: str,
    candidate_title: str,
    candidate_artists: str,
) -> float:
    """Return a 0..1 confidence score for a search candidate."""
    title_score = text_similarity(title, candidate_title)
    if not artist:
        return title_score
    artist_score = text_similarity(artist, candidate_artists)
    # The title is the stronger signal, but artist similarity protects songs
    # with common titles from matching the wrong recording.
    return min(1.0, 0.82 * title_score + 0.18 * artist_score)


def choose_best_song(
    title: str,
    artist: str,
    songs: Iterable[Any],
) -> Tuple[Optional[Any], float]:
    best_song = None
    best_score = 0.0
    for song in songs:
        candidate_title = (
            getattr(song, "title", "")
            or getattr(song, "title_display", "")
        )
        candidate_artists = (
            getattr(song, "artists_name", "")
            or getattr(song, "artists_name_display", "")
        )
        score = score_candidate(
            title,
            artist,
            str(candidate_title or ""),
            str(candidate_artists or ""),
        )
        if score > best_score:
            best_score = score
            best_song = song
    if best_song is None or best_score < MATCH_THRESHOLD:
        return None, best_score
    return best_song, best_score


async def find_best_song(
    library: Any,
    result: Any,
    source_in: Optional[Iterable[str]] = None,
    timeout: float = 10.0,
) -> Tuple[Optional[Any], float]:
    """Search all enabled providers and return the best matching song.

    Search failures from individual providers are tolerated.  A timeout keeps
    the UI responsive and still scores any results that arrived in time.
    """
    from feeluown.library import SearchType

    query = getattr(result, "query", "") or ""
    title = getattr(result, "title", "") or ""
    artist = getattr(result, "artist", "") or ""
    if not query.strip():
        return None, 0.0

    songs = []
    try:
        async for search_result in library.a_search(
            query,
            source_in=list(source_in) if source_in is not None else None,
            type_in=SearchType.so,
            timeout=timeout,
            return_err=True,
        ):
            if getattr(search_result, "err_msg", ""):
                continue
            songs.extend(getattr(search_result, "songs", None) or [])
    except Exception as exc:  # noqa: BLE001 - network/provider errors are expected
        logger.info("provider search for recognized song failed: %s", exc)
    return choose_best_song(title, artist, songs)
