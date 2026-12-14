# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Improved sound for posting (13 Dec 2026): Original stays bit for bit, the post sends
the previewed bytes, and the four sliders do what they say. Computer-made tones only."""

import io
import math
import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.api.inaturalist import SoundTrim, improve_from_query
from app.media.sound_improve import (
    Improve,
    before_loudness,
    improve_samples,
    pitch_range,
    turn_down_voices,
)
from app.services.inaturalist import extract_wav
from app.services.outgoing import silence_wav, within
from tests.test_inaturalist import NODES, UPLOADS, Recorder, posting_service

RATE = 48000
CLEAN_DIGESTS = {"clean": "ae05451c5d0db2f9", "clean_to_play": "cb09f11385aacd56"}


def tone(hz: float, seconds: float = 3.0, dbfs_rms: float = -20.0) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return np.sqrt(2) * 10 ** (dbfs_rms / 20) * np.sin(2 * np.pi * hz * t)


def level(samples: np.ndarray, hz: float, a: float = 0.5, b: float = 2.5) -> float:
    """dB of one tone's amplitude in a..b seconds (projection on sine and cosine)."""
    part = samples[int(a * RATE):int(b * RATE)].astype(np.float64)
    t = (np.arange(len(part)) + int(a * RATE)) / RATE
    s = 2 * np.mean(part * np.sin(2 * np.pi * hz * t))
    c = 2 * np.mean(part * np.cos(2 * np.pi * hz * t))
    return 20 * math.log10(math.hypot(s, c) + 1e-12)


def rms_db(samples: np.ndarray) -> float:
    return 10 * math.log10(float(np.mean(samples.astype(np.float64) ** 2)) + 1e-20)


def test_a_tone_outside_the_pitch_range_drops_40_db_and_one_inside_stays_within_1_db() -> None:
    low, inside, high = tone(100), tone(1000), tone(12000)
    for outside in (low, high):
        cut = pitch_range(outside, RATE, 250.0, 6000.0)
        assert level(cut, 100 if outside is low else 12000) - level(outside, 100 if outside is low else 12000) <= -40
    kept = pitch_range(inside, RATE, 250.0, 6000.0)
    assert abs(level(kept, 1000) - level(inside, 1000)) <= 1.0
    assert pitch_range(inside, RATE, 20.0, 0.49 * RATE) is inside  # both handles open: untouched


def test_loudness_reaches_its_target_and_never_clips() -> None:
    quiet = tone(1000, dbfs_rms=-40)
    out = improve_samples(quiet.astype(np.float32), RATE, Improve(loudness=0.5, noise=0.0, voices_on=False))
    assert abs(rms_db(out) - (-20.0)) <= 1.0
    louder = improve_samples(quiet.astype(np.float32), RATE, Improve(loudness=0.75, noise=0.0, voices_on=False))
    assert abs(rms_db(louder) - (-15.0)) <= 1.0
    noise = np.random.default_rng(1).uniform(-1, 1, 3 * RATE)  # full scale: the limiter must hold
    loud = improve_samples(noise.astype(np.float32), RATE, Improve(loudness=1.0, noise=0.0, low_hz=20))
    assert float(np.max(np.abs(loud))) <= 10 ** (-1 / 20) + 1e-6


def test_voices_are_turned_down_evenly_over_the_whole_sound_and_the_band_above_stays() -> None:
    voice, bird = tone(1000, 4.0), tone(6000, 4.0)
    mixed = voice + bird
    middle = turn_down_voices(mixed, RATE, Improve(voices=0.5))
    drops = [level(middle, 1000, a, a + 0.5) - level(mixed, 1000, a, a + 0.5) for a in (0.2, 1.0, 1.8, 2.6, 3.3)]
    assert all(-18.5 <= d <= -17.5 for d in drops) and max(drops) - min(drops) < 0.1  # the same everywhere
    assert abs(level(middle, 6000, 0.2, 3.8) - level(mixed, 6000, 0.2, 3.8)) <= 0.1  # above the range: kept
    left = turn_down_voices(mixed, RATE, Improve(voices=0.0))
    assert -6.5 <= level(left, 1000, 0.2, 3.8) - level(mixed, 1000, 0.2, 3.8) <= -5.5
    right = turn_down_voices(mixed, RATE, Improve(voices=1.0))
    assert level(right, 1000, 0.2, 3.8) - level(mixed, 1000, 0.2, 3.8) <= -40
    assert turn_down_voices(mixed, RATE, Improve(voices=1.0, voices_on=False)) is mixed  # off: as recorded
    # Zero phase, no fades: the waveform keeps its timing (a click stays where it was).
    click = np.zeros(2 * RATE)
    click[RATE] = 1.0
    out = turn_down_voices(click, RATE, Improve(voices=0.5))
    assert int(np.argmax(np.abs(out))) == RATE


def test_the_improved_gate_keeps_a_birds_level_attack_and_tail() -> None:
    """A call 12 dB above made-up steady noise: its band within 1 dB (Voices off), the
    noise between its notes still about 8 dB down or more, the note timing unchanged."""
    rng = np.random.default_rng(221)
    n = 4 * RATE
    noise = rng.normal(0, 0.01, n)
    call = np.zeros(n)
    t = np.arange(int(0.12 * RATE)) / RATE
    shape = np.minimum(1, t / 0.01) * np.exp(-np.maximum(0, t - 0.06) / 0.015)
    starts = [0.5 + 0.4 * i for i in range(6)]
    for s in starts:
        i = int(s * RATE)
        call[i:i + len(t)] += 0.08 * shape * np.sin(2 * np.pi * 2500 * t)
    x = call + noise
    y = before_loudness(x, RATE, Improve(voices_on=False))
    inside = np.zeros(n, bool)
    for s in starts:
        inside[int(s * RATE):int((s + 0.09) * RATE)] = True
    assert abs(level(y, 2500, 0.5, 2.6) - level(x, 2500, 0.5, 2.6)) <= 1.0
    gap = slice(int(3.0 * RATE), int(3.9 * RATE))
    assert rms_db(y[gap]) <= rms_db(x[gap]) - 8
    from scipy.signal import hilbert
    for s in starts:  # the attack still rises in the same 10 ms and the tail is not cut short
        a, b = int(s * RATE), int((s + 0.11) * RATE)
        ex, ey = np.abs(hilbert(x[a:b])), np.abs(hilbert(y[a:b]))
        assert abs(int(np.argmax(ey > 0.5 * ey.max())) - int(np.argmax(ex > 0.5 * ex.max()))) < 0.002 * RATE
        tail = slice(int(0.07 * RATE), int(0.09 * RATE))
        assert abs(20 * math.log10(ey[tail].mean() / ex[tail].mean())) <= 1.0

def test_noise_at_zero_changes_nothing_and_values_are_clamped() -> None:
    from app.media.sound_improve import reduce_noise

    hiss = np.random.default_rng(2).normal(0, 0.01, 3 * RATE)
    assert reduce_noise(hiss, RATE, 0.0) is hiss
    assert rms_db(reduce_noise(hiss, RATE, 12.0)) < rms_db(hiss) - 6
    wild = Improve(loudness=9, noise=-3, low_hz=float("nan"), high_hz=1e9, voices=float("inf")).clamped(RATE)
    assert wild == Improve(loudness=1.0, noise=0.0, low_hz=250.0, high_hz=0.49 * RATE, voices=0.5)
    assert improve_from_query(False, 0, 0, 0, 0, 0) is None
    assert improve_from_query(True, 0.2, 0.3, 300, 5000, 0.4) == Improve(0.2, 0.3, 300, 5000, 0.4, True)
    assert improve_from_query(True, 0.2, 0.3, 300, 5000, 0.4, False) == Improve(0.2, 0.3, 300, 5000, 0.4, False)
    with pytest.raises(ValueError):
        SoundTrim.model_validate({"start": 1, "end": 2, "improve": {"gain": 3}})


def test_the_fast_spectral_pass_matches_the_clean_buttons() -> None:
    from app.media import sound_cleanup
    from app.media.sound_improve import _istft_fast, _stft_fast

    x = np.random.default_rng(3).normal(0, 0.1, 2 * RATE + 123).astype(np.float32)
    slow, _ = sound_cleanup._stft(x)
    fast, window = _stft_fast(x)
    assert fast.shape == slow.shape and np.allclose(fast, slow, atol=1e-4)
    assert np.allclose(_istft_fast(fast, window, len(x)), sound_cleanup._istft(slow, window, len(x)), atol=1e-5)
    assert np.allclose(_istft_fast(fast, window, len(x)), x, atol=1e-4)  # it gives the sound back
    from app.media.sound_improve import _smooth_fast

    mask = (np.random.default_rng(4).random((300, 513)) > 0.7).astype(np.float32)
    for frames, bins in ((18, 16), (7, 5), (3, 3)):
        assert np.allclose(_smooth_fast(mask, frames, bins), sound_cleanup._smooth(mask, frames, bins), atol=1e-5)


def test_the_gates_fast_steps_do_what_the_slow_ones_did() -> None:
    from app.media.sound_improve import _box3, _hold, _smooth_fast, _time_box, _widen

    values = np.random.default_rng(6).random((400, 513)).astype(np.float32)
    assert np.allclose(_box3(values), _smooth_fast(values, 3, 3), atol=1e-5)
    for width in (1, 3, 9, 15):
        assert np.allclose(_time_box(values, width), _smooth_fast(values, width, 1), atol=1e-5)
    mask = np.zeros((80, 7), bool)
    mask[40, 3] = True
    held = _hold(mask, 4, 23)
    assert np.nonzero(held[:, 3])[0].tolist() == list(range(36, 64))  # 4 frames before, 23 after
    assert not held[:, [0, 1, 2, 4, 5, 6]].any()
    assert np.nonzero(_widen(mask, 2)[40])[0].tolist() == [1, 2, 3, 4, 5]
    edge = np.zeros((10, 1), bool)
    edge[0, 0] = edge[9, 0] = True
    assert _hold(edge, 2, 3)[:, 0].tolist() == [True] * 4 + [False] * 3 + [True] * 3


def test_the_clean_buttons_and_the_listening_filters_stay_bit_for_bit() -> None:
    """Improved has its own gate; clean() and clean_to_play() are not changed (digest of a
    fixed made-up input, taken on 0d4577b before NOTE 221)."""
    import hashlib

    from app.media import sound_cleanup

    x = np.random.default_rng(5).normal(0, 0.05, 3 * RATE).astype(np.float32)
    x[RATE:RATE + 4800] += 0.3 * np.sin(2 * np.pi * 2000 * np.arange(4800) / RATE).astype(np.float32)
    digest = {name: hashlib.sha256(fn(x, RATE).astype(np.float32).tobytes()).hexdigest()[:16]
              for name, fn in (("clean", sound_cleanup.clean), ("clean_to_play", sound_cleanup.clean_to_play))}
    assert digest == CLEAN_DIGESTS


def test_original_is_unchanged_bit_for_bit(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.inference import speech

    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "speech_spans", lambda samples, rate, **kw: [(3.0, 4.0)])
    service = posting_service(tmp_path, Recorder(UPLOADS))
    visit = service.visit("v1", None)
    reference = silence_wav(extract_wav(service.wav, 2.0, 8.0, 48000), within([(3.0, 4.0)], 2.0, 8.0))
    assert service.sound_wav(visit, 2.0, 8.0) == reference == service.sound_wav(visit, 2.0, 8.0, improve=None)
    assert service.sound_wav(visit, 2.0, 8.0, improve=Improve()) != reference


def test_the_post_sends_the_improved_bytes_he_heard(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.inference import speech

    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "speech_spans", lambda samples, rate, **kw: [(3.0, 4.0)])
    mock = Recorder(UPLOADS)
    service = posting_service(tmp_path, mock)
    chosen = Improve(loudness=0.6, noise=0.3, low_hz=400, high_hz=9000, voices=0.5)
    previewed = service.sound_wav(service.visit("v1", None), 2.0, 8.0, improve=chosen)
    with wave.open(io.BytesIO(previewed)) as reader:
        samples = np.frombuffer(reader.readframes(reader.getnframes()), "<i2")
    assert samples[48000:96000].any()  # 3-4 s: not silenced
    service.post("v1", None, NODES, ["f1"], (2.0, 8.0), "", sound_improve=chosen)
    upload = next(r for r in mock.requests if r.url.path.endswith("/observation_sounds"))
    assert previewed[44:] in upload.content


def test_without_a_speech_check_improved_sound_follows_the_switch_only(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.inference import speech

    monkeypatch.setattr(speech, "available", lambda: False)
    mock = Recorder(UPLOADS)
    service = posting_service(tmp_path, mock)
    sound = service.preview("v1", None, NODES)["sound"]
    assert sound["speech"] is None and sound["note"].startswith("FALCON has not checked this sound")
    full = Improve(voices=1.0, voices_on=False, noise=0.0, low_hz=20, loudness=0.5)
    previewed = service.sound_wav(service.visit("v1", None), 2.0, 8.0, improve=full)
    with wave.open(io.BytesIO(previewed)) as reader:
        samples = np.frombuffer(reader.readframes(reader.getnframes()), "<i2").astype(np.float64)
    third = len(samples) // 6
    assert abs(rms_db(samples[third:2 * third]) - rms_db(samples[3 * third:4 * third])) < 0.5  # nothing turned down
    service.post("v1", None, NODES, ["f1"], (2.0, 8.0), "", sound_improve=full)
    upload = next(r for r in mock.requests if r.url.path.endswith("/observation_sounds"))
    assert previewed[44:] in upload.content


def test_the_improved_sound_picture_is_a_png(tmp_path: Path) -> None:
    service = posting_service(tmp_path, Recorder(UPLOADS))
    visit = service.visit("v1", None)
    plain, better = service.sound_spectrogram(visit), service.sound_spectrogram(visit, Improve(high_hz=2000))
    assert plain[:8] == better[:8] == b"\x89PNG\r\n\x1a\n" and plain != better


def test_review_improved_renders_the_whole_clip_on_request_and_stores_nothing(tmp_path: Path) -> None:
    """Review's Improved: the posting page's function over the whole saved clip, voices on,
    no speech check; nothing new on disk; Original and Clean untouched. Made-up sound."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.evidence import router
    from app.media.sound_cleanup import write_wav
    from app.media.sound_improve import improved_wav
    from app.storage.database import Database
    from app.storage.evidence import EvidenceStore

    store = EvidenceStore(Database(tmp_path / "falcon.sqlite3"), tmp_path / "evidence")
    record = store.create("a" * 24, "b" * 24, "audio", "2026-12-13T10:00:00+00:00", 0, 4000)
    path = store.root / f"{record.evidence_id}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    clip = write_wav((tone(1000, 4.0) + tone(6000, 4.0)).astype(np.float32), RATE)
    path.write_bytes(clip)
    store.complete(record.evidence_id, {"status": "ready", "path": path, "duration_ms": 4000,
                                        "actual_start_ms": 0, "actual_end_ms": 4000})
    app = FastAPI()
    app.state.evidence = store
    app.include_router(router)
    before = sorted(p.name for p in store.root.iterdir())
    with TestClient(app) as client:
        response = client.get(f"/api/evidence/{record.evidence_id}/improved.wav?loudness=0.50&noise=0.50"
                              "&low_hz=250&high_hz=24000&voices=0.50")
    assert response.status_code == 200 and response.headers["content-type"] == "audio/wav"
    assert response.content == improved_wav(clip, Improve(voices=0.5, voices_on=True))
    assert sorted(p.name for p in store.root.iterdir()) == before  # nothing stored
    assert path.read_bytes() == clip  # the saved clip unchanged
    with wave.open(io.BytesIO(response.content)) as reader:
        out = np.frombuffer(reader.readframes(reader.getnframes()), "<i2").astype(np.float64) / 32768
    assert len(out) == len(tone(1000, 4.0))  # the whole clip, nothing trimmed
    assert level(out, 1000) - level(out, 6000) < -15  # voices range turned down over all of it


def test_review_pictures_follow_the_version_and_store_nothing(tmp_path: Path) -> None:
    """Review's sound picture for Clean and Improved (13 Dec 2026): the same renderer, size
    and axes as the stored picture, of exactly what each version plays; voices_on reaches
    the improved sound; nothing new stored, the saved clip and its picture untouched.
    Computer-made sound only."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from PIL import Image

    from app.api import evidence as evidence_api
    from app.media.sound_cleanup import clean_to_play, read_wav, spectrogram_png, write_wav
    from app.media.sound_improve import improved_wav
    from app.storage.database import Database
    from app.storage.evidence import EvidenceStore

    store = EvidenceStore(Database(tmp_path / "falcon.sqlite3"), tmp_path / "evidence")
    record = store.create("a" * 24, "b" * 24, "audio", "2026-12-13T10:00:00+00:00", 0, 4000)
    path = store.root / f"{record.evidence_id}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    clip = write_wav((tone(1000, 4.0) + tone(6000, 4.0)).astype(np.float32), RATE)
    path.write_bytes(clip)
    store.complete(record.evidence_id, {"status": "ready", "path": path, "duration_ms": 4000,
                                        "actual_start_ms": 0, "actual_end_ms": 4000})
    app = FastAPI()
    app.state.evidence = store
    app.include_router(evidence_api.router)
    base = f"/api/evidence/{record.evidence_id}"
    query = "?loudness=0.50&noise=0.70&low_hz=250&high_hz=24000&voices=0.50"
    evidence_api._IMPROVED.clear()
    with TestClient(app) as client:
        stored = client.get(f"{base}/spectrogram.png").content
        clean_wav = client.get(f"{base}/clean.wav").content
        before = sorted(p.name for p in store.root.iterdir())
        on_png = client.get(f"{base}/improved.png{query}&voices_on=true")
        on_wav = client.get(f"{base}/improved.wav{query}&voices_on=true").content
        off_wav = client.get(f"{base}/improved.wav{query}&voices_on=false").content
        off_png = client.get(f"{base}/improved.png{query}&voices_on=false").content
        clean_png = client.get(f"{base}/clean.png")
        stored_after = client.get(f"{base}/spectrogram.png").content
    assert on_png.status_code == 200 and on_png.headers["content-type"] == "image/png"
    assert clean_png.status_code == 200 and clean_png.headers["content-type"] == "image/png"
    # Exactly the picture of what each version plays.
    assert on_png.content == spectrogram_png(*read_wav(on_wav))
    assert off_png == spectrogram_png(*read_wav(off_wav))
    assert clean_png.content == spectrogram_png(*read_wav(clean_wav))
    assert on_wav != off_wav and on_png.content != off_png  # the switch reaches the sound
    assert on_wav == improved_wav(clip, Improve(noise=0.7, voices=0.5, voices_on=True))
    # Same size as the stored picture: the play line and the call mark keep their places.
    sizes = {Image.open(io.BytesIO(data)).size for data in (stored, on_png.content, off_png, clean_png.content)}
    assert len(sizes) == 1
    assert sorted(p.name for p in store.root.iterdir()) == before  # nothing new stored
    assert path.read_bytes() == clip and stored_after == stored  # saved clip and picture untouched
    assert clean_wav == write_wav(clean_to_play(*read_wav(clip)), RATE)  # Clean as before
    assert len(evidence_api._IMPROVED) <= evidence_api._IMPROVED_KEEP  # a small cache only


def test_the_improved_cache_is_bounded_and_made_once_per_ask(tmp_path: Path, monkeypatch: Any) -> None:
    """At most 3 copies and 64 MB; a copy above the bound is not kept; two asks at once for
    the same clip and settings make it once. Computer-made sound only."""
    import threading
    import time
    from types import SimpleNamespace

    from app.api import evidence as evidence_api
    from app.media.sound_cleanup import write_wav

    path = tmp_path / "clip.wav"
    path.write_bytes(write_wav(tone(1000, 1.0).astype(np.float32), RATE))
    monkeypatch.setattr(evidence_api, "_audio_source", lambda request, evidence_id: path)
    calls: list[int] = []
    size = {"n": 1000}

    def slow(data: bytes, choice: Improve) -> bytes:
        calls.append(1)
        time.sleep(0.3)
        return b"x" * size["n"]

    monkeypatch.setattr(evidence_api, "improved_wav", slow)
    evidence_api._IMPROVED.clear()
    request = SimpleNamespace()
    results: list[bytes] = []
    threads = [threading.Thread(target=lambda: results.append(evidence_api._improved(request, "e1", Improve())))
               for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1 and len(results) == 2 and results[0] == results[1]  # made once
    size["n"] = evidence_api._IMPROVED_BYTES + 1  # too big to keep
    evidence_api._improved(request, "e1", Improve(noise=0.9))
    assert len(evidence_api._IMPROVED) == 1
    size["n"] = 30 * 1024 * 1024  # three of these would pass 64 MB: the oldest leave
    for noise in (0.1, 0.2, 0.3):
        evidence_api._improved(request, "e1", Improve(noise=noise))
    assert sum(map(len, evidence_api._IMPROVED.values())) <= evidence_api._IMPROVED_BYTES
    assert len(evidence_api._IMPROVED) == 2 and not evidence_api._IMPROVED_MAKING
    evidence_api._IMPROVED.clear()

def test_the_gate_stays_shut_on_steady_noise_alone() -> None:
    """No puffs over the floor (NOTE 223): steady made-up rumble plus hiss, nothing else.
    The Clean button's quietest-frames profile let the gate open on 12 % of it."""
    from app.media.sound_cleanup import silenced_frames
    from app.media.sound_improve import HOP as _HOP
    from app.media.sound_improve import STFT_FRAME, _stft_fast, call_mask, gate_profile

    rng = np.random.default_rng(11)
    n = 20 * RATE
    spectrum = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    f = np.maximum(f, 100.0)  # rumble, but no drift below 100 Hz (the real path cuts below 250 Hz)
    x = np.fft.irfft(spectrum * (1 / f + 0.002 * (f > 2000)), n)
    x = (0.03 * x / np.sqrt(np.mean(x**2))).astype(np.float32)
    stft, _ = _stft_fast(x)
    magnitude = np.abs(stft).astype(np.float32)
    mask = call_mask(magnitude, gate_profile(magnitude, silenced_frames(x)[: len(magnitude)]), RATE)
    band = (np.fft.rfftfreq(STFT_FRAME, 1 / RATE) >= 400) & (np.fft.rfftfreq(STFT_FRAME, 1 / RATE) <= 9000)
    assert _HOP > 0 and float(np.mean(mask[:, band] > 0.05)) < 0.001
    # A bird's tone over the same noise still opens it whole.
    t = np.arange(n) / RATE
    bird = x + (0.03 * np.sin(2 * np.pi * 2500 * t) * ((t > 5) & (t < 6))).astype(np.float32)
    stft, _ = _stft_fast(bird)
    magnitude = np.abs(stft).astype(np.float32)
    mask = call_mask(magnitude, gate_profile(magnitude, silenced_frames(bird)[: len(magnitude)]), RATE)
    tone_bin = int(round(2500 / (RATE / STFT_FRAME)))
    inside = mask[int(5.1 * RATE / _HOP) + 4:int(5.9 * RATE / _HOP) + 4, tone_bin]
    assert float(inside.min()) > 0.95

def test_a_caller_holding_one_pitch_for_most_of_the_sound_keeps_every_note() -> None:
    """A dove or coucal (NOTE 225): one pitch near 500 Hz, 0.6 s on and 0.4 s off for 10 s,
    12 dB above made-up yard noise in its third-octave band, Voices off. The gate stays
    open through every note, the band level within 1 dB, no step inside a note. With the
    bin's median as the noise level the call lifted it and every note was turned down."""
    from scipy.signal import butter, sosfiltfilt

    from app.media.sound_cleanup import silenced_frames
    from app.media.sound_improve import HOP as _HOP
    from app.media.sound_improve import STFT_FRAME, _stft_fast, call_mask, gate_profile

    n, f0 = 12 * RATE, 500.0
    t = np.arange(n) / RATE
    rng = np.random.default_rng(4)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    noise = np.fft.irfft(spectrum / np.sqrt(np.maximum(np.fft.rfftfreq(n, 1 / RATE), 100.0)), n)
    noise *= 10 ** (-35 / 20) / np.sqrt(np.mean(noise**2))
    sos = butter(3, [f0 / 2 ** (1 / 6), f0 * 2 ** (1 / 6)], btype="bandpass", fs=RATE, output="sos")
    notes = [(1.0 + k, 1.6 + k) for k in range(10)]
    envelope = np.zeros(n)
    for a, b in notes:
        envelope = np.maximum(envelope, np.clip(np.minimum(t - a, b - t) / 0.01, 0, 1))
    tone = np.sin(2 * np.pi * f0 * t) * envelope
    tone *= np.sqrt(np.mean(sosfiltfilt(sos, noise) ** 2)) * 10 ** (12 / 20) / np.sqrt(np.mean(tone[envelope >= 1] ** 2))
    x = noise + tone
    y = before_loudness(x, RATE, Improve(voices_on=False))
    x32 = x.astype(np.float32)
    stft, _ = _stft_fast(x32)
    magnitude = np.abs(stft).astype(np.float32)
    mask = call_mask(magnitude, gate_profile(magnitude, silenced_frames(x32)[: len(magnitude)]), RATE)
    k = int(round(f0 / (RATE / STFT_FRAME)))
    centre = (np.arange(len(mask)) * _HOP - STFT_FRAME / 2) / RATE
    bx, by = sosfiltfilt(sos, x), sosfiltfilt(sos, y)
    w = int(0.02 * RATE)
    for a, b in notes:
        inside = (centre >= a + 0.03) & (centre <= b - 0.03)
        assert float(mask[inside, k].min()) > 0.95
        s0, s1 = int((a + 0.03) * RATE), int((b - 0.03) * RATE)
        assert abs(20 * np.log10(np.sqrt(np.mean(by[s0:s1] ** 2)) / np.sqrt(np.mean(bx[s0:s1] ** 2)))) < 1.0
        m = (s1 - s0) // w * w
        ratio = 20 * np.log10(np.sqrt(np.mean(by[s0:s0 + m].reshape(-1, w) ** 2, 1))
                              / np.sqrt(np.mean(bx[s0:s0 + m].reshape(-1, w) ** 2, 1)))
        assert float(ratio.max() - ratio.min()) < 1.0
    # The bin's median as the level: the caller lifts it and the gate stays shut.
    median = (np.median(magnitude, axis=0) + 1e-9).astype(np.float32)
    shut = call_mask(magnitude, median, RATE)
    assert float(shut[(centre >= 1.03) & (centre <= 1.57), k].max()) < 0.05