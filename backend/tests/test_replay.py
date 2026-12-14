# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import json

from app.research.replay import BaselineEngine, Obs, Phase1Engine, box_log, fb_checks, run
from app.schemas import AnalysisSettings

CONFIG = AnalysisSettings(species_threshold=0.33, still_object_minutes=3)
CAT = [(41948, "Rusty-spotted Cat", "Mammalia", 0.48), (2, "Civet", "Mammalia", 0.45), (3, "x", "Mammalia", 0.40),
       (4, "y", "Mammalia", 0.39), (5, "z", "Mammalia", 0.38)]
BOWL = [(1, "Frog", "Amphibia", 0.41), (2, "Otter", "Mammalia", 0.39), (3, "Bee", "Hymenoptera", 0.38),
        (4, "Gecko", "Reptilia", 0.37), (5, "Frog 2", "Amphibia", 0.36)]


def obs(t: float, box, top, label: str, track: str = "t1", detector: float = 0.8) -> Obs:
    return Obs(t=t, job="job", track=track, box=box, detector=detector, top=top, classified=True,
               light="night", event_id=f"{track}-{t}", label=label)


def test_floor_filters_and_engine_forms_visits():
    stream = [obs(i * 0.5, (0.4 + i * 0.02, 0.5, 0.5 + i * 0.02, 0.6), CAT, "cat") for i in range(8)]
    stream.append(obs(5.0, (0.9, 0.5, 0.95, 0.55), BOWL, "hood", track="t2", detector=0.6))
    visits, fed = run(BaselineEngine(CONFIG), stream, floor=0.75)
    assert fed == 8 and len(visits) == 1
    assert visits[0].tier == "likely" and visits[0].bell_at is not None


def test_fb_checks_read_cat_hood_and_glimpses():
    stream = [obs(i * 0.5, (0.4 + i * 0.02, 0.5, 0.5 + i * 0.02, 0.6), CAT, "cat") for i in range(8)]
    stream += [obs(100.0 + i * 30, (0.91, 0.46, 0.97, 0.61), BOWL, "hood", track=f"h{i}") for i in range(3)]
    stream += [obs(500.0 + i * 60, (0.39 + i * 0.03, 0.69, 0.45 + i * 0.03, 0.75), BOWL, "small-animal",
                   track=f"s{i}") for i in range(5)]
    engine = BaselineEngine(CONFIG)
    visits, _ = run(engine, stream, floor=0.5)
    results = {name: ok for name, ok, _ in fb_checks(engine, visits, stream)}
    assert results["cat: 1 visit"] and results["cat: Likely"] and results["cat: 1 bell"]
    assert results["23:42 animal: every box kept, hidden, no bell"]
    assert results["23:42 animal: no spot within 0.1 frame"]
    assert results["hood: 0 visits"]  # one-frame hood tracks are glimpses


def test_box_log_skips_marker_lines(tmp_path):
    lines = [
        {"at": "2026-12-12T00:00:00+00:00", "event": "HOURLY", "hour": "2026-12-11T23:00"},
        {"at": "2026-12-12T00:09:58+00:00", "event_id": "e1", "visit": "job:job-track-1",
         "box": {"x": 0.3, "y": 0.4, "w": 0.1, "h": 0.1}, "detector": 0.6, "light": "infrared night",
         "top10": [[1, "Civet", "Mammalia", 0.4]], "classified_now": True},
        {"at": "2026-12-12T00:10:00+00:00", "event": "PAUSE"},
    ]
    (tmp_path / "boxes-2026-12-12.jsonl").write_text("\n".join(json.dumps(line) for line in lines))
    (only,) = box_log("2026-12-12", tmp_path)
    assert only.event_id == "e1" and only.track == "job-track-1" and only.light == "night"
    assert only.box == (0.3, 0.4, 0.4, 0.5)


def test_phase1_engine_keeps_each_box_decision():
    stream = [obs(i * 0.5, (0.4 + i * 0.02, 0.5, 0.5 + i * 0.02, 0.6), CAT, "cat") for i in range(4)]
    engine = Phase1Engine(CONFIG)
    run(engine, stream, floor=0.5)
    assert set(engine.decisions) == {o.event_id for o in stream}
    assert {action for action, _ in engine.decisions.values()} == {"record"}
