import json
import math
import random
import struct
import wave

import pytest

from feeluown.recognition.audio import (
    convert_pcm_to_16k_mono_int16,
    duration_seconds,
    read_wav_as_16k_mono_int16,
)
from feeluown.recognition.fingerprint import DATA_URI_PREFIX, generate_signature
from feeluown.recognition.history import RecognitionHistory
from feeluown.recognition.shazam import (
    RecognitionError,
    RecognitionResult,
    parse_response,
    recognize_pcm,
)


def _tone_samples(rate=16000, seconds=2):
    rnd = random.Random(1)
    return [
        int(rnd.uniform(-1, 1) * 32767 * 0.2)
        for _ in range(int(rate * seconds))
    ]


def test_parse_response_extracts_metadata():
    payload = {
        "matches": [{"id": "123"}],
        "track": {
            "key": "123",
            "title": "Demo Song",
            "subtitle": "Demo Artist",
            "url": "https://www.shazam.com/track/123",
            "images": {"coverart": "https://example.com/cover.jpg"},
            "genres": {"primary": "Pop"},
            "sections": [
                {
                    "type": "SONG",
                    "metadata": [
                        {"title": "Album", "text": "Demo Album"},
                        {"title": "Released", "text": "2024"},
                    ],
                }
            ],
        },
    }
    result = parse_response(payload)
    assert result is not None
    assert result.title == "Demo Song"
    assert result.artist == "Demo Artist"
    assert result.album == "Demo Album"
    assert result.genre == "Pop"
    assert result.released == "2024"
    assert result.cover_url == "https://example.com/cover.jpg"
    assert result.web_url == "https://www.shazam.com/track/123"
    assert result.shazam_id == "123"
    assert result.query == "Demo Song Demo Artist"


def test_parse_response_returns_none_for_no_match():
    assert parse_response({"matches": []}) is None
    assert parse_response({"matches": [], "track": {"title": "x"}}) is None
    assert parse_response(None) is None
    assert parse_response({}) is None


def test_generate_signature_from_pcm():
    samples = _tone_samples()
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    signature = generate_signature(pcm)
    assert signature.sample_ms > 1500
    assert signature.peak_count > 0
    assert signature.uri.startswith(DATA_URI_PREFIX)
    assert len(signature.uri) > len(DATA_URI_PREFIX)


def test_recognize_pcm_rejects_short_audio():
    with pytest.raises(RecognitionError):
        recognize_pcm(b"\x00" * 200)


def test_audio_conversion_downmixes_and_resamples():
    rate = 48000
    samples = [
        int(12000 * math.sin(index * 0.2)) for index in range(rate)
    ]
    stereo = []
    for sample in samples:
        stereo.extend([sample, sample])
    converted = convert_pcm_to_16k_mono_int16(
        struct.pack(f"<{len(stereo)}h", *stereo), rate, 2, "int16"
    )
    assert abs(duration_seconds(converted) - 1.0) < 0.01
    assert len(converted) == 32000


def test_read_wav_as_recognition_format(tmp_path):
    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(44100)
        frames = struct.pack("<hh", 1000, 1000) * 44100
        wav.writeframes(frames)
    pcm = read_wav_as_16k_mono_int16(str(path))
    assert abs(duration_seconds(pcm) - 1.0) < 0.01


def test_recognition_history_persists(tmp_path):
    path = tmp_path / "history.json"
    history = RecognitionHistory(str(path))
    result = RecognitionResult(
        title="Song",
        artist="Artist",
        album="Album",
        web_url="https://example.com",
        shazam_id="1",
    )
    history.add(result)
    loaded = RecognitionHistory(str(path))
    assert len(loaded.items) == 1
    assert loaded.items[0].title == "Song"
    assert loaded.items[0].artist == "Artist"
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1
    history.add(result)
    assert len(history.items) == 1
    assert history.remove_at(0) is True
    assert history.items == []
    assert history.remove_at(0) is False
    history.add(result)
    export_path = tmp_path / "export.json"
    assert history.export(str(export_path)) == 1
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    assert exported["version"] == 1
    assert exported["items"][0]["title"] == "Song"

    restored = RecognitionHistory(str(tmp_path / "restored.json"))
    assert restored.import_file(str(export_path)) == 1
    assert restored.items[0].title == "Song"
    assert restored.import_file(str(export_path)) == 0
    bad_path = tmp_path / "bad-history.json"
    bad_path.write_text('{"items": "not-a-list"}', encoding="utf-8")
    with pytest.raises(ValueError):
        restored.import_file(str(bad_path))
