"""Small audio helpers used by the recognition UI."""

from __future__ import annotations

import math
import struct
import wave
from array import array

TARGET_RATE = 16000


def convert_pcm_to_16k_mono_int16(
    data: bytes,
    sample_rate: int,
    channels: int,
    sample_format: str,
) -> bytes:
    """Convert interleaved little-endian PCM to 16 kHz mono signed 16-bit.

    ``sample_format`` is one of ``uint8``, ``int16``, ``int32`` and
    ``float32``.  Qt reports the sample format as an enum; callers map it to
    these names before calling this helper.
    """
    if sample_rate <= 0 or channels <= 0:
        raise ValueError("invalid audio format")
    if sample_format == "int16" and sample_rate == TARGET_RATE and channels == 1:
        return data[: len(data) - len(data) % 2]

    widths = {"uint8": 1, "int16": 2, "int32": 4, "float32": 4}
    code = {
        "int16": "h",
        "int32": "i",
        "float32": "f",
    }.get(sample_format)
    if sample_format not in widths:
        raise ValueError(f"unsupported sample format: {sample_format}")
    width = widths[sample_format]
    frame_size = width * channels
    frame_count = len(data) // frame_size
    if frame_count == 0:
        return b""

    if sample_format == "uint8":
        raw = data[: frame_count * frame_size]
        frames = []
        for frame in range(frame_count):
            base = frame * frame_size
            total = 0.0
            for channel in range(channels):
                total += (raw[base + channel] - 128) / 128.0
            frames.append(total / channels)
    else:
        values = struct.unpack(
            f"<{frame_count * channels}{code}",
            data[: frame_count * frame_size],
        )
        scale = {
            "int16": 32768.0,
            "int32": 2147483648.0,
            "float32": 1.0,
        }[sample_format]
        frames = []
        for frame in range(frame_count):
            base = frame * channels
            total = 0.0
            for channel in range(channels):
                total += values[base + channel] / scale
            frames.append(total / channels)

    input_rate = float(sample_rate)
    output_count = max(1, int(round(frame_count * TARGET_RATE / input_rate)))
    source_step = input_rate / TARGET_RATE
    output = array("h")
    for i in range(output_count):
        source_position = i * source_step
        index = int(source_position)
        if index >= frame_count - 1:
            value = frames[-1]
        else:
            fraction = source_position - index
            value = frames[index] * (1.0 - fraction) + frames[index + 1] * fraction
        if value > 1.0:
            value = 1.0
        elif value < -1.0:
            value = -1.0
        output.append(int(round(value * 32767)))
    if array("h").itemsize != 2:  # pragma: no cover - exotic platform
        raise RuntimeError("unexpected int16 size")
    return output.tobytes()


def read_wav_as_16k_mono_int16(path: str, max_seconds: float = 12.0) -> bytes:
    """Read a PCM WAV file and convert it to the fingerprinting format."""
    with wave.open(path, "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    if width == 1:
        fmt = "uint8"
    elif width == 2:
        fmt = "int16"
    elif width == 4:
        fmt = "int32"
    elif width == 3:
        frames = _pcm24_to_32(frames)
        fmt = "int32"
    else:
        raise ValueError(f"unsupported WAV sample width: {width}")
    limit = int(sample_rate * max_seconds)
    frame_size = width * channels
    frames = frames[: limit * frame_size]
    return convert_pcm_to_16k_mono_int16(frames, sample_rate, channels, fmt)


def _pcm24_to_32(data: bytes) -> bytes:
    output = bytearray()
    for i in range(0, len(data) - 2, 3):
        value = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
        if value & 0x800000:
            value -= 0x1000000
        output += struct.pack("<i", value << 8)
    return bytes(output)


def duration_seconds(pcm_s16le: bytes) -> float:
    return (len(pcm_s16le) / 2) / TARGET_RATE


def audio_rms(pcm_s16le: bytes) -> float:
    """Return the RMS amplitude (0..1) of 16-bit mono PCM."""
    count = len(pcm_s16le) // 2
    if count == 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm_s16le[: count * 2])
    total = 0.0
    for sample in samples:
        total += sample * sample
    return math.sqrt(total / count) / 32768.0
