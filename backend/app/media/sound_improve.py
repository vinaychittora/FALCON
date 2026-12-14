# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Improved sound for an iNaturalist post (13 Dec 2026): four sliders.

One function renders it, for the preview the owner listens to and for the post, so the post
sends the very bytes the owner heard. The stored recording is never changed; the Original
choice keeps today's copy (speech stretches silenced) bit for bit.

1. Pitch range: everything below the low handle and above the high handle is cut
   (zero-phase Butterworth, 4th order run forward and back: a tone an octave outside
   drops by about 48 dB, a tone well inside stays within a fraction of a dB).
2. Noise: the steady-noise reduction of the Clean button (sound_cleanup), from none to
   twice its strength; the middle is the Clean button's 12 dB.
   Since NOTE 221 Improved has its own gate (call_mask): the Clean button's mask,
   averaged over 750 Hz and 100 ms, turned a bird's narrow tone down 7-9 dB and softened
   its attacks and tails. clean() and clean_to_play() are not touched.
3. Voices (since NOTE 221): the voice range (300-3,400 Hz, soft edges 50 Hz below and
   200 Hz above) is turned down by the same amount over the whole sound, first sample to
   last: constant in time, zero phase, no fades, not steered by the speech detector. A
   switch leaves it as recorded. Left end 6 dB, middle about 18 dB, right end removed.
   Noise and voices share one spectral pass.
4. Loudness: a level target from -30 to -10 dBFS RMS (the middle, -20, is the Clean
   button's), then the soft limiter at -1 dBFS: it never clips.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from app.media.sound_cleanup import FRAME as STFT_FRAME
from app.media.sound_cleanup import (
    HOP,
    _limit,
    read_wav,
    silenced_frames,
    write_wav,
)

VOICE_BAND = (300.0, 3400.0)
VOICE_LEAST_DB, VOICE_SPAN_DB = 6.0, 24.0  # left end 6 dB down, middle 18 dB, right end removed
LOW_MIN_HZ, HIGH_TOP = 20.0, 0.49  # the high handle's top is open (up to 49 % of the rate)
ORDER = 4
# Improved's own noise gate (call_mask): bins either side, and how long before and after
# a call the gate stays open.
GATE_BINS, GATE_BEFORE_S, GATE_AFTER_S = 2, 0.03, 0.14
# A call where the magnitude, averaged over GATE_FRAMES frames (about 48 ms) in its own
# bin, is GATE_THRESHOLD times the noise level (gate_profile). Averaging in time only keeps
# a pure tone that falls between two bins whole; averaging three bins took a quarter off
# it. On steady made-up yard noise alone the gate stays shut: no puffs (NOTE 223, 225).
GATE_FRAMES, GATE_THRESHOLD = 9, 3.0
# The noise level: each bin's 20th percentile, scaled to where the median of steady noise
# lies (x 1.763, measured; 1.762 in theory). A caller holding one pitch for half the sound
# or more no longer lifts it the way it lifted the median (NOTE 225).
GATE_QUANTILE, GATE_QUANTILE_SCALE = 0.2, 1.763


@dataclass(frozen=True)
class Improve:
    """Slider positions: loudness, noise and voices from 0 to 1, the pitch range in Hz,
    and the Voices switch. The defaults are where the sliders start; the page starts the
    switch by the speech check (on when speech was heard or nothing checked)."""

    loudness: float = 0.5
    noise: float = 0.5
    low_hz: float = 250.0
    high_hz: float = 24000.0
    voices: float = 0.5
    voices_on: bool = True

    def clamped(self, rate: int) -> Improve:
        """Every value inside its range; anything not a number takes the default."""
        base = Improve()

        def unit(value: float, default: float) -> float:
            return min(1.0, max(0.0, value)) if math.isfinite(value) else default

        top = HIGH_TOP * rate
        low = self.low_hz if math.isfinite(self.low_hz) else base.low_hz
        high = self.high_hz if math.isfinite(self.high_hz) else top
        low = min(max(low, LOW_MIN_HZ), top / 2)
        high = min(max(high, low * 1.25), top)
        return Improve(unit(self.loudness, base.loudness), unit(self.noise, base.noise), round(low, 1),
                       round(high, 1), unit(self.voices, base.voices), bool(self.voices_on))

    def target_dbfs(self) -> float:
        return -30.0 + 20.0 * self.loudness

    def noise_db(self) -> float:
        return 24.0 * self.noise

    def voice_gain(self) -> float:
        """1 with the switch off (left as recorded); else 6 dB down at the left end, about
        18 dB at the middle, and the voice range removed at the right end."""
        if not self.voices_on:
            return 1.0
        return 0.0 if self.voices >= 0.999 else 10 ** (-(VOICE_LEAST_DB + VOICE_SPAN_DB * self.voices) / 20)


def _sos(kind: str, cutoff: float | tuple[float, float], rate: int) -> NDArray[np.float64]:
    from scipy.signal import butter

    return np.asarray(butter(ORDER, cutoff, btype=kind, fs=rate, output="sos"))


def _filtfilt(sos: NDArray[np.float64], samples: NDArray[np.float64]) -> NDArray[np.float64]:
    from scipy.signal import sosfiltfilt

    if len(samples) <= 3 * (2 * len(sos) + 1):
        return samples
    return np.asarray(sosfiltfilt(sos, samples))


def pitch_range(samples: NDArray[np.float64], rate: int, low_hz: float, high_hz: float) -> NDArray[np.float64]:
    out = samples
    if low_hz > LOW_MIN_HZ:
        out = _filtfilt(_sos("highpass", low_hz, rate), out)
    if high_hz < HIGH_TOP * rate:
        out = _filtfilt(_sos("lowpass", high_hz, rate), out)
    return out


def _stft_fast(samples: NDArray[np.float32]) -> tuple[NDArray[np.complex64], NDArray[np.float32]]:
    """sound_cleanup._stft (same window, padding and frames), without the Python loop."""
    window = np.hanning(STFT_FRAME).astype(np.float32)
    padded = np.concatenate([np.zeros(STFT_FRAME, np.float32), samples, np.zeros(STFT_FRAME, np.float32)])
    from scipy import fft

    frames = np.lib.stride_tricks.sliding_window_view(padded, STFT_FRAME)[::HOP] * window
    return np.asarray(fft.rfft(frames, axis=1, workers=-1), np.complex64), window


def _istft_fast(spectrum: NDArray[np.complex64], window: NDArray[np.float32], length: int) -> NDArray[np.float32]:
    """sound_cleanup._istft (windowed overlap-add, normalised), without the Python loop."""
    from scipy import fft

    frames = np.asarray(fft.irfft(spectrum, STFT_FRAME, axis=1, workers=-1), np.float32) * window
    count, ratio = len(frames), STFT_FRAME // HOP
    out = np.zeros(HOP * (count - 1) + STFT_FRAME, np.float32)
    norm = np.zeros_like(out)
    for k in range(ratio):
        out[k * HOP:k * HOP + count * HOP].reshape(count, HOP)[:] += frames[:, k * HOP:(k + 1) * HOP]
        norm[k * HOP:k * HOP + count * HOP].reshape(count, HOP)[:] += window[k * HOP:(k + 1) * HOP] ** 2
    out /= np.maximum(norm, 1e-6)
    return out[STFT_FRAME:STFT_FRAME + length]


def _smooth_fast(values: NDArray[np.float32], frames: int, bins: int) -> NDArray[np.float32]:
    """sound_cleanup._smooth (centred box, edges repeated) with scipy's box filter."""
    from scipy.ndimage import uniform_filter1d

    out = values.astype(np.float32)
    for axis, width in ((0, frames), (1, bins)):
        if width > 1:
            out = uniform_filter1d(out, width, axis=axis, mode="nearest")
    return out


def voice_band(frequencies: NDArray[np.float64]) -> NDArray[np.float64]:
    """1 in the voice range, raised-cosine edges 50 Hz below and 200 Hz above it."""
    low, high = VOICE_BAND
    band = np.zeros_like(frequencies)
    band[(frequencies >= low) & (frequencies <= high)] = 1.0
    rise = (frequencies > low - 50) & (frequencies < low)
    band[rise] = 0.5 - 0.5 * np.cos(np.pi * (frequencies[rise] - (low - 50)) / 50)
    fall = (frequencies > high) & (frequencies < high + 200)
    band[fall] = 0.5 + 0.5 * np.cos(np.pi * (frequencies[fall] - high) / 200)
    return band


def _box3(values: NDArray[np.float32]) -> NDArray[np.float32]:
    """_smooth_fast(values, 3, 3) (a centred 3 x 3 box, edges repeated) by array shifts: a
    ten-minute clip has some 112,000 frames, and the box filter along frames was slow."""
    third = np.float32(1 / 3)
    v = values.astype(np.float32)
    rows = np.empty_like(v)  # along frames
    rows[1:-1] = v[:-2] + v[1:-1] + v[2:]
    rows[0] = 2 * v[0] + v[min(1, len(v) - 1)]
    rows[-1] = 2 * v[-1] + v[max(0, len(v) - 2)]
    rows *= third
    out = np.empty_like(rows)  # along bins
    out[:, 1:-1] = rows[:, :-2] + rows[:, 1:-1] + rows[:, 2:]
    out[:, 0] = 2 * rows[:, 0] + rows[:, min(1, rows.shape[1] - 1)]
    out[:, -1] = 2 * rows[:, -1] + rows[:, max(0, rows.shape[1] - 2)]
    out *= third
    return out


def _time_box(values: NDArray[np.float32], width: int) -> NDArray[np.float32]:
    """_smooth_fast(values, width, 1): a centred box of `width` (odd) frames, edges repeated,
    summed by doubling instead of a filter pass over every frame."""
    half = width // 2
    padded = np.concatenate([np.repeat(values[:1], half, axis=0), values, np.repeat(values[-1:], half, axis=0)])
    total = np.zeros((len(values), values.shape[1]), np.float32)
    block, span, start = padded.astype(np.float32), 1, 0
    remaining = width
    while remaining:
        if remaining & 1:
            total += block[start:start + len(values)]
            start += span
        remaining >>= 1
        if remaining:
            block = block[:-span] + block[span:]
            span *= 2
    return total / np.float32(width)


def _widen(mask: NDArray[np.bool_], bins: int) -> NDArray[np.bool_]:
    """Each bin open when one within `bins` bins of it is open."""
    out = mask.copy()
    for k in range(1, bins + 1):
        out[:, k:] |= mask[:, :-k]
        out[:, :-k] |= mask[:, k:]
    return out


def _hold(mask: NDArray[np.bool_], before: int, after: int) -> NDArray[np.bool_]:
    """Each frame open when the mask is open within `after` frames before it (the tail
    kept) or `before` frames after it (the attack kept); closed beyond the ends. Windows
    of 1, 2, 4 ... frames joined by doubling, then two overlapping ones cover the span."""
    count, width = len(mask), before + after + 1
    pad = np.zeros((1, mask.shape[1]), bool)
    level = np.concatenate([np.repeat(pad, after, axis=0), mask, np.repeat(pad, before, axis=0)])
    span = 1
    while span * 2 <= width:
        level = level[:-span] | level[span:]
        span *= 2
    return np.asarray(level[:count] | level[width - span:width - span + count])


def gate_profile(magnitude: NDArray[np.float32], exclude: NDArray[np.bool_]) -> NDArray[np.float32]:
    """The noise level each bin's gate compares with, over the sound (every few frames:
    neighbouring frames overlap), silenced frames left out. Most calls fill a bin for far
    less than half the time, and the level is taken low in each bin's spread
    (GATE_QUANTILE) and scaled to steady noise's median, so even a caller holding one pitch
    for most of the sound does not lift it far. The Clean button's profile (the quietest
    0.75 s) falls back to the quietest single frames on steady noise, which put the gate's
    level too low: it opened on ordinary noise peaks, faint puffs (NOTE 223)."""
    keep = np.flatnonzero(~exclude) if (~exclude).sum() >= 16 else np.arange(len(magnitude))
    keep = keep[:: max(1, len(keep) // 20000)]
    level = np.quantile(magnitude[keep], GATE_QUANTILE, axis=0) * GATE_QUANTILE_SCALE
    return (level + 1e-9).astype(np.float32)


def call_mask(magnitude: NDArray[np.float32], noise: NDArray[np.float32], rate: int) -> NDArray[np.float32]:
    """Where a call is, 0 to 1. Found on the magnitude averaged over GATE_FRAMES frames in
    its own bin, so a lone noise peak does not open it; then held open GATE_BINS bins either
    side, GATE_BEFORE_S before and GATE_AFTER_S after (attacks and tails kept whole); then
    lightly smoothed against a fluttering edge. A bird's tone fills one to three bins:
    averaging the mask over 750 Hz (the Clean button's) left it at about a fifth, which
    turned the bird down about as much as the noise (NOTE 221)."""
    found = _time_box(magnitude, GATE_FRAMES) > GATE_THRESHOLD * noise
    found = _widen(found, GATE_BINS)
    before = max(1, round(GATE_BEFORE_S * rate / HOP))
    after = max(1, round(GATE_AFTER_S * rate / HOP))
    return np.clip(_box3(_hold(found, before, after).astype(np.float32)), 0.0, 1.0)


def spectral(samples: NDArray[np.float64], rate: int, strength_db: float, voice_gain: float) -> NDArray[np.float64]:
    """One spectral pass for Improved: steady noise lowered by strength_db outside the
    calls (call_mask), and the voice range turned down to voice_gain by the same amount
    over the whole sound: constant in time, a real (zero-phase) gain per frequency, no
    fades. The Clean button's and the listening passes' filters are not used here."""
    noise_on = strength_db > 0.05
    voices_on = voice_gain < 1.0
    if not (noise_on or voices_on) or len(samples) < STFT_FRAME * 2:
        return samples
    as32 = samples.astype(np.float32)
    spectrum, window = _stft_fast(as32)
    frequencies = np.fft.rfftfreq(STFT_FRAME, 1 / rate)
    gain = np.ones(spectrum.shape, np.float32)
    if noise_on:
        floor = 10 ** (-strength_db / 20)
        magnitude = np.abs(spectrum).astype(np.float32)
        noise = gate_profile(magnitude, silenced_frames(as32)[: len(magnitude)])

        gain *= (floor + (1 - floor) * call_mask(magnitude, noise, rate)).astype(np.float32)
    if voices_on:
        gain *= (1.0 - (1.0 - voice_gain) * voice_band(frequencies)).astype(np.float32)[None, :]
    return _istft_fast((spectrum * gain).astype(np.complex64), window, len(as32)).astype(np.float64)


def reduce_noise(samples: NDArray[np.float64], rate: int, strength_db: float) -> NDArray[np.float64]:
    return spectral(samples, rate, strength_db, 1.0)


def turn_down_voices(samples: NDArray[np.float64], rate: int, improve: Improve) -> NDArray[np.float64]:
    return spectral(samples, rate, 0.0, improve.clamped(rate).voice_gain())


def set_loudness(samples: NDArray[np.float64], improve: Improve) -> NDArray[np.float64]:
    """Toward the target RMS: at most +20 dB and peaks at most 3 dB into the limiter at
    the middle (the Clean button), up to +30 dB and 9 dB at the loud end; then limited."""
    rms = float(np.sqrt(np.mean(samples**2))) if len(samples) else 0.0
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    push = max(0.0, improve.loudness - 0.5) * 2
    out = samples
    if rms > 1e-7 and peak > 1e-6:
        target = 10 ** (improve.target_dbfs() / 20)
        cap = 10 ** ((20.0 + 10.0 * push) / 20)
        guard = 10 ** ((3.0 + 6.0 * push) / 20) * 10 ** (-1 / 20)
        out = samples * min(cap, target / rms, guard / peak)
    return _limit(out.astype(np.float32)).astype(np.float64)


def before_loudness(samples: NDArray[np.float64], rate: int, improve: Improve) -> NDArray[np.float64]:
    """Pitch range, then noise and voices in one spectral pass; no level change."""
    chosen = improve.clamped(rate)
    out = pitch_range(samples.astype(np.float64), rate, chosen.low_hz, chosen.high_hz)
    return spectral(out, rate, chosen.noise_db(), chosen.voice_gain())


def improve_samples(samples: NDArray[np.float32], rate: int, improve: Improve) -> NDArray[np.float32]:
    """The improved copy of float samples. The speech detector does not steer it: the
    voice range is turned down over the whole sound, or left as recorded (switch off)."""
    chosen = improve.clamped(rate)
    return set_loudness(before_loudness(samples.astype(np.float64), rate, chosen), chosen).astype(np.float32)


def improved_wav(data: bytes, improve: Improve) -> bytes:
    """A 16-bit WAV of the improved sound, at the rate of the input."""
    samples, rate = read_wav(data)
    return write_wav(improve_samples(samples, rate, improve), rate)
