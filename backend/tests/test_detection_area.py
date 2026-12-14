# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""The detection area per video source and the size rules that follow it."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.inference.area import (
    IP_CAMERA_AREA,
    IP_DETECTOR_SIZE,
    WHOLE,
    area_share,
    in_area,
    rule_area,
)
from app.inference.labels import SIZE_HOLD
from app.inference.tiers import TierCounter
from app.inference.visits import VisitEngine
from app.schemas import RIG_SETTINGS, AnalysisSettings
from app.schemas_live import CameraProfileWrite
from app.services.live import LiveService
from app.storage.cameras import CameraStore
from app.storage.database import Database
from tests.test_video_source import STATUS, manager

# An area an owner might draw: leaves out a strip at every edge, 16:9 kept.
AREA = (0.11, 0.09, 0.82, 0.80)


def test_the_webcam_area_keeps_whole_frame_rules_and_the_ip_area_its_own() -> None:
    assert rule_area(RIG_SETTINGS["roi"]) == WHOLE  # type: ignore[arg-type]  # 3 % edges: numbers unchanged
    assert rule_area(AREA) == AREA
    assert in_area(AREA, AREA) == pytest.approx((0, 0, 1, 1))
    x0, y0, x1, y1 = AREA
    # Clipped to the area: a box from the frame's corner to 0.1 inside the area's corner.
    box = (0.0, 0.0, x0 + 0.1, y0 + 0.1)
    assert area_share(box, AREA) == pytest.approx((0.1 / (x1 - x0)) * (0.1 / (y1 - y0)))


def promoted_visit(area: tuple[float, float, float, float], first: tuple[float, ...], second: tuple[float, ...]):
    engine = VisitEngine(area=area)
    engine.observe("t1", first, 0.0)  # type: ignore[arg-type]
    engine.observe("t1", second, 1.0)  # type: ignore[arg-type]
    return engine, engine.open["t1"]


def test_small_is_measured_against_the_area() -> None:
    # A bird of 0.0015 of the whole frame at the bowl: SMALL on the whole frame, not in the area.
    a, b = (0.50, 0.50, 0.5387, 0.5387), (0.56, 0.50, 0.5987, 0.5387)
    _, whole = promoted_visit(WHOLE, a, b)
    _, local = promoted_visit(AREA, a, b)
    assert whole.promoted and VisitEngine.hidden_reason(whole) == "SMALL"
    assert local.promoted and VisitEngine.hidden_reason(local) is None


def test_edge_entry_is_measured_against_the_area() -> None:
    # Comes in over the area's left edge (far from the frame's).
    x0 = AREA[0]
    assert x0 >= 0.11  # far enough from the frame's edge for the whole-frame rule to stay quiet
    first, second = (x0 + 0.005, 0.45, x0 + 0.035, 0.48), (x0 + 0.06, 0.45, x0 + 0.09, 0.48)
    _, whole = promoted_visit(WHOLE, first, second)
    _, local = promoted_visit(AREA, first, second)
    assert not whole.edge_entry and local.edge_entry


def test_size_hold_is_measured_against_the_area() -> None:
    box = (0.3, 0.3, 0.8, 0.8)  # a quarter of the frame, 61 % of the area
    assert area_share(box, WHOLE) < SIZE_HOLD < area_share(box, AREA)
    whole, local = TierCounter(), TierCounter(area=AREA)
    for counter in (whole, local):
        counter.boxes.extend([box, box, box])
    assert not whole._size_hold() and local._size_hold()  # noqa: SLF001


def test_the_area_is_stored_with_the_camera_profile(tmp_path: Path) -> None:
    store = CameraStore(Database(tmp_path / "f.sqlite3"), tmp_path / "camera.key")
    assert store.area() == IP_CAMERA_AREA == WHOLE  # a fresh install: the whole picture
    store.save(CameraProfileWrite(url=SecretStr("rtsps://cam.test/video/live"), username=SecretStr("admin"),
                                  password=SecretStr("pw")))
    assert store.public().area == WHOLE
    store.set_area((0.25, 0.2, 0.8, 0.8))
    assert store.public().area == (0.25, 0.2, 0.8, 0.8)
    with pytest.raises(ValueError):
        store.set_area((0.5, 0.2, 0.4, 0.8))


def test_a_node_using_the_ip_camera_gets_its_area_and_the_webcam_keeps_its_own(tmp_path: Path) -> None:
    nodes, store = manager(tmp_path)
    webcam = nodes.live_request("falcon-node", AnalysisSettings(roi=RIG_SETTINGS["roi"]), STATUS)  # type: ignore[arg-type]
    assert webcam.config.roi == RIG_SETTINGS["roi"]
    store.cameras.save(CameraProfileWrite(url=SecretStr("rtsps://cam.test/video/live"), username=SecretStr("admin"),
                                          password=SecretStr("pw")))
    store.update("falcon-node", video_source="ip")
    ip = nodes.live_request("falcon-node", AnalysisSettings(roi=RIG_SETTINGS["roi"]), STATUS)  # type: ignore[arg-type]
    assert ip.config.roi == WHOLE  # nothing stored: the whole picture


def test_the_detector_size_is_kept_per_video_source(tmp_path: Path) -> None:
    nodes, store = manager(tmp_path)
    assert store.cameras.detector_size() == IP_DETECTOR_SIZE == 1280  # the code default, nothing stored
    store.cameras.set_area((0.25, 0.2, 0.8, 0.8))
    assert store.cameras.detector_size() == 1280  # storing an area does not pin a size
    with pytest.raises(ValueError):
        AnalysisSettings(detector_size=1000)  # not a multiple of 32
    assert AnalysisSettings(detector_size=1280).detector_size == 1280
    webcam = nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    assert webcam.config.detector_size == 960
    store.cameras.save(CameraProfileWrite(url=SecretStr("rtsps://cam.test/video/live"), username=SecretStr("admin"),
                                          password=SecretStr("pw")))
    store.update("falcon-node", video_source="ip")
    ip = nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    assert ip.config.detector_size == 1280 and ip.config.roi == (0.25, 0.2, 0.8, 0.8)


def test_a_stored_area_and_size_win_over_the_defaults(tmp_path: Path) -> None:
    store = CameraStore(Database(tmp_path / "f.sqlite3"), tmp_path / "camera.key")
    assert (store.area(), store.detector_size()) == (WHOLE, 1280)
    store.set_area(AREA)
    store.set_detector_size(960)
    assert (store.area(), store.detector_size()) == (AREA, 960)
    store.set_detector_size(1280)
    assert store.area() == AREA  # storing a size keeps the area
    with pytest.raises(ValueError):
        store.set_detector_size(1000)
    fresh = CameraStore(Database(tmp_path / "g.sqlite3"), tmp_path / "camera2.key")
    fresh.set_detector_size(640)
    assert (fresh.area(), fresh.detector_size()) == (WHOLE, 640)  # a size alone keeps the whole picture


def test_the_area_command_shows_and_stores(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from app.storage.cameras import main

    assert main(["show", "--data", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "area 0.0000,0.0000,1.0000,1.0000, detector size 1280"
    assert main(["area", "0.11,0.09,0.82,0.80", "--data", str(tmp_path)]) == 0
    assert main(["size", "960", "--data", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "area 0.1100,0.0900,0.8200,0.8000, detector size 960"
    assert main(["area", "0.5,0.2,0.4,0.8", "--data", str(tmp_path)]) == 1  # not inside the frame
    assert main(["area", "whole", "--data", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "area 0.0000,0.0000,1.0000,1.0000, detector size 960"


def test_scenery_spots_are_kept_per_video_source(tmp_path: Path) -> None:
    def path(node_picture: bool) -> Path:
        fake = SimpleNamespace(_node_picture=node_picture,
                               analyzer=SimpleNamespace(settings=SimpleNamespace(data_dir=tmp_path)))
        return LiveService._scenery_path(fake)  # type: ignore[arg-type]

    assert path(True).name == "scenery.json"  # the webcam's spots stay where they were
    assert path(False).name == "scenery-ip.json"
