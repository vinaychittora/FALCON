# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Speech in sound that is about to leave the PC: Silero VAD (MIT licence,
github.com/snakers4/silero-vad, release v6.3, the TorchScript model file only).

Run only when an outgoing copy is made, on the processor. If the model file is
missing or is not the pinned file, nothing is claimed: callers share no sound.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from app.config import Settings

log = logging.getLogger(__name__)

MODEL_FILE = Path("silero-vad") / "silero_vad.jit"
MODEL_SHA256 = "07b3e9d41c520f59db3ca3f38fb944eb87e641bc3108ba14254f062b3fd9b24a"
RATE = 16000
WINDOW = 512  # samples at 16 kHz per model step (32 ms)
# Privacy errs towards cutting: a lower bar than Silero's own 0.5, wide padding so the
# first and last syllables go too, and short pauses inside a sentence stay cut. Check of
# 11 Dec 2026 (synthetic voices over the yard at -10/0/+10 dB, 32 bird records): 0.25
# silenced >= 99 % of speech in every clip and cut 2.6 % of bird sound; 0.35 left 15 %
# of the quietest voice, 0.5 left 44 %.
THRESHOLD = 0.25
PAD_S = 0.5
JOIN_GAP_S = 0.8
# A faint voice under the yard's rumble (10 dB below it) was found only about half the
# time (natural speech, 11 Dec 2026). A second pass hears a prepared copy: rumble cut
# below 250 Hz and the quiet floor raised to about -30 dBFS (+40 dB at most). Its spans
# are added to the first pass's, so it can only cut more.
PREP_LOW_CUT_HZ = 250.0
PREP_FLOOR_DBFS = -30.0
PREP_MAX_GAIN_DB = 40.0
# Bar of the second pass (the first stays at 0.25). 11 Dec 2026, 32 bird records (674 s)
# and two computer-made voices 15 dB under the yard: 0.25 cut 11.4 % of bird time
# (voices 99/100 %), 0.35 8.4 % (98/100 %), 0.5 6.3 % (95/100 %), 0.7 4.2 % (60/92 %).
# 0.5 was chosen over the 6 % rule (which gave 0.7): it catches 95/100 % of the voices
# at -15 dB instead of 60/92 %, for 6.3 % of bird time cut instead of 4.2 %. This is
# sound nobody listens to before it leaves, so the better catch wins.
SECOND_THRESHOLD = 0.5

_lock = threading.Lock()
_model: Any = None
_failed = False


def model_path() -> Path:
    return Settings().model_dir / MODEL_FILE


def _load() -> Any:
    """The model, or None when the file is missing or not the pinned one."""
    global _model, _failed
    with _lock:
        if _model is not None or _failed:
            return _model
        path = model_path()
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            log.warning("No speech detector at %s: sound leaving the PC stays unchecked", path)
            _failed = True
            return None
        if digest != MODEL_SHA256:
            log.warning("The speech detector file %s is not the pinned one: not used", path)
            _failed = True
            return None
        import torch

        _model = torch.jit.load(str(path), map_location="cpu").eval()
        return _model


def available() -> bool:
    return _load() is not None


def _resample(samples: NDArray[np.float32], rate: int) -> NDArray[np.float32]:
    if rate == RATE:
        return samples.astype(np.float32)
    from math import gcd

    from scipy.signal import resample_poly

    g = gcd(rate, RATE)
    return resample_poly(samples, RATE // g, rate // g).astype(np.float32)


def prepared(audio: NDArray[np.float32], rate: int = RATE) -> NDArray[np.float32]:
    """The second pass's input: a 4th-order Butterworth low cut by magnitude at 250 Hz,
    then the median 100 ms level raised to about -30 dBFS (0 to +40 dB), soft-limited."""
    if audio.size == 0:
        return audio.astype(np.float32)
    spectrum = np.fft.rfft(audio.astype(np.float64))
    f = np.fft.rfftfreq(audio.size, 1 / rate)
    spectrum *= 1 / np.sqrt(1 + (PREP_LOW_CUT_HZ / np.maximum(f, 1e-6)) ** 8)
    cut = np.fft.irfft(spectrum, audio.size)
    frame = rate // 10
    frames = cut[: max(frame, cut.size // frame * frame)]
    if frames.size >= frame:
        levels = np.sqrt(np.mean(frames.reshape(-1, frame) ** 2, axis=1))
    else:
        levels = np.array([np.sqrt(np.mean(cut ** 2))])
    floor_db = 20 * np.log10(max(float(np.median(levels)), 1e-9))
    gain_db = min(PREP_MAX_GAIN_DB, max(0.0, PREP_FLOOR_DBFS - floor_db))
    return np.tanh(cut * 10 ** (gain_db / 20)).astype(np.float32)


def union(*lists: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """All spans of all lists, overlapping or touching ones merged."""
    merged: list[tuple[float, float]] = []
    for a, b in sorted(span for spans in lists for span in spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _probabilities(audio: NDArray[np.float32]) -> NDArray[np.float32]:
    model = _load()
    if model is None:
        raise RuntimeError("No speech detector")
    import torch

    steps = int(np.ceil(audio.size / WINDOW))
    audio = np.pad(audio, (0, steps * WINDOW - audio.size))
    probabilities = np.zeros(steps, dtype=np.float32)
    with _lock, torch.inference_mode():
        model.reset_states()
        for i in range(steps):
            chunk = torch.from_numpy(audio[i * WINDOW:(i + 1) * WINDOW])
            probabilities[i] = float(model(chunk, RATE).item())
        model.reset_states()
    return probabilities


def speech_spans(samples: NDArray[np.float32], rate: int, *, threshold: float = THRESHOLD,
                 pad_s: float = PAD_S, join_gap_s: float = JOIN_GAP_S,
                 second_pass: bool = False,
                 second_threshold: float = SECOND_THRESHOLD) -> list[tuple[float, float]]:
    """Seconds to silence: steps at or above the threshold, padded, and joined across
    short pauses, clipped to the clip; with second_pass also those of the prepared
    copy (at second_threshold), united. The second pass is for sound that leaves with
    nobody listening first (friends' copy, Camtrap export); posting, which the owner previews
    themselves, uses the first pass only."""
    audio = _resample(np.asarray(samples, dtype=np.float32), rate)
    length = len(samples) / rate
    first = _spans(_probabilities(audio), length, threshold, pad_s, join_gap_s)
    if not second_pass:
        return first
    return union(first, _spans(_probabilities(prepared(audio)), length, second_threshold, pad_s, join_gap_s))


def _spans(probabilities: NDArray[np.float32], length: float, threshold: float,
           pad_s: float, join_gap_s: float) -> list[tuple[float, float]]:
    step = WINDOW / RATE
    spans: list[tuple[float, float]] = []
    for i in np.flatnonzero(probabilities >= threshold):
        a, b = max(0.0, i * step - pad_s), min(length, (i + 1) * step + pad_s)
        if spans and a <= spans[-1][1] + join_gap_s:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    return [(round(a, 3), round(b, 3)) for a, b in spans]
