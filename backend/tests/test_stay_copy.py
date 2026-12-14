# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Stays stored as the camera's own packets (no decoding, no encoding) when no frame has
to change (rig 2, 10 Dec 2026: H.265 3840x2160 at 20 fps)."""

import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import av
import numpy as np
import pytest

from app.config import media_binary
from app.media.evidence_recorder import EvidenceRecorder, copy_template
from app.media.stay_recording import CopyRecording, LongRecording, RecordingResult, can_copy
from app.services.stays import mux_sound, video_tag
from tests.test_evidence_recorder import recording

RATE = 16000


def record(tmp_path: Path, codec: str, *, mask_people: bool) -> tuple[object, RecordingResult, Path]:
    source = recording(tmp_path / f"source-{codec}.mp4", seconds=8, codec=codec)
    done = threading.Event()
    results: list[RecordingResult] = []
    (tmp_path / "evidence").mkdir(exist_ok=True)
    recorder = EvidenceRecorder(tmp_path / "evidence", lambda *_: None, reserve_bytes=0)
    target = tmp_path / "evidence" / f"stay-{codec}.mp4"
    started = None
    with av.open(str(source)) as container:
        recorder.start_generation(container.streams.video[0])
        for packet in container.demux(video=0):
            recorder.append_packet(packet)
            if started is None and packet.pts is not None and float(packet.pts * packet.time_base) >= 2.0:
                started = recorder.start_recording(
                    1.0, target, lambda rec, result: (results.append(result), done.set()), mask_people=mask_people,
                )
    # The source container is closed here: the copy must not need it any more.
    assert started is not None
    started.finish(6.0)
    assert done.wait(60)
    recorder.close()
    return started, results[0], target


def decodable(path: Path) -> int:
    with av.open(str(path)) as container:
        return sum(1 for _ in container.decode(video=0))


@pytest.mark.parametrize(("codec", "name", "tag"), [("libx264", "h264", "avc1"), ("libx265", "hevc", "hvc1")])
def test_camera_packets_are_stored_as_they_are(tmp_path: Path, codec: str, name: str, tag: str) -> None:
    started, result, target = record(tmp_path, codec, mask_people=False)
    assert isinstance(started, CopyRecording)
    assert result.error is None and result.frames >= 140  # about 5 s at 30 fps, from the key frame at 1.0 s
    assert result.start_s == pytest.approx(1.0, abs=0.05) and result.end_s == pytest.approx(6.0, abs=0.15)
    assert decodable(target) >= result.frames - 3  # B-frames cut at the end may drop a frame or two
    assert mux_sound(target, np.zeros(5 * RATE, dtype="<i2").tobytes(), RATE)
    probe = subprocess.run(
        [media_binary("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,codec_tag_string", "-of", "csv=p=0", str(target)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert probe == f"{name},{tag}"  # Safari and phones play hvc1, not hev1
    with av.open(str(target)) as joined:
        # mux_sound ends at the shorter of picture and sound (-shortest): 5 s of sound here.
        assert joined.streams.audio and decodable(target) >= 5 * 30 - 3


def test_mask_people_still_encodes(tmp_path: Path) -> None:
    started, result, target = record(tmp_path, "libx264", mask_people=True)
    assert type(started) is LongRecording and result.error is None and decodable(target) > 100


def test_only_unchanged_frames_are_copied() -> None:
    assert can_copy("hevc", (0.0, 0.0), False, False) and can_copy("h264", (0.0, 0.0), False, False)
    assert not can_copy("hevc", (0.0, 0.0), False, True)  # Mask people needs decoded frames
    assert not can_copy("hevc", (5.0, 0.0), False, False)  # side crop
    assert not can_copy("hevc", (0.0, 0.0), True, False)  # night picture made grey on the PC
    assert not can_copy("mjpeg", (0.0, 0.0), False, False)


def test_without_codec_parameters_it_falls_back_to_encoding(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    fake = SimpleNamespace(codec_context=SimpleNamespace(name="hevc", extradata=b"", width=64, height=48))
    assert copy_template(fake) is None
    recorder = EvidenceRecorder(tmp_path, lambda *_: None, reserve_bytes=0)
    with caplog.at_level("WARNING", logger="app.media.evidence_recorder"):
        recorder.start_generation(fake)
    assert recorder._generation is not None and recorder._generation.template is None  # noqa: SLF001
    assert caplog.text.count("Stays from this hevc stream are encoded") == 1  # one line per connection
    recorder.close()


def test_a_real_stream_opened_without_parameter_sets_is_encoded(tmp_path: Path) -> None:
    source = recording(tmp_path / "s.mp4", seconds=1, codec="libx265")
    with av.open(str(source)) as container:
        stream = container.streams.video[0]
        stream.codec_context.extradata = None  # as an RTSP stream whose SDP carried no VPS/SPS/PPS
        assert copy_template(stream) is None


def test_a_real_stream_gets_its_codec_parameters(tmp_path: Path) -> None:
    source = recording(tmp_path / "s.mp4", seconds=1, codec="libx265")
    with av.open(str(source)) as container:
        template = copy_template(container.streams.video[0])
    assert template is not None and template.codec_context.width == 64  # outlives the source


def test_video_tag_only_for_h265(tmp_path: Path) -> None:
    assert video_tag(recording(tmp_path / "a.mp4", seconds=1)) == []
    assert video_tag(recording(tmp_path / "b.mp4", seconds=1, codec="libx265")) == ["-tag:v", "hvc1"]
    assert video_tag(tmp_path / "missing.mp4") == []
