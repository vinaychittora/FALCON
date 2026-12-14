# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Night pictures below 0.50 are not saved (since 13 Dec 2026): a picture visit that closes
in true night with a best species score below 0.50 and no verdict goes completely; a stay
recording goes only with every record in it. Day, twilight, a verdict, a score of 0.50 or
more, or a visit closed before the rule began keeps it."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.schemas import Review
from app.services import retention
from app.storage.visits import VisitStore
from tests.test_encounter_evidence import SESSION
from tests.test_hidden_clear import events_left, ready
from tests.test_retention import make, setup
from tests.test_rodents import CIVET, frame

SITE = (0.0, 0.0)  # on the equator at Greenwich: sunrise about 06:00 UTC, sunset about 18:00 UTC
NIGHT = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
DAY = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
DUSK = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)  # within the twilight window of sunset


def since(logs: Path, moment: datetime) -> None:
    (logs / retention.NIGHT_FLOOR_SINCE).write_text(moment.isoformat())


def pictures(events, visits, store, track: str, ms: int, score: float, closed: datetime,
             evidence: str | None = None):  # type: ignore[no-untyped-def]
    best = CIVET.model_copy(update={"score": score})
    made = [frame(ms + i * 500, track, best) for i in range(2)]
    for event in made:
        events.append(event)
    visits.upsert(made[0].visit_id, SESSION, None, tier="probable", name="Northern Palm Civet",
                  taxon_id=41663, closed_at=closed.isoformat())
    evidence = evidence or make(store, "video", ms, made[0].event_id)
    for event in made:
        store.link(evidence, event.event_id)
    return {e.event_id for e in made}, evidence


def files(store, evidence: str) -> bool:  # type: ignore[no-untyped-def]
    return (store.root / f"{evidence}.mp4").exists()


def test_a_night_visit_below_the_floor_goes_with_a_journal_line_and_the_rest_stays(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    since(logs, NIGHT - timedelta(hours=8))
    low, low_file = pictures(events, visits, store, "low", 1000, 0.44, NIGHT)
    at_floor, floor_file = pictures(events, visits, store, "floor", 20_000, 0.50, NIGHT)
    by_day, day_file = pictures(events, visits, store, "day", 40_000, 0.20, DAY - timedelta(hours=11))
    dusk, dusk_file = pictures(events, visits, store, "dusk", 60_000, 0.20, DUSK)
    result = retention.run(database, store.root, logs, now=NIGHT + timedelta(minutes=31), hourly=True, site=SITE)
    assert result["night_pictures_not_saved"]["visits"] == 1
    left = events_left(database)
    assert low.isdisjoint(left) and (at_floor | by_day | dusk) <= left
    assert not files(store, low_file) and files(store, floor_file) and files(store, day_file) and files(store, dusk_file)
    journal = [json.loads(x) for x in (logs / "retention.jsonl").read_text().splitlines()]
    (line,) = [x for x in journal if x.get("pass") == "night-floor"]
    assert line["name"] == "Northern Palm Civet" and line["best_score"] == 0.44 and line["closed_at"] == NIGHT.isoformat()
    (day,) = [json.loads(x) for x in (logs / retention.NIGHT_FLOOR_LOG).read_text().splitlines()]
    assert day["visits"] == 1 and day["names"] == {"Northern Palm Civet": 1}


def test_a_visit_not_yet_closed_half_an_hour_waits(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    since(logs, NIGHT - timedelta(hours=8))
    low, _ = pictures(events, visits, store, "low", 1000, 0.30, NIGHT)
    assert retention.drop_night_pictures(database, store.root, logs, NIGHT + timedelta(minutes=10), SITE)["visits"] == 0
    assert low <= events_left(database)


def test_every_verdict_keeps_its_visit(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    since(logs, NIGHT - timedelta(hours=8))
    kept: set[str] = set()
    for n, status in enumerate(("correct", "corrected", "unknown", "discarded", "false_positive")):
        made, _ = pictures(events, visits, store, status, 10_000 * n, 0.30, NIGHT)
        events.review(sorted(made)[0], Review(status=status, corrected_common_name="Jungle Cat",
                                              corrected_scientific_name="Felis chaus"))
        kept |= made
    assert retention.drop_night_pictures(database, store.root, logs, NIGHT + timedelta(minutes=31), SITE)["visits"] == 0
    assert kept <= events_left(database)


def test_a_stay_goes_only_when_every_visit_in_it_qualifies(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    since(logs, NIGHT - timedelta(hours=8))
    low, shared = pictures(events, visits, store, "low", 1000, 0.30, NIGHT)
    high, _ = pictures(events, visits, store, "high", 3000, 0.70, NIGHT, evidence=shared)
    first, both = pictures(events, visits, store, "first", 20_000, 0.30, NIGHT)
    second, _ = pictures(events, visits, store, "second", 22_000, 0.40, NIGHT, evidence=both)
    result = retention.drop_night_pictures(database, store.root, logs, NIGHT + timedelta(minutes=31), SITE)
    assert result["visits"] == 2
    left = events_left(database)
    assert (low | high) <= left and files(store, shared)
    assert (first | second).isdisjoint(left) and not files(store, both)


def test_visits_from_before_the_start_mark_stay_and_the_first_pass_only_notes_the_time(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    old, _ = pictures(events, visits, store, "old", 1000, 0.30, NIGHT)
    now = NIGHT + timedelta(minutes=31)
    assert retention.drop_night_pictures(database, store.root, logs, now, SITE)["visits"] == 0
    assert (logs / retention.NIGHT_FLOOR_SINCE).read_text() == now.isoformat()
    assert retention.drop_night_pictures(database, store.root, logs, now + timedelta(hours=1), SITE)["visits"] == 0
    assert old <= events_left(database)


def test_without_a_site_the_rule_is_off(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits, logs = VisitStore(database), ready(tmp_path / "logs")
    since(logs, NIGHT - timedelta(hours=8))
    low, _ = pictures(events, visits, store, "low", 1000, 0.30, NIGHT)
    result = retention.run(database, store.root, logs, now=NIGHT + timedelta(minutes=31), hourly=True)
    assert "night_pictures_not_saved" not in result and low <= events_left(database)


def test_the_night_test_is_true_night_only() -> None:
    assert retention.night_floor_time(NIGHT, SITE)
    assert not retention.night_floor_time(DAY, SITE) and not retention.night_floor_time(DUSK, SITE)
