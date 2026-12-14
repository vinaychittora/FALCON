# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""One continuous recording per stay: camera packets encoded to disk as they arrive.

A 10 s clip holds its packets in memory; a stay can last minutes, so a LongRecording
decodes and encodes on its own thread and writes a fragmented MP4 straight into the
evidence folder (a crash leaves a playable file that startup recovery keeps). Packets
are held back DELAY_SECONDS before encoding, so the end can be set after the animal has
gone (5 s after its last detection) without encoding frames past it.
"""

import math
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

import av

from app.media.crop import crop_frame

DELAY_SECONDS = 12.0
TIME_BASE = Fraction(1, 90000)


@dataclass
class RecordingResult:
    path: Path
    start_s: float  # source (camera stream) time of the first frame written
    end_s: float  # source time where the last frame ends
    frames: int
    error: str | None = None


@dataclass
class LongRecording:
    """Encodes packets with source time in [start_s, end_s) to `path`."""

    path: Path
    codec: str
    extradata: bytes
    rate: Fraction
    start_s: float
    on_done: Callable[["LongRecording", RecordingResult], None]
    crop: tuple[float, float] = (0.0, 0.0)
    greyscale: bool = False
    # (source time, normalized boxes) of people to mask, newest last.
    people: deque[tuple[float, list[Any]]] = field(default_factory=lambda: deque(maxlen=256))
    end_s: float | None = None
    _queue: deque[Any] = field(default_factory=deque)
    _newest: float = -math.inf
    _finishing: bool = False
    _cond: threading.Condition = field(default_factory=threading.Condition)
    _thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="falcon-stay", daemon=True)
        self._thread.start()

    def feed(self, packet: Any) -> None:
        """A camera packet (evidence_recorder._Packet) in decode order."""
        with self._cond:
            if self._finishing:
                return
            self._queue.append(packet)
            self._newest = max(self._newest, packet.time)
            self._cond.notify()

    def finish(self, end_s: float | None) -> None:
        """End at source time end_s, or with the last packet received when None."""
        with self._cond:
            if self._finishing:
                return
            self.end_s, self._finishing = end_s, True
            self._cond.notify()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _take(self) -> tuple[list[Any], bool]:
        with self._cond:
            while True:
                if self._finishing:
                    taken = list(self._queue)
                    self._queue.clear()
                    return taken, True
                ready = []
                while self._queue and self._queue[0].time <= self._newest - DELAY_SECONDS:
                    ready.append(self._queue.popleft())
                if ready:
                    return ready, False
                self._cond.wait(1.0)

    def _run(self) -> None:
        frames, first, last_end = 0, None, None
        error = None
        try:
            decoder: Any = av.CodecContext.create(self.codec, "r")
            decoder.extradata = self.extradata
            nominal = 1 / float(self.rate)
            with av.open(str(self.path), mode="w", format="mp4", options={
                "movflags": "frag_keyframe+empty_moov+default_base_moof",
            }) as output:
                stream: Any = None
                previous_pts = -1
                done = False
                while not done:
                    packets, finishing = self._take()
                    for saved in packets:
                        packet = av.Packet(saved.data)
                        packet.pts, packet.dts = saved.pts, saved.dts
                        packet.duration, packet.time_base = saved.duration, saved.time_base
                        for frame in decoder.decode(packet):
                            if frame.pts is None or frame.time_base is None:
                                continue
                            t = float(frame.pts * frame.time_base)
                            if t < self.start_s:
                                continue
                            if self.end_s is not None and t >= self.end_s:
                                done = True
                                break
                            if any(self.crop):
                                frame = crop_frame(frame, *self.crop)
                            if stream is None:
                                stream = output.add_stream("libx264", rate=self.rate)
                                stream.width, stream.height = frame.width, frame.height
                                stream.pix_fmt = "yuv420p"
                                stream.time_base = TIME_BASE
                                stream.codec_context.time_base = TIME_BASE
                                stream.codec_context.max_b_frames = 0
                                stream.codec_context.gop_size = max(15, round(float(self.rate) * 2))
                                stream.codec_context.thread_count = 2
                                stream.options = {"preset": "veryfast", "crf": "20", "tune": "zerolatency"}
                                first = t
                            converted = frame.reformat(format="yuv420p")
                            if self.greyscale or self.people:
                                converted = self._masked(converted, t)
                            pts = round((t - (first if first is not None else t)) / float(TIME_BASE))
                            if pts <= previous_pts:
                                continue
                            previous_pts = pts
                            converted.pts, converted.time_base = pts, TIME_BASE
                            for out in stream.encode(converted):
                                output.mux(out)
                            frames += 1
                            last_end = t + nominal
                        if done:
                            break
                    if finishing:
                        done = True
                if stream is not None:
                    for out in stream.encode(None):
                        output.mux(out)
        except Exception as exc:  # noqa: BLE001 - reported with the result
            error = f"{type(exc).__name__}: {exc}"[:200]
        start = first if first is not None else self.start_s
        self.on_done(self, RecordingResult(self.path, start, last_end or start, frames, error))

    def _masked(self, frame: Any, t: float) -> Any:
        return masked_frame(frame, t, self.greyscale, self.people)


# Codecs whose packets are stored as the camera sent them, with the MP4 sample entry
# browsers and phones expect (hvc1, not hev1, for Safari).
COPY_TAGS = {"h264": "avc1", "hevc": "hvc1"}


def can_copy(codec: str, crop: tuple[float, float], greyscale: bool, mask_people: bool) -> bool:
    """Packets can be stored as received only when no frame has to be changed."""
    return codec in COPY_TAGS and not any(crop) and not greyscale and not mask_people


@dataclass
class CopyRecording(LongRecording):
    """The camera's own packets into a fragmented MP4, no decoding, no encoding.

    Starts at the first key frame fed (the recorder feeds from the key frame at or
    before the stay's lead), ends with the first packet at or after end_s in decode
    order. Same holding back as LongRecording so the end can still be set late.
    """

    # A stream holding a copy of the camera stream's codec parameters (made while the
    # camera's stream was open, see evidence_recorder.start_generation). add_stream
    # would open an encoder whose own parameter sets end up in the file and do not
    # match the camera's packets (10 Dec 2026: such files decoded 0 frames).
    template: Any = None
    # Nothing to mask in copied packets: the evidence service sees no list to fill.
    people: Any = None

    def _run(self) -> None:
        frames, first, last_end = 0, None, None
        error = None
        try:
            with av.open(str(self.path), mode="w", format="mp4", options={
                "movflags": "frag_keyframe+empty_moov+default_base_moof",
            }) as output:
                stream: Any = output.add_stream_from_template(self.template)
                stream.time_base = TIME_BASE
                # The sample entry tag (hvc1 for H.265) is set when the sound is added
                # (stays.mux_sound / faststart): set here it broke decoding.
                origin: float | None = None
                previous_dts = -1
                done = False
                while not done:
                    packets, finishing = self._take()
                    for saved in packets:
                        decode_t = saved.time
                        shown_t = float((saved.pts if saved.pts is not None else saved.dts or 0) * saved.time_base)
                        if origin is None:
                            if not getattr(saved, "keyframe", False):
                                continue  # nothing before the first key frame is decodable
                            origin, first = decode_t, shown_t
                        if self.end_s is not None and decode_t >= self.end_s:
                            done = True
                            break
                        dts = round((decode_t - origin) / float(TIME_BASE))
                        if dts <= previous_dts:
                            dts = previous_dts + 1
                        previous_dts = dts
                        packet = av.Packet(saved.data)
                        packet.stream = stream
                        packet.time_base = TIME_BASE
                        packet.dts = dts
                        packet.pts = max(dts, round((shown_t - origin) / float(TIME_BASE)))
                        packet.duration = round(float(saved.duration * saved.time_base) / float(TIME_BASE)) \
                            if saved.duration else round(1 / float(self.rate) / float(TIME_BASE))
                        packet.is_keyframe = bool(getattr(saved, "keyframe", False))
                        output.mux(packet)
                        frames += 1
                        last_end = max(last_end or shown_t, shown_t + float(packet.duration * TIME_BASE))
                    if finishing:
                        done = True
        except Exception as exc:  # noqa: BLE001 - reported with the result
            error = f"{type(exc).__name__}: {exc}"[:200]
        start = first if first is not None else self.start_s
        self.on_done(self, RecordingResult(self.path, start, last_end or start, frames, error))


def masked_frame(frame: Any, t: float, greyscale: bool, people: Any) -> Any:
    import numpy as np

    from app.inference.privacy import redact_yuv420

    planes = np.ascontiguousarray(frame.to_ndarray())
    if greyscale:
        planes.reshape(-1)[frame.width * frame.height:] = 128
    boxes = [box for moment, group in list(people) if abs(moment - t) <= 1.5 for box in group]
    if boxes:
        redact_yuv420(planes, frame.width, frame.height, boxes)
    masked = av.VideoFrame.from_ndarray(planes, format="yuv420p")
    masked.time_base = frame.time_base
    return masked
