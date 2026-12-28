"""Raw PCM from the phone → 16 kHz mono PCM16, the node's side of the bargain.

ARC's streaming engine does not resample (`stratigraph-asr/streaming-asr/USAGE.md`
§2.2: «Audio must be 16 kHz, mono, 16-bit PCM. The server doesn't resample»).
A phone's microphone runs at whatever its audio context runs at — 44.1 or 48 kHz
on every device we have seen — so somebody converts, and it is the node: the
page sends what the microphone gives, says at what rate, and never learns the
engine's format (MICRO of 28 December 2026).

Pure Python on purpose: the image carries no numpy and no ffmpeg, and a command
is a few seconds of audio. The filter is a linear interpolation with a short
box average in front when the ratio is large — plenty for speech going into
Whisper, which resamples nothing and listens below 8 kHz anyway.

`Resampler` keeps its state between chunks, so a stream converts as it comes,
with no click at the seams.
"""

from __future__ import annotations

import array
import sys
from typing import Iterable, Iterator, List

#: the rate ARC's engines want
TARGET_RATE = 16000


def _samples(raw: bytes) -> "array.array[int]":
    out = array.array("h")
    usable = len(raw) - (len(raw) % 2)
    out.frombytes(bytes(raw[:usable]))
    if sys.byteorder == "big":                  # PCM16 on the wire is little-endian
        out.byteswap()
    return out


def _bytes(samples: "array.array[int]") -> bytes:
    if sys.byteorder == "big":
        samples = array.array("h", samples)
        samples.byteswap()
    return samples.tobytes()


class Resampler:
    """PCM16 little-endian at `rate` Hz with `channels` interleaved channels →
    PCM16 little-endian, mono, 16 kHz. Feed it chunks; each call returns what
    it can produce so far."""

    def __init__(self, rate: int, channels: int = 1, target: int = TARGET_RATE) -> None:
        rate, channels = int(rate or target), max(1, int(channels or 1))
        if rate < 8000 or rate > 192000:
            raise ValueError(f"a microphone at {rate} Hz is not one this node reads")
        self.rate, self.channels, self.target = rate, channels, target
        self._step = rate / target           # input samples per output sample
        self._width = max(1, int(self._step))  # box average in front, ~anti-alias
        self._pending: List[int] = []        # mono input not yet consumed
        self._carry = b""                    # half a frame left from the last chunk
        self._pos = 0.0                      # next output position, in input samples

    @property
    def passthrough(self) -> bool:
        return self.rate == self.target and self.channels == 1

    def feed(self, raw: bytes) -> bytes:
        raw = self._carry + bytes(raw or b"")
        frame = 2 * self.channels
        cut = len(raw) - (len(raw) % frame)
        raw, self._carry = raw[:cut], raw[cut:]
        if not raw:
            return b""
        if self.passthrough:
            return raw
        samples = _samples(raw)
        if self.channels > 1:
            c = self.channels
            samples = array.array("h", (sum(samples[i:i + c]) // c
                                        for i in range(0, len(samples), c)))
        mono = self._pending + samples.tolist()
        out = array.array("h")
        width, step, pos = self._width, self._step, self._pos
        last = len(mono) - 1
        while pos + width < last:
            i = int(pos)
            frac = pos - i
            if width > 1:
                a = sum(mono[i:i + width]) / width
                b = sum(mono[i + 1:i + 1 + width]) / width
            else:
                a, b = mono[i], mono[i + 1]
            out.append(max(-32768, min(32767, int(round(a + (b - a) * frac)))))
            pos += step
        keep = int(pos)
        self._pending = mono[keep:]
        self._pos = pos - keep
        return _bytes(out)


def to_target(chunks: Iterable[bytes], rate: int, channels: int = 1) -> Iterator[bytes]:
    """A stream of chunks, converted as it comes."""
    resampler = Resampler(rate, channels)
    for chunk in chunks:
        converted = resampler.feed(chunk)
        if converted:
            yield converted
