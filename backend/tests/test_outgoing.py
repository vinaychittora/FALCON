# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Sound that leaves the PC: detected speech silenced; no sound when nothing checked it."""

import io
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import HTTPException

from app.api import evidence as evidence_api
from app.config import media_binary
from app.inference import speech
from app.services import outgoing
from app.services.outgoing import already_cut, has_sound, shared_copy, silence_wav, within
from app.services.stays import make_shared_copy, make_small_copy


def clip(path: Path, *, sound: bool, seconds: int = 4) -> Path:
    inputs = ["-f", "lavfi", "-i", f"testsrc=s=160x120:d={seconds}:r=20"]
    if sound:
        inputs += ["-f", "lavfi", "-i", f"sine=f=1000:d={seconds}:sample_rate=48000"]
    subprocess.run([media_binary("ffmpeg"), "-nostdin", "-v", "error", "-y", *inputs, "-c:v", "libx264",
                    *(["-c:a", "aac", "-ac", "1"] if sound else []), "-shortest", str(path)],
                   check=True, capture_output=True)
    return path


def tone_wav(path: Path, seconds: float = 4.0, rate: int = 16000) -> Path:
    t = np.arange(int(seconds * rate)) / rate
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes((np.sin(2 * np.pi * 1000 * t) * 8000).astype("<i2").tobytes())
    return path


def frames(path: Path) -> int:
    done = subprocess.run([media_binary("ffprobe"), "-v", "error", "-select_streams", "v", "-count_packets",
                           "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                          check=True, capture_output=True, text=True)
    return int(done.stdout.strip())


def levels(path: Path) -> np.ndarray:
    """Mean absolute level per 0.5 s of a file's sound."""
    raw = subprocess.run([media_binary("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
                          "-ar", "16000", "-f", "s16le", "pipe:1"], check=True, capture_output=True).stdout
    samples = np.abs(np.frombuffer(raw, "<i2").astype(float))
    return np.array([samples[i:i + 8000].mean() for i in range(0, len(samples) - 7999, 8000)])


@pytest.fixture
def unchecked(monkeypatch):
    monkeypatch.setattr(speech, "available", lambda: False)


@pytest.fixture
def speech_at_1_to_2(monkeypatch):
    """A stand-in detector that finds speech from 1 to 2 s."""
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "speech_spans", lambda samples, rate, **kw: [(1.0, 2.0)])


def test_old_records_are_recognised_as_already_cut():
    assert already_cut("Sound clip. Seconds with human voices were silenced.")
    assert not already_cut("Sound clip.") and not already_cut(None)
    assert "including any voices" in outgoing.ARCHIVE_SOUND_NOTE


def test_unchecked_sound_never_leaves(tmp_path: Path, unchecked):
    source = clip(tmp_path / "stay.mp4", sound=True)
    assert shared_copy(source, tmp_path / "shared.mp4") is None
    assert has_sound(source) and not has_sound(tmp_path / "shared.mp4")
    assert frames(tmp_path / "shared.mp4") == frames(source) == 80
    with pytest.raises(ValueError):
        shared_copy(tone_wav(tmp_path / "call.wav"), tmp_path / "x.wav")
    small = make_small_copy(source)  # the owner's own 640 px copy keeps its complete sound
    assert small is not None and levels(small)[2:4].min() > 1000
    friends = make_shared_copy(source)
    assert friends is not None and friends.name == "stay.shared.mp4" and not has_sound(friends)


def test_detected_speech_is_silenced_in_every_shared_copy(tmp_path: Path, speech_at_1_to_2):
    source = clip(tmp_path / "stay.mp4", sound=True)
    assert shared_copy(source, tmp_path / "shared.mp4") == [(1.0, 2.0)]
    small = make_small_copy(source)
    assert small is not None and levels(small)[2:4].min() > 1000  # the owner's own copy: complete
    for copy in (tmp_path / "shared.mp4", make_shared_copy(source)):
        assert copy is not None and frames(copy) == 80
        level = levels(copy)
        assert level[2:4].max() < 50  # 1-2 s: silenced (AAC leaves a faint edge)
        assert level[0] > 1000 and level[5:7].min() > 1000  # the rest keeps its sound
    assert levels(source)[2:4].min() > 1000  # the recording at home is untouched
    shared_copy(tone_wav(tmp_path / "call.wav"), tmp_path / "call.shared.wav")
    with wave.open(str(tmp_path / "call.shared.wav")) as reader:
        samples = np.frombuffer(reader.readframes(reader.getnframes()), "<i2")
    assert not samples[16000:32000].any() and samples[:15000].any() and samples[33000:].any()


def test_silencing_a_trimmed_part_uses_its_own_seconds():
    assert within([(1.0, 2.0), (5.0, 9.0)], 1.5, 6.0) == [(0.0, 0.5), (3.5, 4.5)]
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(1000)
        writer.writeframes(np.full(3000, 500, "<i2").tobytes())
    with wave.open(io.BytesIO(silence_wav(data.getvalue(), [(1.0, 2.0)]))) as reader:
        out = np.frombuffer(reader.readframes(3000), "<i2")
    assert out[:1000].all() and not out[1000:2000].any() and out[2000:].all()


def test_a_detector_file_that_is_not_the_pinned_one_is_not_used(tmp_path: Path, monkeypatch):
    fake = tmp_path / "silero_vad.jit"
    fake.write_bytes(b"not the model")
    monkeypatch.setattr(speech, "model_path", lambda: fake)
    monkeypatch.setattr(speech, "_model", None)
    monkeypatch.setattr(speech, "_failed", False)
    assert not speech.available()
    monkeypatch.setattr(speech, "_failed", False)
    monkeypatch.setattr(speech, "model_path", lambda: tmp_path / "missing.jit")
    assert not speech.available()


@pytest.mark.skipif(not speech.model_path().exists(), reason="speech detector file not installed")
def test_the_real_detector_finds_no_speech_in_a_tone():
    assert speech.available()
    t = np.arange(3 * 16000) / 16000
    assert speech.speech_spans((np.sin(2 * np.pi * 1000 * t) * 0.2).astype(np.float32), 16000) == []


def small_request(path: Path) -> SimpleNamespace:
    record = SimpleNamespace(media_kind="video")
    store = SimpleNamespace(get=lambda _id: record, media_path=lambda _record: path)
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(evidence=store)))


def test_his_own_player_gets_complete_sound_and_friends_only_the_checked_copy(tmp_path: Path, speech_at_1_to_2):
    video = clip(tmp_path / "stay.mp4", sound=True)
    request = small_request(video)
    # The owner's own route (signed-in devices, H.265 fallback): a short clip itself, complete.
    assert Path(evidence_api.evidence_small("e1", request).path) == video  # type: ignore[arg-type]
    # The friends' route never serves the clip itself, only the checked copy.
    with pytest.raises(HTTPException) as refused:
        evidence_api.evidence_shared("e1", request)  # type: ignore[arg-type]
    assert refused.value.status_code == 404
    assert make_small_copy(video) is not None
    assert Path(evidence_api.evidence_small("e1", request).path).name == "stay.small.mp4"  # type: ignore[arg-type]
    assert not (tmp_path / "stay.shared.mp4").exists()  # no friends' copy until a friend asks
    friends = Path(evidence_api.evidence_shared("e1", request).path)  # type: ignore[arg-type]
    assert friends.name == "stay.shared.mp4" and levels(friends)[2:4].max() < 50
    assert levels(Path(evidence_api.evidence_small("e1", request).path))[2:4].min() > 1000  # type: ignore[arg-type]


def test_a_saved_stay_makes_no_friends_copy_by_itself():
    from app.services import encounter_evidence

    assert not hasattr(encounter_evidence, "make_shared_copy")


def test_the_friends_page_asks_only_for_the_checked_copy():
    source = (Path(__file__).parents[1] / "app" / "viewer" / "app.py").read_text()
    assert '/api/evidence/{evidence_id}/shared.mp4"' in source
    assert "small.mp4" not in source


def test_the_prepared_copy_cuts_rumble_and_raises_a_quiet_floor_within_limits():
    t = np.arange(4 * 16000) / 16000
    def band(x, hz):
        return np.abs(np.fft.rfft(x))[round(hz * x.size / 16000)]

    mixed = (0.01 * np.sin(2 * np.pi * 100 * t) + 0.01 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    out = speech.prepared(mixed)
    assert band(out, 100) / band(out, 1000) < 10 ** (-25 / 20)  # 100 Hz is cut against the voice band
    hiss = (np.random.default_rng(4).normal(0, 1, t.size) * 10 ** (-60 / 20)).astype(np.float32)
    level = 20 * np.log10(np.sqrt(np.mean(speech.prepared(hiss) ** 2)))
    assert -32 < level < -28  # a quiet floor comes up to about -30 dBFS
    faint = hiss * 10 ** (-40 / 20)  # -100 dBFS: raised by the +40 dB cap only
    assert 20 * np.log10(np.sqrt(np.mean(speech.prepared(faint) ** 2))) < -58
    loud = (0.9 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    assert np.max(np.abs(speech.prepared(loud))) <= 1.0  # never above full scale, never lowered


def test_the_two_passes_are_united():
    assert speech.union([(0.0, 1.0), (5.0, 6.0)], [(0.5, 2.0), (3.0, 4.0)]) == [(0.0, 2.0), (3.0, 4.0), (5.0, 6.0)]
    assert speech.union([], [(1.0, 2.0)]) == [(1.0, 2.0)]
    assert speech.union([(1.0, 2.0)], [(2.0, 3.0)]) == [(1.0, 3.0)]


@pytest.mark.skipif(not speech.model_path().exists(), reason="speech detector file not installed")
def test_the_real_detector_finds_no_speech_in_shaped_noise():
    n = 6 * 16000
    spectrum = np.fft.rfft(np.random.default_rng(1).normal(0, 1, n))
    spectrum /= np.maximum(np.fft.rfftfreq(n, 1 / 16000), 30)  # rumble-heavy, like the yard
    noise = np.fft.irfft(spectrum, n)
    noise *= 10 ** (-47.6 / 20) / np.sqrt(np.mean(noise**2))  # the yard record's level
    assert speech.speech_spans(noise.astype(np.float32), 16000) == []


def test_only_sound_nobody_listens_to_first_gets_the_second_pass(tmp_path: Path, monkeypatch):
    calls: list[bool] = []

    def spans(samples, rate, **kw):
        calls.append(kw.get("second_pass", False))
        return []

    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "speech_spans", spans)
    from app.services import outgoing

    outgoing.speech_in_samples(np.zeros(16000, np.float32), 16000)  # the posting path
    assert calls == [False]
    shared_copy(tone_wav(tmp_path / "call.wav"), tmp_path / "call.shared.wav")  # friends' copy and Camtrap
    assert calls == [False, True]


def test_the_posting_page_checks_with_the_first_pass_only():
    source = (Path(__file__).parents[1] / "app" / "services" / "inaturalist.py").read_text()
    assert "speech_in_samples(" in source and "strict=True" not in source
    export = (Path(__file__).parents[1] / "app" / "services" / "camtrap_export.py").read_text()
    assert "shared_copy(" in export  # the export goes through the strict shared copy
