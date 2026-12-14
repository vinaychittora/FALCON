# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""The detection area: the part of the picture the detector looks at (rig 2, 10 Dec 2026).

Boxes stay in shares of the WHOLE frame everywhere. The size rules that are about how
large or how near the edge an animal is (EDGE, SMALL, the SIZE holds) are measured
against the detection area when it is clearly smaller than the frame, so a bird at the
bowl counts the same as it would if the camera showed only the area. The node webcam's
3 % side edges (0.94 of the frame) keep today's numbers: rules use the whole frame.
"""

from app.schemas import BBox

WHOLE: BBox = (0.0, 0.0, 1.0, 1.0)
# An area covering less than this share of the frame turns on area-relative rules.
AREA_RULES_BELOW = 0.8
# The IP camera's area unless the owner stores one: the whole picture. An owner sets the
# area of their own camera with `python -m app.storage.cameras area X0,Y0,X1,Y1`
# (shares of the frame, see docs/USER_GUIDE.md); leaving out the camera's clock and
# out-of-focus ground keeps those parts from making detections.
IP_CAMERA_AREA: BBox = WHOLE
# The detector's input size for the IP camera unless one is stored. 1280 keeps more detail
# of a 4K picture than 960 and wants a graphics card (measured on an RTX 3060 Ti: about
# 160 ms a picture, about 2.8 GB of graphics memory at the peak).
IP_DETECTOR_SIZE = 1280


def rule_area(roi: BBox) -> BBox:
    """The area the size rules are measured against for this detection area."""
    x0, y0, x1, y1 = roi
    return (float(x0), float(y0), float(x1), float(y1)) if (x1 - x0) * (y1 - y0) < AREA_RULES_BELOW else WHOLE


def in_area(box: BBox, area: BBox) -> BBox:
    """A whole-frame box in shares of the area (clipped to it)."""
    x0, y0, x1, y1 = area
    w, h = max(1e-9, x1 - x0), max(1e-9, y1 - y0)

    def clip(v: float) -> float:
        return min(1.0, max(0.0, v))

    return (clip((box[0] - x0) / w), clip((box[1] - y0) / h), clip((box[2] - x0) / w), clip((box[3] - y0) / h))


def area_share(box: BBox, area: BBox) -> float:
    """How much of the area the box covers (0-1)."""
    b = in_area(box, area)
    return (b[2] - b[0]) * (b[3] - b[1])
