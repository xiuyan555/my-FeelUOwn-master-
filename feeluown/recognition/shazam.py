"""A small client for Shazam's song-recognition endpoint."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import requests

from feeluown.recognition.fingerprint import AudioSignature, generate_signature

logger = logging.getLogger(__name__)

_SHAZAM_TAG_URL = (
    "https://amp.shazam.com/discovery/v5/{language}/{country}/{device}/-/tag/"
    "{uuid_1}/{uuid_2}?sync=true&webv3=true&sampling=true&connected="
    "&shazamapiversion=v3&sharehub=true&hubv5minorversion=v5.1"
    "&hidelb=true&video=v3"
)
_DEFAULT_HEADERS = {
    "X-Shazam-Platform": "IPHONE",
    "X-Shazam-AppVersion": "14.1.0",
    "Accept": "*/*",
    "Accept-Language": "en-US",
    "User-Agent": (
        "Dalvik/2.1.0 (Linux; U; Android 6.0.1; SM-G920F Build/MMB29K)"
    ),
}
MIN_AUDIO_SECONDS = 3.0


class RecognitionError(Exception):
    """Raised when a recognition request cannot be completed."""


@dataclass
class RecognitionResult:
    title: str
    artist: str
    album: str = ""
    genre: str = ""
    released: str = ""
    cover_url: str = ""
    web_url: str = ""
    shazam_id: str = ""
    cover_data: bytes = field(default=b"", repr=False)

    @property
    def query(self) -> str:
        return f"{self.title} {self.artist}".strip()

    def to_dict(self) -> Dict[str, str]:
        return {
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "genre": self.genre,
            "released": self.released,
            "cover_url": self.cover_url,
            "web_url": self.web_url,
            "shazam_id": self.shazam_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RecognitionResult":
        return cls(
            title=str(data.get("title", "")),
            artist=str(data.get("artist", "")),
            album=str(data.get("album", "")),
            genre=str(data.get("genre", "")),
            released=str(data.get("released", "")),
            cover_url=str(data.get("cover_url", "")),
            web_url=str(data.get("web_url", "")),
            shazam_id=str(data.get("shazam_id", "")),
        )


def _metadata_from_sections(track: Dict[str, Any]) -> Dict[str, str]:
    metadata: Dict[str, str] = {}
    sections = track.get("sections") or []
    if not isinstance(sections, list):
        return metadata
    for section in sections:
        if not isinstance(section, dict):
            continue
        if section.get("type") != "SONG":
            continue
        items = section.get("metadata") or []
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            text = item.get("text")
            if isinstance(title, str) and isinstance(text, str):
                metadata[title] = text
    return metadata


def parse_response(payload: Any) -> Optional[RecognitionResult]:
    """Parse a Shazam tag response.  Return None when nothing matched."""
    if not isinstance(payload, dict):
        return None
    track = payload.get("track")
    if not isinstance(track, dict):
        return None
    if payload.get("matches") == []:
        return None
    title = str(track.get("title") or "").strip()
    artist = str(track.get("subtitle") or "").strip()
    if not title:
        return None

    images = track.get("images")
    cover_url = ""
    if isinstance(images, dict):
        cover_url = str(
            images.get("coverarthq")
            or images.get("coverart")
            or images.get("background")
            or ""
        )
    metadata = _metadata_from_sections(track)
    genres = track.get("genres")
    genre = metadata.get("Genre", "")
    if not genre and isinstance(genres, dict):
        genre = str(genres.get("primary") or "")
    return RecognitionResult(
        title=title,
        artist=artist,
        album=metadata.get("Album", ""),
        genre=genre,
        released=metadata.get("Released", ""),
        cover_url=cover_url,
        web_url=str(track.get("url") or ""),
        shazam_id=str(track.get("key") or ""),
    )


def _build_payload(signature: AudioSignature) -> Dict[str, Any]:
    return {
        "timezone": "Europe/Moscow",
        "signature": {
            "uri": signature.uri,
            "samplems": signature.sample_ms,
        },
        "timestamp": int(time.time() * 1000),
        "context": {},
        "geolocation": {},
    }


def recognize_signature(
    signature: AudioSignature,
    timeout: float = 20.0,
) -> Optional[RecognitionResult]:
    url = _SHAZAM_TAG_URL.format(
        language="en-US",
        country="US",
        device="iphone",
        uuid_1=str(uuid.uuid4()).upper(),
        uuid_2=str(uuid.uuid4()).upper(),
    )
    try:
        response = requests.post(
            url,
            headers=_DEFAULT_HEADERS,
            json=_build_payload(signature),
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise RecognitionError(f"网络连接失败：{exc}") from exc

    if response.status_code == 429:
        raise RecognitionError("识别请求过于频繁，请稍后再试")
    if response.status_code >= 400:
        raise RecognitionError(
            f"识别服务返回错误（HTTP {response.status_code}）"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RecognitionError("识别服务返回了无法解析的数据") from exc
    return parse_response(payload)


def recognize_pcm(
    pcm_s16le: bytes,
    timeout: float = 20.0,
    max_seconds: float = 12.0,
) -> Optional[RecognitionResult]:
    """Recognize a Shazam signature from 16 kHz mono signed 16-bit PCM."""
    duration = (len(pcm_s16le) // 2) / 16000
    if duration < MIN_AUDIO_SECONDS:
        raise RecognitionError("录音时间太短，请至少录制 3 秒")
    try:
        signature = generate_signature(pcm_s16le, max_seconds=max_seconds)
    except ValueError as exc:
        raise RecognitionError(str(exc)) from exc
    if signature.peak_count == 0:
        raise RecognitionError("没有提取到有效的音频特征，请靠近声源再试")
    return recognize_signature(signature, timeout=timeout)


def fetch_cover(url: str, timeout: float = 10.0, max_bytes: int = 6_000_000) -> bytes:
    """Download a cover image.  Failures are non-fatal for recognition."""
    if not url:
        return b""
    try:
        response = requests.get(url, timeout=timeout, stream=True)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "")
        if content_type and not content_type.startswith("image/"):
            return b""
        size = 0
        chunks = []
        for chunk in response.iter_content(16384):
            if not chunk:
                continue
            size += len(chunk)
            if size > max_bytes:
                return b""
            chunks.append(chunk)
        return b"".join(chunks)
    except requests.RequestException as exc:
        logger.debug("failed to fetch recognition cover: %s", exc)
        return b""
