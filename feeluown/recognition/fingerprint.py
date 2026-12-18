"""Pure-Python audio fingerprint generation compatible with Shazam.

The implementation follows the audio fingerprinting algorithm used by the
open-source ShazamIO project by dotX12 (MIT licensed; see
``THIRD_PARTY_NOTICES.txt`` in this package).  Keeping it dependency-free
means song recognition works in the standard FeelUOwn virtual environment,
even when compiled scientific packages are unavailable.  A 5-second clip
takes roughly two seconds to process on a typical desktop CPU.
"""

from __future__ import annotations

import base64
import math
import struct
from binascii import crc32
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

DATA_URI_PREFIX = "data:audio/vnd.shazam.sig;base64,"

SAMPLE_RATE = 16000
FFT_SIZE = 2048
FFT_BINS = 1025
FFT_HOP = 128
RING_SIZE = 256

Peak = Tuple[int, int, int]  # (fft pass number, magnitude, corrected bin)


def _build_hanning_window() -> List[float]:
    # Equivalent to numpy.hanning(2050)[1:-1].
    return [
        0.5 - 0.5 * math.cos(2 * math.pi * (n + 1) / (FFT_SIZE + 1))
        for n in range(FFT_SIZE)
    ]


def _build_stages() -> List[Tuple[int, int, List[complex]]]:
    stages = []
    length = 2
    while length <= FFT_SIZE:
        half = length // 2
        angle = -2 * math.pi / length
        twiddles = [
            complex(math.cos(angle * k), math.sin(angle * k))
            for k in range(half)
        ]
        stages.append((length, half, twiddles))
        length *= 2
    return stages


def _build_bit_reversal() -> List[int]:
    result = []
    bits = FFT_SIZE.bit_length() - 1
    for i in range(FFT_SIZE):
        value = 0
        source = i
        for _ in range(bits):
            value = (value << 1) | (source & 1)
            source >>= 1
        result.append(value)
    return result


HANNING = _build_hanning_window()
STAGES = _build_stages()
BIT_REVERSAL = _build_bit_reversal()


def _power_spectrum(samples: Sequence[int]) -> List[float]:
    """Return the 1025-bin power spectrum of 2048 windowed samples."""
    values = [None] * FFT_SIZE
    for i in range(FFT_SIZE):
        values[BIT_REVERSAL[i]] = complex(samples[i] * HANNING[i], 0.0)

    for length, half, twiddles in STAGES:
        for start in range(0, FFT_SIZE, length):
            for offset in range(half):
                left = values[start + offset]
                right = values[start + offset + half] * twiddles[offset]
                values[start + offset] = left + right
                values[start + offset + half] = left - right

    scale = 1.0 / (1 << 17)
    result = [0.0] * FFT_BINS
    for i in range(FFT_BINS):
        value = values[i]
        power = (value.real * value.real + value.imag * value.imag) * scale
        result[i] = power if power > 1e-10 else 1e-10
    return result


class _Ring:
    def __init__(self, size: int, default: Sequence[float]):
        self._items: List[List[float]] = [
            list(default) for _ in range(size)
        ]
        self.size = size
        self.position = 0
        self.written = 0

    def __getitem__(self, index: int) -> List[float]:
        return self._items[index % self.size]

    def __setitem__(self, index: int, value: List[float]) -> None:
        self._items[index % self.size] = value

    def append(self, value: List[float]) -> None:
        self._items[self.position] = value
        self.position = (self.position + 1) % self.size
        self.written += 1


class SignatureGenerator:
    """Incremental Shazam signature generator."""

    MAX_TIME_SECONDS = 12.0
    MAX_PEAKS = 255

    def __init__(self) -> None:
        self.number_samples = 0
        self.peaks: Dict[int, List[Peak]] = {0: [], 1: [], 2: []}
        self._samples = [0] * FFT_SIZE
        self._samples_position = 0
        self._fft_outputs = _Ring(RING_SIZE, [1e-10] * FFT_BINS)
        self._spread_outputs = _Ring(RING_SIZE, [0.0] * FFT_BINS)

    def feed_samples(self, samples: Sequence[int]) -> None:
        """Feed signed 16-bit, 16 kHz mono PCM samples."""
        position = 0
        for sample in samples:
            self._samples[(self._samples_position + position) % FFT_SIZE] = sample
            position += 1
            if position == FFT_HOP:
                self._samples_position = (
                    self._samples_position + FFT_HOP
                ) % FFT_SIZE
                self._process_hop()
                position = 0
        # Keep the sample ring aligned for a possible subsequent call.
        if position:
            self._samples_position = (
                self._samples_position + position
            ) % FFT_SIZE

    def _process_hop(self) -> None:
        self.number_samples += FFT_HOP
        excerpt = (
            self._samples[self._samples_position :]
            + self._samples[: self._samples_position]
        )
        spectrum = _power_spectrum(excerpt)
        self._fft_outputs.append(spectrum)
        self._spread_peaks(spectrum)
        if self._fft_outputs.written >= 46:
            self._find_peaks()

    def _spread_peaks(self, origin: List[float]) -> None:
        spread = [0.0] * FFT_BINS
        for i in range(FFT_BINS - 3):
            value = origin[i]
            if origin[i + 1] > value:
                value = origin[i + 1]
            if origin[i + 2] > value:
                value = origin[i + 2]
            spread[i] = value
        spread[-3:] = origin[-3:]

        position = self._spread_outputs.position
        first = self._spread_outputs[position - 1]
        second = self._spread_outputs[position - 3]
        third = self._spread_outputs[position - 6]
        for i in range(FFT_BINS):
            new = spread[i]
            old_first = first[i]
            old_second = second[i]
            old_third = third[i]
            first[i] = new if new > old_first else old_first
            second[i] = first[i] if first[i] > old_second else old_second
            third[i] = second[i] if second[i] > old_third else old_third
        self._spread_outputs.append(spread)

    def _find_peaks(self) -> None:
        fft = self._fft_outputs[self._fft_outputs.position - 46]
        spread = self._spread_outputs
        spread_position = self._spread_outputs.position
        spread_minus_49 = spread[spread_position - 49]
        threshold = 1.0 / 64.0
        neighbor_offsets = (-10, -7, -4, -3, 1, 2, 5, 8)
        other_offsets = (
            -53, -45, 165, 172, 179, 186, 193, 200,
            214, 221, 228, 235, 242, 249,
        )
        for bin_position in range(10, 1015):
            magnitude = fft[bin_position]
            if magnitude < threshold:
                continue
            if magnitude < spread_minus_49[bin_position - 1]:
                continue
            max_neighbor = 0.0
            for offset in neighbor_offsets:
                value = spread_minus_49[bin_position + offset]
                if value > max_neighbor:
                    max_neighbor = value
            if magnitude <= max_neighbor:
                continue
            max_other = max_neighbor
            for offset in other_offsets:
                value = spread[(spread_position + offset) % RING_SIZE][
                    bin_position - 1
                ]
                if value > max_other:
                    max_other = value
            if magnitude <= max_other:
                continue

            fft_number = self._spread_outputs.written - 46
            peak_magnitude = math.log(
                max(threshold, magnitude)
            ) * 1477.3 + 6144
            magnitude_before = math.log(
                max(threshold, fft[bin_position - 1])
            ) * 1477.3 + 6144
            magnitude_after = math.log(
                max(threshold, fft[bin_position + 1])
            ) * 1477.3 + 6144
            variation = (
                peak_magnitude * 2 - magnitude_before - magnitude_after
            )
            if variation <= 0:
                continue
            corrected = (
                bin_position * 64
                + (magnitude_after - magnitude_before) * 32 / variation
            )
            frequency = corrected * (SAMPLE_RATE / 2 / 1024 / 64)
            if 250 < frequency < 520:
                band = 0
            elif 520 < frequency < 1450:
                band = 1
            elif 1450 < frequency < 3500:
                band = 2
            else:
                continue
            self.peaks[band].append(
                (int(fft_number), int(peak_magnitude), int(corrected))
            )

    @property
    def peak_count(self) -> int:
        return sum(len(peaks) for peaks in self.peaks.values())


@dataclass(frozen=True)
class AudioSignature:
    uri: str
    sample_ms: int
    number_samples: int
    peak_count: int


def _encode_signature(generator: SignatureGenerator) -> str:
    contents = bytearray()
    for band in sorted(generator.peaks):
        peaks = generator.peaks[band]
        if not peaks:
            continue
        peaks_buffer = bytearray()
        last_fft = 0
        for fft_number, magnitude, frequency_bin in peaks:
            if fft_number - last_fft >= 255:
                peaks_buffer += b"\xff"
                peaks_buffer += struct.pack("<I", fft_number)
                last_fft = fft_number
            peaks_buffer += bytes([fft_number - last_fft])
            peaks_buffer += struct.pack(
                "<HH", magnitude & 0xFFFF, frequency_bin & 0xFFFF
            )
            last_fft = fft_number
        contents += struct.pack("<II", 0x60030040 + band, len(peaks_buffer))
        contents += peaks_buffer
        contents += b"\x00" * (-len(peaks_buffer) % 4)

    header = struct.pack(
        "<IIIIIIIIIIII",
        0xCAFE2580,
        0,
        len(contents) + 8,
        0x94119C00,
        0,
        0,
        0,
        3 << 27,  # 16000 Hz
        0,
        0,
        int(generator.number_samples + SAMPLE_RATE * 0.24),
        (15 << 19) + 0x40000,
    )
    message = bytearray(header)
    message += struct.pack("<II", 0x40000000, len(contents) + 8)
    message += contents
    message[4:8] = struct.pack("<I", crc32(bytes(message[8:])) & 0xFFFFFFFF)
    return DATA_URI_PREFIX + base64.b64encode(bytes(message)).decode("ascii")


def generate_signature(
    pcm_s16le: bytes,
    max_seconds: float = 12.0,
) -> AudioSignature:
    """Generate a Shazam signature from 16 kHz, mono, signed 16-bit PCM."""
    if not pcm_s16le:
        raise ValueError("audio data is empty")
    even_length = len(pcm_s16le) - (len(pcm_s16le) % 2)
    pcm_s16le = pcm_s16le[:even_length]
    sample_count = even_length // 2
    samples = struct.unpack(f"<{sample_count}h", pcm_s16le)
    max_samples = int(max_seconds * SAMPLE_RATE)
    if len(samples) > max_samples:
        samples = samples[:max_samples]

    generator = SignatureGenerator()
    generator.MAX_TIME_SECONDS = max_seconds
    # Feed in hops so we can stop as soon as a full signature is available.
    position = 0
    while position < len(samples):
        end = min(position + 4096, len(samples))
        generator.feed_samples(samples[position:end])
        position = end
        if (
            generator.number_samples / SAMPLE_RATE >= max_seconds
            and generator.peak_count >= generator.MAX_PEAKS
        ):
            break

    if generator.number_samples == 0:
        raise ValueError("audio data is too short")
    uri = _encode_signature(generator)
    return AudioSignature(
        uri=uri,
        sample_ms=int(generator.number_samples / SAMPLE_RATE * 1000),
        number_samples=generator.number_samples,
        peak_count=generator.peak_count,
    )
