# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Improved pictures for posting (13 Dec 2026): Original and untouched sliders stay bit for
bit, the post sends the reviewed bytes, and the four sliders do what they say without
clipping or shifting colours. Computer-made pictures only (gradients, grain, a bright patch)."""

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

import app.services.inaturalist as inaturalist
from app.api.inaturalist import PictureLook, PostBody
from app.media.picture_improve import Look, improve_rgb, tone_curve
from app.services.inaturalist import parse_crop, render_still
from tests.test_inaturalist import NODES, UPLOADS, Recorder, Stubbed, fake_token, posting

NOW = datetime(2026, 12, 13, 1, 0, tzinfo=UTC)
IDENTITY = np.arange(256, dtype=np.uint8)


def scene(height: int = 180, width: int = 320, grain: float = 0.0, seed: int = 1) -> np.ndarray:
    """A grey ramp left to right, a coloured band, a bright patch, optional grain."""
    ramp = np.tile(np.linspace(0, 255, width), (height, 1))
    rgb = np.stack([ramp, ramp, ramp], axis=-1)
    rgb[height // 2: height // 2 + 20, :, :] = (180, 90, 40)                  # orange band
    rgb[20:50, width - 80: width - 30, :] = 240                               # bright patch
    if grain:
        rgb = rgb + np.random.default_rng(seed).normal(0, grain, rgb.shape)
    return np.clip(np.rint(rgb), 0, 255).astype(np.uint8)


def test_every_slider_at_its_start_leaves_the_picture_untouched() -> None:
    rgb = scene(grain=8)
    assert Look().neutral() and improve_rgb(rgb, Look()) is rgb
    assert np.array_equal(tone_curve(Look()), IDENTITY)


def test_original_and_untouched_sliders_post_todays_bytes_exactly() -> None:
    rgb = scene(grain=5)
    crop = parse_crop([0.25, 0.25, 0.75, 1.0])
    for wanted in (None, crop):
        today = render_still(rgb, (0.4, 0.4, 0.5, 0.6), NOW, wanted)
        assert render_still(rgb, (0.4, 0.4, 0.5, 0.6), NOW, wanted, None, Look()) == today
        assert render_still(rgb, (0.4, 0.4, 0.5, 0.6), NOW, wanted, None, Look(brightness=0.7)) != today


@pytest.mark.parametrize("look", [
    Look(brightness=0.0), Look(brightness=1.0), Look(contrast=0.0), Look(contrast=1.0),
    Look(highlights=0.0), Look(highlights=1.0),
    Look(brightness=1.0, contrast=1.0, highlights=1.0), Look(brightness=0.0, contrast=0.0, highlights=0.0),
])
def test_the_tone_curve_keeps_black_and_white_and_never_clips(look: Look) -> None:
    curve = tone_curve(look).astype(int)
    assert curve[0] == 0 and curve[255] == 255
    assert np.all(np.diff(curve) >= 0)                       # rising: no level is lost to a clip
    assert len(np.unique(curve)) >= 160                      # no position flattens the picture


def test_brightness_is_about_one_stop_on_the_midtones_either_way() -> None:
    mid = 118  # about 18 % grey in sRGB
    brighter, darker = tone_curve(Look(brightness=1.0))[mid], tone_curve(Look(brightness=0.0))[mid]
    assert 155 <= brighter <= 168 and 78 <= darker <= 90


def test_contrast_bends_around_middle_grey() -> None:
    strong, flat = tone_curve(Look(contrast=1.0)).astype(int), tone_curve(Look(contrast=0.0)).astype(int)
    assert abs(strong[128] - 128) <= 1 and abs(flat[128] - 128) <= 1
    assert strong[64] < 64 < flat[64] and strong[192] > 192 > flat[192]


def test_highlights_act_only_on_the_upper_tones() -> None:
    for value in (0.0, 1.0):
        curve = tone_curve(Look(highlights=value)).astype(int)
        assert np.array_equal(curve[:128], IDENTITY[:128].astype(int))
    assert tone_curve(Look(highlights=0.0))[192] < 192 < tone_curve(Look(highlights=1.0))[192]


def test_colours_do_not_shift() -> None:
    rgb = scene()
    out = improve_rgb(rgb, Look(brightness=0.8, contrast=0.7, highlights=0.3))
    band = out[95:105, 100:200].reshape(-1, 3).astype(int).mean(axis=0)
    assert band[0] > band[1] > band[2]                       # orange stays orange
    grey = out[10:15, :].astype(int)
    assert np.abs(grey[..., 0] - grey[..., 1]).max() == 0 and np.abs(grey[..., 1] - grey[..., 2]).max() == 0


def test_noise_smooths_grain_and_keeps_edges_and_colour() -> None:
    clean = np.zeros((200, 200, 3), dtype=np.uint8)
    clean[:, 100:] = 200
    clean[:, :100] = 60
    rng = np.random.default_rng(3)
    noisy = np.clip(clean + rng.normal(0, 10, clean.shape), 0, 255).astype(np.uint8)
    out = improve_rgb(noisy, Look(noise=1.0))
    flat_before = noisy[20:180, 20:80].astype(float).std()
    flat_after = out[20:180, 20:80].astype(float).std()
    assert flat_after < flat_before * 0.5                    # grain smoothed out
    edge = out[100, 96:104, 1].astype(int)
    assert edge[0] < 90 and edge[-1] > 170                   # the edge stays sharp
    for half, level in ((out[:, 10:90], 60), (out[:, 110:190], 200)):
        assert np.abs(half.reshape(-1, 3).mean(axis=0) - level).max() < 3   # no colour shift


def test_values_are_clamped_on_the_server() -> None:
    look = PictureLook(brightness=7, contrast=-3, highlights=float("nan"), noise=2).look()
    assert look == Look(1.0, 0.0, 0.5, 1.0)
    with pytest.raises(ValueError):
        PostBody(look={"brightness": 0.5, "sharpness": 1})   # type: ignore[arg-type]


class Real(Stubbed):
    """The real photo path on a computer-made frame (no recording is read)."""

    photo = inaturalist.PostingService.photo  # type: ignore[assignment]

    def _picked(self, visit: Any, event_id: str) -> Any:
        return None

    def _clip_for(self, frame: Any) -> Any:
        return (Path("/made-up.mp4"), 1.0)

    def boxes_at(self, *args: Any) -> list[Any]:
        return []


def test_the_post_sends_the_very_pictures_he_reviewed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inaturalist, "decode_frame", lambda *a: scene(grain=6))
    mock = Recorder(UPLOADS)
    service = posting(tmp_path, mock)
    service.__class__ = Real
    service.paste_key(fake_token(NOW + timedelta(hours=24)))
    look = PictureLook(brightness=0.62, contrast=0.55, highlights=0.4, noise=0.3).look()
    crop = [0.1, 0.1, 0.9, 0.9]
    visit = service.visit("v1", None)
    reviewed = [service.photo(visit, "f1", parse_crop(crop), look), service.photo(visit, "f2", None, look)]
    original = service.photo(visit, "f2", None, None)
    assert reviewed[1] != original
    service.post("v1", None, NODES, ["f1", "f2"], None, "", {"f1": crop}, None, look)
    uploads = [r.content for r in mock.requests if r.url.path.endswith("/observation_photos")]
    assert len(uploads) == 2
    for sent, seen in zip(uploads, reviewed, strict=True):
        assert seen in sent                                   # the same JPEG bytes in the upload
    assert Image.open(io.BytesIO(reviewed[0])).size == (256, 144)   # crop first, then the sliders
