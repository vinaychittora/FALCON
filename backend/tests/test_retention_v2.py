# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""The keeping rules of 12 Dec 2026: a database copy before the first run that deletes."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.schemas import Review
from app.services import retention
from app.storage.visits import VisitStore
from tests.test_encounter_evidence import visual
from tests.test_hidden_clear import events_left, ready, visit
from tests.test_retention import make, setup
from tests.test_sound_list import bittern, local

LATER = timedelta(days=8)
CLOSED = timedelta(minutes=31)  # every test bout is closed by then


def since(logs: Path, moment: datetime) -> None:
    (logs / retention.SOUND_SINCE).write_text(moment.isoformat())


def bout(events, store, name: str, start: int, confidence: float, outside: bool = False):  # type: ignore[no-untyped-def]
    made = [(bittern if outside else local)(name, start + i * 3000, confidence) for i in range(2)]
    for event in made:
        events.append(event)
    evidence = make(store, "audio", start, made[0].event_id)
    store.link(evidence, made[1].event_id)
    return made, evidence


def test_the_first_real_run_copies_the_database_once(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    events.append(visual(1000))
    logs = ready(tmp_path / "logs")
    retention.run(database, store.root, logs, now=datetime.now(UTC) + LATER)
    mark = json.loads((logs / retention.BACKUP_MARK).read_text())
    copy = Path(mark["path"])
    assert copy.parent == tmp_path / "backups" and copy.stat().st_size == mark["bytes"] > 0
    with sqlite3.connect(copy) as connection:
        assert connection.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 1  # taken before removal
    retention.run(database, store.root, logs, now=datetime.now(UTC) + LATER, hourly=True)
    assert len(list((tmp_path / "backups").iterdir())) == 1


def test_the_dry_run_makes_no_copy(tmp_path: Path) -> None:
    database, store, _ = setup(tmp_path)
    logs = tmp_path / "logs"
    assert retention.run(database, store.root, logs)["dry_run"] is True
    assert not (logs / retention.BACKUP_MARK).exists() and not (tmp_path / "backups").exists()


def test_a_closed_uncertain_sound_bout_is_not_kept_and_the_day_line_names_it(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    logs = ready(tmp_path / "logs")
    since(logs, datetime.now(UTC) - timedelta(minutes=1))
    probable, gone_file = bout(events, store, "probable", 1000, 0.41)
    outside, _ = bout(events, store, "outside", 20_000, 0.85, outside=True)  # sure, but not a Rajasthan bird
    likely, kept_file = bout(events, store, "likely", 40_000, 0.80)
    result = retention.run(database, store.root, logs, now=datetime.now(UTC) + CLOSED, hourly=True)
    assert result["sound_not_saved"]["bouts"] == 2 and result["sound_not_saved"]["records"] == 4
    left = events_left(database)
    assert {e.event_id for e in (*probable, *outside)}.isdisjoint(left) and {e.event_id for e in likely} <= left
    assert not (store.root / f"{gone_file}.wav").exists() and (store.root / f"{kept_file}.wav").exists()
    (line,) = [json.loads(x) for x in (logs / retention.SOUND_LOG).read_text().splitlines()]
    assert line["bouts"] == 2 and line["names"] == {"Indian Robin": 1, "Great Bittern": 1}
    more, _ = bout(events, store, "later", 60_000, 0.30)
    retention.run(database, store.root, logs, now=datetime.now(UTC) + CLOSED, hourly=True)
    (line,) = [json.loads(x) for x in (logs / retention.SOUND_LOG).read_text().splitlines()]
    assert line["bouts"] == 3 and line["names"]["Indian Robin"] == 2  # the same day adds up on one line


def test_an_open_bout_a_verdict_or_a_bout_from_before_stays(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    logs = ready(tmp_path / "logs")
    since(logs, datetime.now(UTC) - timedelta(minutes=1))
    open_bout, _ = bout(events, store, "open", 1000, 0.41)
    assert retention.run(database, store.root, logs, now=datetime.now(UTC) + timedelta(minutes=20),
                         hourly=True)["sound_not_saved"]["bouts"] == 0  # may still become Likely
    reviewed = []
    for status in ("correct", "corrected", "unknown", "discarded"):
        made, _ = bout(events, store, status, 10_000 * len(reviewed) + 20_000, 0.41)
        events.review(made[1].event_id, Review(status=status, corrected_common_name="House Sparrow",
                                               corrected_scientific_name="Passer domesticus"))
        reviewed += made
    result = retention.run(database, store.root, logs, now=datetime.now(UTC) + CLOSED, hourly=True)
    assert result["sound_not_saved"]["bouts"] == 1  # the open one, closed now
    assert {e.event_id for e in reviewed} <= events_left(database)
    old, _ = bout(events, store, "old", 90_000, 0.41)
    since(logs, datetime.now(UTC) + timedelta(minutes=1))  # stored before the rule began
    assert retention.run(database, store.root, logs, now=datetime.now(UTC) + CLOSED,
                         hourly=True)["sound_not_saved"]["bouts"] == 0
    assert {e.event_id for e in old} <= events_left(database)


def test_the_first_pass_only_notes_the_time_and_camera_records_are_untouched(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    logs = ready(tmp_path / "logs")
    made, _ = bout(events, store, "stored", 1000, 0.41)
    hidden_visit, frames, _ = visit(events, VisitStore(database), store, "still", 50_000, "STILL")
    first = retention.drop_unsure_sound(database, store.root, logs, datetime.now(UTC) + CLOSED)
    assert first["bouts"] == 0 and (logs / retention.SOUND_SINCE).exists()
    assert retention.drop_unsure_sound(database, store.root, logs, datetime.now(UTC) + CLOSED)["bouts"] == 0
    assert {e.event_id for e in (*made, *frames)} <= events_left(database)


def visits_rows(database) -> set[str]:  # type: ignore[no-untyped-def]
    with database.connection() as connection:
        return {r[0] for r in connection.execute("SELECT visit_id FROM visits")}


def test_his_discards_go_completely_after_their_hour(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits = VisitStore(database)
    tossed, frames, evidence = visit(events, visits, store, "tossed", 1000, None, frames=3)
    for event in frames:
        events.review(event.event_id, Review(status="discarded"))
    sound, sound_file = bout(events, store, "noise", 30_000, 0.81)
    for event in sound:
        events.review(event.event_id, Review(status="false_positive"))
    (store.root / f"{sound_file}.spectrogram.png").write_bytes(b"png")
    logs = ready(tmp_path / "logs")
    soon = retention.run(database, store.root, logs, now=datetime.now(UTC) + timedelta(minutes=30))
    assert soon["discards_removed"]["records"] == 0  # Undo still has its hour
    later = datetime.now(UTC) + timedelta(hours=2)
    result = retention.run(database, store.root, logs, now=later)
    assert result["discards_removed"]["records"] == 5 and result["discards_removed"]["visits"] == 1
    assert {e.event_id for e in (*frames, *sound)}.isdisjoint(events_left(database))
    assert tossed not in visits_rows(database)
    assert not (store.root / f"{evidence}.mp4").exists() and not (store.root / f"{sound_file}.spectrogram.png").exists()
    with database.connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM review_audit").fetchone()[0] == 0
    lines = [json.loads(x) for x in (logs / retention.REJECTED_LOG).read_text().splitlines()]
    assert len(lines) == 5 and {line["verdict"] for line in lines} == {"discarded", "false_positive"}
    heard = next(line for line in lines if line["kind"] == "audio")
    assert heard["common_name"] == "Indian Robin" and heard["confidence"] == 0.81 and heard["tier"] == "likely"
    seen = next(line for line in lines if line["kind"] == "visual")
    assert seen["tier"] == "probable" and seen["visit_name"] == "Northern Palm Civet" and seen["group"] == tossed


def test_in_a_group_only_the_discarded_record_goes_and_a_shared_recording_stays(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits = VisitStore(database)
    mixed, frames, evidence = visit(events, visits, store, "mixed", 1000, None, frames=3)
    events.review(frames[0].event_id, Review(status="discarded"))
    logs = ready(tmp_path / "logs")
    result = retention.run(database, store.root, logs, now=datetime.now(UTC) + timedelta(hours=2))
    assert result["discards_removed"] == {"records": 1, "visits": 0, "files": 0, "bytes": 0}
    left = events_left(database)
    assert frames[0].event_id not in left and {frames[1].event_id, frames[2].event_id} <= left
    assert mixed in visits_rows(database) and store.get(evidence) is not None  # the recording's row stays
    with database.connection() as connection:
        links = {r[0] for r in connection.execute("SELECT event_id FROM evidence_links WHERE evidence_id=?", (evidence,))}
    assert links == {frames[1].event_id, frames[2].event_id}


def test_an_undo_before_removal_keeps_the_record(tmp_path: Path) -> None:
    from app.services.rodents import purge_records

    database, store, events = setup(tmp_path)
    _, frames, _ = visit(events, VisitStore(database), store, "undo", 1000, None)
    events.review(frames[0].event_id, Review(status="discarded"))
    events.review(frames[0].event_id, Review(status="unreviewed"))
    assert purge_records(database, store.root, [frames[0].event_id], reason="discarded").removed == []
    assert frames[0].event_id in events_left(database)


def test_untouched_shown_or_hidden_goes_after_7_days_unsure_keeps_its_record(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    visits = VisitStore(database)
    shown, _, shown_file = visit(events, visits, store, "shown", 1000, None)
    hidden, _, _ = visit(events, visits, store, "hidden", 9000, "STILL")
    likely, _ = bout(events, store, "likely", 20_000, 0.85)
    unsure, made, unsure_file = visit(events, visits, store, "unsure", 30_000, None)
    events.review(made[0].event_id, Review(status="unknown"))
    logs = ready(tmp_path / "logs")
    week = datetime.now(UTC) + timedelta(days=6, hours=23)
    assert retention.run(database, store.root, logs, now=week)["untouched_cleared"]["visits"] == 0
    result = retention.run(database, store.root, logs, now=datetime.now(UTC) + LATER)
    assert result["untouched_cleared"]["visits"] == 3
    left = events_left(database)
    assert {e.event_id for e in likely}.isdisjoint(left) and {e.event_id for e in made} <= left
    assert {shown, hidden}.isdisjoint(visits_rows(database)) and unsure in visits_rows(database)
    assert not (store.root / f"{shown_file}.mp4").exists()
    assert store.get(unsure_file) is not None  # Unsure: the record stays; its recording follows the 60 days


def test_the_report_counts_a_group_whose_only_verdict_is_a_discard_past_its_hour(tmp_path: Path) -> None:
    database, store, events = setup(tmp_path)
    mixed, frames, _ = visit(events, VisitStore(database), store, "mixed", 1000, None, frames=3)
    events.review(frames[0].event_id, Review(status="discarded"))
    with database.connection() as connection:
        due = retention.untouched_due(connection, datetime.now(UTC) + LATER)
        assert set(due[mixed]) == {frames[1].event_id, frames[2].event_id}
        assert retention.untouched_due(connection, datetime.now(UTC) + timedelta(minutes=30)) == {}


def kept_world(tmp_path: Path):  # type: ignore[no-untyped-def]
    """Confirmed, corrected and Unsure records in every place the new rules look."""
    database, store, events = setup(tmp_path)
    visits = VisitStore(database)
    corrected_name = {"corrected_common_name": "House Sparrow", "corrected_scientific_name": "Passer domesticus"}
    kept: dict[str, list[str]] = {"correct": [], "corrected": [], "unknown": []}
    files: list[str] = []
    for n, status in enumerate(("correct", "corrected", "unknown")):
        quiet, quiet_file = bout(events, store, f"quiet-{status}", n * 10_000, 0.30)  # would not be saved
        far, _ = bout(events, store, f"far-{status}", n * 10_000 + 100_000, 0.85, outside=True)
        _, frames, frame_file = visit(events, visits, store, f"hidden-{status}", n * 10_000 + 200_000, "STILL")
        _, shown, _ = visit(events, visits, store, f"shown-{status}", n * 10_000 + 300_000, None, frames=3)
        for event in (*quiet, *far, *frames, shown[1]):
            events.review(event.event_id, Review(status=status, **corrected_name))
            kept[status].append(event.event_id)
        events.review(shown[0].event_id, Review(status="discarded"))  # in the same visit: only it goes
        if status != "unknown":
            files += [quiet_file, frame_file]
    return database, store, events, kept, files


def test_confirmed_corrected_and_unsure_are_never_touched_by_the_new_rules(tmp_path: Path) -> None:
    database, store, events, kept, files = kept_world(tmp_path)
    logs = ready(tmp_path / "logs")
    since(logs, datetime.now(UTC) - timedelta(minutes=1))
    for later in (CLOSED, timedelta(hours=2), LATER, timedelta(days=90)):
        retention.run(database, store.root, logs, now=datetime.now(UTC) + later, hourly=True)
        retention.run(database, store.root, logs, now=datetime.now(UTC) + later)
    left = events_left(database)
    assert all(set(ids) <= left for ids in kept.values())
    with database.connection() as connection:
        statuses = dict(connection.execute(
            "SELECT review_status, COUNT(*) FROM observations GROUP BY review_status").fetchall())
    # Every discard gone, nothing else; the third frame of each shown visit has no verdict of
    # its own but stays, as its visit has one.
    assert statuses == {"correct": 7, "corrected": 7, "unknown": 7, "unreviewed": 3}
    for evidence in files:  # confirmed and corrected: the recordings too
        assert store.get(evidence).status == "ready"
        assert (store.root / f"{evidence}.wav").exists() or (store.root / f"{evidence}.mp4").exists()


def test_the_report_counts_without_removing(tmp_path: Path) -> None:
    import sqlite3 as sql

    database, store, events, _, _ = kept_world(tmp_path)
    untouched, _ = bout(events, store, "untouched", 900_000, 0.85)
    logs = ready(tmp_path / "logs")
    connection = sql.connect(f"file:{database.path}?mode=ro", uri=True)
    connection.row_factory = sql.Row
    try:
        found = retention.report(connection, store.root, logs, now=datetime.now(UTC) + LATER)
    finally:
        connection.close()
    assert found["discards"] == {"records": 3, "groups": 3, "by_verdict": {"discarded": 3}, "by_kind": {"visual": 3}}
    assert found["untouched_7_days"] == {"groups": 1, "records": 2, "by_kind": {"audio": 2}}
    assert found["kept_by_him"] == {"confirmed": 7, "corrected": 7, "unsure": 7}
    assert found["uncertain_sound"]["bouts"] == 0 and "not yet" in found["uncertain_sound"]["since"]
    assert {e.event_id for e in untouched} <= events_left(database) and len(events_left(database)) == 29


def test_without_a_copy_nothing_is_removed(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    database, store, events = setup(tmp_path)
    events.append(visual(1000))
    logs = ready(tmp_path / "logs")
    (tmp_path / "backups").write_text("a file where the folder should be")
    result = retention.run(database, store.root, logs, now=datetime.now(UTC) + LATER)
    assert result["skipped"] == "the database backup failed" and result["removed"] == 0
    with database.connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 1
