"""Song recognition support.

The implementation is intentionally self-contained: audio is converted to
16 kHz mono PCM, fingerprinted with a small pure-Python implementation of
the Shazam signature algorithm, and matched through Shazam's public service.
"""

from .fingerprint import generate_signature, DATA_URI_PREFIX
from .shazam import (
    RecognitionError,
    RecognitionResult,
    recognize_pcm,
    parse_response,
    fetch_cover,
)
from .history import RecognitionHistory
from .matcher import (
    MATCH_THRESHOLD,
    choose_best_song,
    find_best_song,
    normalize_text,
    score_candidate,
)

__all__ = (
    "DATA_URI_PREFIX",
    "generate_signature",
    "RecognitionError",
    "RecognitionResult",
    "recognize_pcm",
    "parse_response",
    "fetch_cover",
    "RecognitionHistory",
    "MATCH_THRESHOLD",
    "choose_best_song",
    "find_best_song",
    "normalize_text",
    "score_candidate",
)
