# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""The improved picture for posting: four sliders on the cropped frame.

One function serves the review picture and the post, so what the owner looks at is what is sent.
Brightness, contrast and highlights are one tone curve applied equally to the three colour
channels (black stays black, white stays white, nothing clips, colours keep their hue).
Noise is an edge-keeping bilateral filter (OpenCV) on lightness with a gentle smoothing of
the colour planes. With every slider at its start nothing is done at all.
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np

MIDDLE = 0.5
# Gamma 2**-0.75 (brighter) .. 2**0.53 (darker): one stop either way on an 18 % grey
# (sRGB 118 -> about 161 or 84).
BRIGHTNESS_STOPS = 0.75
BRIGHTNESS_DARKER = 0.53
CONTRAST_DEPTH = 0.6      # slope at middle grey 1 +- 0.6; the curve stays rising
HIGHLIGHT_DEPTH = 0.5     # at most +-0.125 at the 3/4 tone; 1/2 and white stay put
NOISE_MAX_SIGMA = 28.0    # bilateral range sigma (8-bit levels) at the strongest Noise
NOISE_DIAMETER = 9        # bilateral neighbourhood at the strongest Noise, in pixels


def _unit(value: float, default: float) -> float:
    return default if not math.isfinite(value) else min(1.0, max(0.0, value))


@dataclass(frozen=True)
class Look:
    """The owner's sliders, 0..1. Brightness, contrast and highlights start in the middle
    (unchanged), noise at 0 (none)."""

    brightness: float = MIDDLE
    contrast: float = MIDDLE
    highlights: float = MIDDLE
    noise: float = 0.0

    def clamped(self) -> "Look":
        return Look(_unit(self.brightness, MIDDLE), _unit(self.contrast, MIDDLE),
                    _unit(self.highlights, MIDDLE), _unit(self.noise, 0.0))

    def neutral(self) -> bool:
        """Every slider at its start: the picture is not touched."""
        look = self.clamped()
        return (abs(look.brightness - MIDDLE) < 0.005 and abs(look.contrast - MIDDLE) < 0.005
                and abs(look.highlights - MIDDLE) < 0.005 and look.noise < 0.005)


def tone_curve(look: Look) -> np.ndarray:
    """The 256-step curve for brightness, then contrast, then highlights. Every step maps
    0..1 onto 0..1 and rises, so black and white stay and no level clips."""
    look = look.clamped()
    x = np.linspace(0.0, 1.0, 256)
    turn = (look.brightness - MIDDLE) * 2                                  # -1 darker .. +1 brighter
    gamma = 2.0 ** (-turn * (BRIGHTNESS_STOPS if turn > 0 else BRIGHTNESS_DARKER))
    y = x ** gamma
    strength = (look.contrast - MIDDLE) * 2 * CONTRAST_DEPTH                # soft S around grey
    y = y - strength * np.sin(2 * np.pi * y) / (2 * np.pi)
    lift = (look.highlights - MIDDLE) * 2 * HIGHLIGHT_DEPTH                 # upper tones only
    upper = np.where(y > 0.5, 4 * (y - 0.5) * (1 - y), 0.0)
    y = y + lift * upper
    return np.clip(np.rint(y * 255), 0, 255).astype(np.uint8)


def smooth_grain(rgb: np.ndarray, noise: float) -> np.ndarray:
    """Edge-keeping smoothing: a bilateral filter on lightness (edges stay sharp, flat grain
    goes), and a gentle blur of the two colour planes, which keeps every colour's average."""
    if noise < 0.005:
        return rgb
    ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
    sigma = NOISE_MAX_SIGMA * noise
    diameter = max(3, int(round(NOISE_DIAMETER * min(1.0, 0.4 + noise))) | 1)
    ycc[..., 0] = cv2.bilateralFilter(ycc[..., 0], diameter, sigma, diameter / 2)
    side = max(3, int(round(2 + 6 * noise)) | 1)
    for plane in (1, 2):
        ycc[..., plane] = cv2.GaussianBlur(ycc[..., plane], (side, side), 0)
    return cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB)


def improve_rgb(rgb: np.ndarray, look: Look) -> np.ndarray:
    """The cropped frame with the owner's sliders: noise first (on the untouched levels), then the
    tone curve on the three channels alike. Neutral: the very same array."""
    look = look.clamped()
    if look.neutral():
        return rgb
    out = smooth_grain(np.ascontiguousarray(rgb, dtype=np.uint8), look.noise)
    curve = tone_curve(look)
    if not np.array_equal(curve, np.arange(256, dtype=np.uint8)):
        out = cv2.LUT(out, curve)
    return out
