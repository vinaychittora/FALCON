# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""What sound may leave the PC, and the one place where it is prepared.

Saved recordings stay complete at home, voices included (the owner's choice, 11 Dec 2026).
Sound that leaves the PC is checked by a speech detector (Silero VAD, see
app/inference/speech.py; chosen 11 Dec 2026: the speech detector plus the owner's own ear) and
the speech it finds is silenced, with padding:

- iNaturalist: the posting page plays exactly the copy that is posted, says how many
  speech stretches were silenced in the trimmed part (or that it found none), and
  asks the owner to listen before posting.
- Friends' page copy and Camtrap DP export: their sound goes through the detector.

BirdNET's "Human" labels are not used for this: they missed clear synthetic speech in
the mixed-speech check of 11 Dec 2026. Without the detector (file missing, wrong hash,
or a failure) nothing is claimed: shared copies carry no sound and the posting page
says the sound is unchecked. The evidence archive is the owner's own verified backup and stays
complete (its manifest says so).

FFmpeg: the AAC encoder's default coder can spin forever on decoded AAC that holds
exact digital silence (two stays on 11 Dec 2026, and a synthetic tone-silence-tone
clip). Silenced copies hold exactly that, so they are encoded with "twoloop".
"""

from __future__ import annotations

import io
import logging
import subprocess
import wave
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from app.config import media_binary

log = logging.getLogger(__name__)

Span = tuple[float, float]  # seconds in the file
AAC = ["-c:a", "aac", "-aac_coder", "twoloop"]
LEGACY_NOTE = "Seconds with human voices were silenced."
POSTING_UNCHECKED_NOTE = "FALCON has not checked this sound for voices. Listen to it before you post."
ARCHIVE_SOUND_NOTE = (
    "Sound is complete, including any voices. This archive is for your own keeping, not for sharing."
)
DETECT_RATE = 16000


def already_cut(message: str | None) -> bool:
    """A record saved before 11 Dec 2026 whose voices were silenced at home."""
    return LEGACY_NOTE in (message or "")


def detector_ready() -> bool:
    from app.inference import speech

    return speech.available()


def speech_in_samples(samples: np.ndarray, rate: int, *, strict: bool = False) -> list[Span] | None:
    """Speech spans in float samples, or None when nothing could check them. strict adds
    the detector's second pass, for sound nobody listens to before it leaves."""
    from app.inference import speech

    try:
        return speech.speech_spans(samples, rate, second_pass=strict) if speech.available() else None
    except Exception:  # noqa: BLE001 - any failure means "unchecked", never "no speech"
        log.exception("The speech check failed")
        return None


def speech_in_file(path: Path, timeout: float = 600, *, strict: bool = False) -> list[Span] | None:
    """Speech spans in a recording's sound (seconds from its start), [] when it has no
    sound, or None when nothing could check it."""
    if not detector_ready():
        return None
    if not has_sound(path):
        return []
    try:
        done = subprocess.run(
            [media_binary("ffmpeg"), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
             "-ar", str(DETECT_RATE), "-f", "s16le", "pipe:1"],
            capture_output=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    samples = np.frombuffer(done.stdout[: len(done.stdout) // 2 * 2], "<i2").astype(np.float32) / 32768
    return speech_in_samples(samples, DETECT_RATE, strict=strict)


def within(spans: Iterable[Span], start: float, end: float) -> list[Span]:
    """The spans inside start..end, in seconds from start."""
    return [(round(max(a, start) - start, 3), round(min(b, end) - start, 3)) for a, b in spans if b > start and a < end]


def silence_wav(data: bytes, spans: Iterable[Span]) -> bytes:
    """A 16-bit WAV with the spans set to exact zero; unchanged when there are none."""
    spans = list(spans)
    if not spans:
        return data
    with wave.open(io.BytesIO(data), "rb") as reader:
        params = reader.getparams()
        pcm = bytearray(reader.readframes(reader.getnframes()))
    if params.sampwidth != 2:
        raise ValueError("Only 16-bit sound can be prepared for sharing")
    frame = 2 * params.nchannels
    for a, b in spans:
        first = max(0, round(a * params.framerate)) * frame
        last = min(len(pcm) // frame * frame, round(b * params.framerate) * frame)
        if last > first:
            pcm[first:last] = bytes(last - first)
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setparams(params)
        writer.writeframes(bytes(pcm))
    return output.getvalue()


def audio_filter(spans: Iterable[Span]) -> str | None:
    """An FFmpeg audio filter that silences the spans."""
    spans = list(spans)
    if not spans:
        return None
    enable = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans)
    return f"volume=0:enable='{enable}'"


def sound_args(spans: list[Span] | None) -> list[str]:
    """FFmpeg output arguments for the sound of a copy that leaves the PC: none when
    unchecked, the spans silenced otherwise."""
    if spans is None:
        return ["-an"]
    flt = audio_filter(spans)
    return [*(["-af", flt] if flt else []), *AAC, "-b:a", "96k"]


def has_sound(path: Path) -> bool:
    """Whether a media file holds a sound track (unreadable counts as yes)."""
    import av

    try:
        with av.open(str(path)) as container:
            return bool(container.streams.audio)
    except (OSError, av.FFmpegError):
        return True


def shared_copy(source: Path, target: Path, timeout: float = 600) -> list[Span] | None:
    """A copy of a saved record for sharing. Video: picture copied as it is, sound
    re-encoded with the detected speech silenced, or no sound when unchecked. Sound
    record: a WAV with the speech silenced; ValueError when it cannot be checked.
    Returns the silenced spans (None: unchecked). FFmpeg failure: OSError."""
    spans = speech_in_file(source, strict=True)  # friends' copy, Camtrap export: nobody listens first
    if source.suffix.lower() == ".wav":
        if spans is None:
            raise ValueError("Sound is not shared until it can be checked for voices")
        target.write_bytes(silence_wav(source.read_bytes(), spans))
        return spans
    try:
        done = subprocess.run(
            [media_binary("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
             "-map", "0:v", "-map", "0:a?", "-c:v", "copy", *sound_args(spans), "-movflags", "+faststart",
             str(target)],
            capture_output=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:  # run() has already killed it (SIGKILL)
        target.unlink(missing_ok=True)
        raise OSError("The sharing copy took too long") from exc
    if done.returncode != 0 or not target.exists() or not target.stat().st_size:
        target.unlink(missing_ok=True)
        raise OSError("The sharing copy could not be made")
    return spans
