# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Keep what the owner marked, remove the rest (rules of 12 Dec 2026).

- Confirmed and corrected: records and recordings kept for good.
- Discard / Not an animal: the hourly pass removes the recording an hour after the newest
  verdict (Undo inside that hour gives it back); the daily run then removes the record
  itself completely. A line about each goes to data/logs/discarded-records.jsonl first.
- No verdict, shown or hidden: the visit or sound bout goes completely 7 days after capture.
- Uncertain sound (a bout that would only be hidden) is not saved: the hourly pass removes
  it once the bout is closed; data/logs/sound-not-saved.jsonl names it, one line a day.
- Unsure: kept; its recording goes after 60 days, the record, picture and details stay.
- Night pictures below 0.50 (since 13 Dec 2026): a picture visit that closes in true night
  (twilight excluded) with a best species score below 0.50 and no verdict is not saved;
  the hourly pass removes it once closed, with its stay recording only when every record
  in that recording goes too. Visits closed before the rule first ran stay. By day and in
  twilight nothing changes.

Every removal is written to data/logs/retention.jsonl. The very first run only writes a
dry-run report (data/logs/retention-dry-run.json); before the first run that deletes,
the database is copied once into data/backups.

The full run is once a day at 03:30 India time, a quiet hour at the bowl; the hourly pass
looks at discarded media and uncertain sound.
"""

import json
import logging
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.media.sound_cleanup import read_wav, spectrogram_png
from app.media.sun import sun_phase
from app.services.stays import shared_copy_path, small_copy_path

log = logging.getLogger("falcon.retention")
KEEP_DAYS = 60
# Discard / Not an animal: an hour after the newest verdict, so a wrong discard can be undone.
REJECTED_AGE = timedelta(hours=1)
HOURLY = 3600.0  # seconds between the discard-only passes
MARKED = ("correct", "corrected")  # Confirm, Correct: kept for good
REJECTED = ("false_positive", "discarded")  # Not an animal, Discard: gone an hour after the verdict
RUN_AT_UTC = (22, 0)  # 03:30 IST
BACKUP_MARK = "retention-v2-backup.json"  # the database copy made before the first run that deletes
# Uncertain sound (since 12 Dec 2026): a closed bout that would only be hidden is not kept.
SOUND_CLOSED = timedelta(minutes=30)  # a bout stays open at most 15 min, plus 2 min to the next call
SOUND_SINCE = "unsure-sound-since.txt"  # bouts first written before this time stay for the 7-day rule
SOUND_LOG = "sound-not-saved.jsonl"
REJECTED_LOG = "discarded-records.jsonl"  # one line per discarded record before it is removed
# Night pictures below the floor (since 13 Dec 2026): a picture visit that closes in true
# night with a best name score below NIGHT_FLOOR and no verdict is not saved. Fixed, no setting.
NIGHT_FLOOR = 0.50  # the best species score over the visit's frames (no score counts as 0)
NIGHT_FLOOR_SINCE = "night-floor-since.txt"  # visits closed before this time are never touched
NIGHT_FLOOR_LOG = "night-pictures-not-saved.jsonl"  # one line a day: visits, records, names
NIGHT_FLOOR_SETTLE = timedelta(minutes=30)  # closed this long: its stay recording is written
NIGHT_FLOOR_LOOKBACK = timedelta(days=2)  # a visit not removable within 2 days stays


@dataclass
class Candidate:
    evidence_id: str
    media_kind: str
    captured_at: str
    path: Path | None
    size_bytes: int
    rejected: bool = False  # due because every link is Discard / Not an animal: re-checked before removal


def candidates(connection: Any, root: Path, now: datetime, only_rejected: bool = False) -> list[Candidate]:
    """Media due for thinning:

    - any linked record Confirmed or Corrected: kept for good;
    - every linked record Discarded / Not an animal: removed an hour after the newest verdict;
    - otherwise removed after 60 days: since 12 Dec 2026 that leaves Unsure records and
      posted groups without a verdict (untouched records go whole after 7 days).

    only_rejected (the hourly pass): just the first kind, found in SQL first.
    """
    marks = ",".join("?" * len(REJECTED))
    rejected_only = (
        " AND EXISTS (SELECT 1 FROM evidence_links l WHERE l.evidence_id=e.evidence_id)"
        " AND NOT EXISTS (SELECT 1 FROM evidence_links l JOIN observations o ON o.event_id=l.event_id"
        f" WHERE l.evidence_id=e.evidence_id AND o.review_status NOT IN ({marks}))"
    ) if only_rejected else ""
    rows = connection.execute(
        "SELECT e.evidence_id, e.payload FROM evidence e WHERE e.status IN ('ready','partial') "
        "AND e.captured_at < ?" + rejected_only,
        ((now - REJECTED_AGE).isoformat(), *(REJECTED if only_rejected else ())),
    ).fetchall()
    found = []
    for row in rows:
        links = connection.execute(
            "SELECT o.review_status, json_extract(o.payload,'$.review.updated_at') AS reviewed "
            "FROM evidence_links l JOIN observations o ON o.event_id=l.event_id WHERE l.evidence_id=?",
            (row["evidence_id"],),
        ).fetchall()
        statuses = [link["review_status"] for link in links]
        if any(status in MARKED for status in statuses):
            continue
        payload = json.loads(row["payload"])
        since = datetime.fromisoformat(payload["captured_at"])
        rejected = bool(links) and all(status in REJECTED for status in statuses)
        if only_rejected and not rejected:
            continue
        if rejected:
            for link in links:
                if link["reviewed"]:
                    since = max(since, datetime.fromisoformat(link["reviewed"]))
        wait = REJECTED_AGE if rejected else timedelta(days=KEEP_DAYS)
        if now - since < wait:
            continue
        relative = payload.get("relative_path")
        found.append(Candidate(
            row["evidence_id"], payload["media_kind"], payload["captured_at"],
            root / relative if relative else None, int(payload.get("size_bytes") or 0), rejected,
        ))
    return found


def run(database: Any, root: Path, logs: Path, now: datetime | None = None, hourly: bool = False,
        site: tuple[float, float] | None = None) -> dict[str, Any]:
    """The daily run, or with hourly=True the discard-only pass (never a dry run).
    site (latitude, longitude) turns on the night-picture floor; without it the rule is off."""
    now = now or datetime.now(UTC)
    logs.mkdir(parents=True, exist_ok=True)
    journal, dry = logs / "retention.jsonl", logs / "retention-dry-run.json"
    if hourly and not dry.exists():
        return {"dry_run": False, "removed": 0, "bytes": 0, "skipped": "the first daily run has not happened"}
    with database.connection() as connection:
        found = candidates(connection, root, now, only_rejected=hourly)
    if not dry.exists():
        report = {
            "at": now.isoformat(timespec="seconds"), "would_remove": len(found),
            "bytes": sum(c.size_bytes for c in found),
            "items": [{"evidence_id": c.evidence_id, "kind": c.media_kind, "captured_at": c.captured_at}
                      for c in found],
        }
        dry.write_text(json.dumps(report, indent=1))
        return {"dry_run": True, **{k: report[k] for k in ("would_remove", "bytes")}}
    if not ensure_backup(database, logs, now):
        return {"dry_run": False, "removed": 0, "bytes": 0, "skipped": "the database backup failed"}
    removed = freed = 0
    for item in found:
        try:
            gone = _remove(database, item, journal, now, "hourly" if hourly else "daily", recheck=item.rejected)
            if gone is not None:
                freed += gone
                removed += 1
        except Exception as exc:  # noqa: BLE001 - one bad file never stops the rest
            log.warning("retention: %s not thinned (%s)", item.evidence_id, type(exc).__name__)
    result: dict[str, Any] = {"dry_run": False, "removed": removed, "bytes": freed}
    try:
        result["sound_not_saved"] = drop_unsure_sound(database, root, logs, now)
    except Exception as exc:  # noqa: BLE001 - the media part above already ran
        log.warning("retention: uncertain sound not removed (%s)", type(exc).__name__)
    if site is not None:
        try:
            result["night_pictures_not_saved"] = drop_night_pictures(database, root, logs, now, site)
        except Exception as exc:  # noqa: BLE001 - the parts above already ran
            log.warning("retention: night pictures below the floor not removed (%s)", type(exc).__name__)
    if not hourly:
        try:
            result["discards_removed"] = delete_rejected(database, root, logs, now)
        except Exception as exc:  # noqa: BLE001
            log.warning("retention: discarded records not removed (%s)", type(exc).__name__)
        try:
            result["untouched_cleared"] = clear_untouched(database, root, journal, now)
        except Exception as exc:  # noqa: BLE001 - the media part above already ran
            log.warning("retention: untouched records not cleared (%s)", type(exc).__name__)
    return result


def unsure_sound_due(connection: Any, now: datetime, since: str) -> dict[str, tuple[list[str], str]]:
    """Sound bouts FALCON would hide (Probable, cleaned pass disagrees, or a bird not
    recorded in Rajasthan), live, with no verdict on any record, first written at or after
    `since`, and closed: nothing written for SOUND_CLOSED, longer than a bout can stay open,
    so no later call can make it Likely. {bout key: (record ids, name)}."""
    from app.storage.jsonl import ENCOUNTER_KEY_SQL, SOUND_PROBABLE_SQL, tables
    from app.storage.observation_context import capture_time_sql, origin_sql

    available = tables(connection)
    captured, written = f"julianday({capture_time_sql(available)})", "julianday(e.recorded_at)"
    newest = f"COALESCE(max({captured}, {written}), {captured}, {written})"
    rows = connection.execute(
        f"SELECT {ENCOUNTER_KEY_SQL} AS k, group_concat(e.event_id), "
        "MAX(COALESCE(json_extract(e.payload,'$.common_name'), json_extract(e.payload,'$.scientific_name'), 'sound')) "
        f"FROM observations e WHERE e.modality='audio' AND ({origin_sql(available)})='live' GROUP BY k "
        f"HAVING {SOUND_PROBABLE_SQL} AND MIN(julianday(e.recorded_at)) >= julianday(?) "
        f"AND MAX({newest}) < julianday(?)",
        (since, (now - SOUND_CLOSED).isoformat())).fetchall()
    return {row[0]: (row[1].split(","), row[2]) for row in rows}


def drop_unsure_sound(database: Any, root: Path, logs: Path, now: datetime) -> dict[str, Any]:
    """Uncertain sound is not saved (since 12 Dec 2026): each closed bout that would only
    be hidden goes completely, records and recordings only it uses. The first pass only
    notes the time: bouts stored before it stay until the 7-day rule. Each day's bouts and
    names are added to one line of data/logs/sound-not-saved.jsonl."""
    from app.services.rodents import purge_visits

    marker = logs / SOUND_SINCE
    if not marker.exists():
        marker.write_text(now.isoformat())
        return {"bouts": 0, "records": 0, "bytes": 0}
    with database.connection() as connection:
        due = unsure_sound_due(connection, now, marker.read_text().strip())
    if not due:
        return {"bouts": 0, "records": 0, "bytes": 0}
    done = purge_visits(database, root, list(due), reason="unsure-sound",
                        events={key: ids for key, (ids, _) in due.items()}, unreviewed_only=True)
    names: dict[str, int] = {}
    for key in done.removed:
        names[due[key][1]] = names.get(due[key][1], 0) + 1
    records = done.rows.get("observations", 0)
    _add_to_day(logs / SOUND_LOG, now, len(done.removed), records, done.bytes, names)
    return {"bouts": len(done.removed), "records": records, "bytes": done.bytes}


def night_floor_time(moment: datetime, site: tuple[float, float]) -> bool:
    """The time condition of the night-picture floor: true night at the site (sun_phase
    "night", twilight excluded), the clock of the no-score night rule. Returning True
    here would apply the floor at any time of day."""
    return sun_phase(moment, site[0], site[1]) == "night"


@dataclass
class NightPicture:
    records: list[str]
    name: str
    best: float
    closed_at: str


def night_floor_due(connection: Any, now: datetime, since: str, site: tuple[float, float]) -> dict[str, NightPicture]:
    """Picture visits the night floor removes: closed at or after `since` (and long enough
    ago for the stay recording to be written), in true night, live, every record unreviewed,
    best species score below NIGHT_FLOOR (none counts as 0). A recording shared with any
    record outside these visits keeps all the visits it holds. {visit id: NightPicture}."""
    from app.storage.jsonl import tables
    from app.storage.observation_context import origin_sql

    available = tables(connection)
    start = max(datetime.fromisoformat(since), now - NIGHT_FLOOR_LOOKBACK)
    closed = connection.execute(
        "SELECT visit_id, job_id, payload FROM visits WHERE json_extract(payload,'$.closed_at') >= ? "
        "AND json_extract(payload,'$.closed_at') < ?",
        (start.isoformat(), (now - NIGHT_FLOOR_SETTLE).isoformat())).fetchall()
    due: dict[str, NightPicture] = {}
    for visit_id, job_id, payload in closed:
        visit = json.loads(payload)
        if not night_floor_time(datetime.fromisoformat(visit["closed_at"]), site):
            continue
        rows = connection.execute(
            "SELECT e.event_id, e.modality, e.review_status, json_extract(e.payload,'$.classification.score'), "
            f"json_extract(e.payload,'$.classification.common_name'), ({origin_sql(available)}) FROM observations e "
            "WHERE e.job_id=? AND json_extract(e.payload,'$.visit_id')=?", (job_id, visit_id)).fetchall()
        if not rows or any(r[1] != "visual" or r[2] != "unreviewed" or r[5] != "live" for r in rows):
            continue
        best = max((r[3] or 0.0) for r in rows)
        if best >= NIGHT_FLOOR:
            continue
        top = max(rows, key=lambda r: r[3] or 0.0)
        due[visit_id] = NightPicture([r[0] for r in rows], visit.get("name") or top[4] or "picture", best,
                                     visit["closed_at"])
    # A stay recording goes only with every record it holds: drop visits whose recordings
    # also hold records of anything else, until no such visit is left.
    owner = {event: visit for visit, item in due.items() for event in item.records}
    changed = True
    while changed:
        changed = False
        for visit_id in list(due):
            marks = ",".join("?" * len(due[visit_id].records))
            others = connection.execute(
                f"SELECT DISTINCT o.event_id FROM evidence_links l JOIN evidence_links o ON o.evidence_id=l.evidence_id "
                f"WHERE l.event_id IN ({marks})", due[visit_id].records).fetchall()
            if any(owner.get(row[0]) not in due for row in others):
                for event in due.pop(visit_id).records:
                    owner.pop(event, None)
                changed = True
    return due


def drop_night_pictures(database: Any, root: Path, logs: Path, now: datetime,
                        site: tuple[float, float]) -> dict[str, Any]:
    """Night pictures below the floor are not saved (since 13 Dec 2026). The first pass only
    notes the time: visits closed before it stay. Each removed visit gets a line in
    retention.jsonl first; each day's count and names go to night-pictures-not-saved.jsonl."""
    from app.services.rodents import purge_visits

    marker = logs / NIGHT_FLOOR_SINCE
    if not marker.exists():
        marker.write_text(now.isoformat())
        return {"visits": 0, "records": 0, "bytes": 0}
    with database.connection() as connection:
        due = night_floor_due(connection, now, marker.read_text().strip(), site)
    if not due:
        return {"visits": 0, "records": 0, "bytes": 0}
    with (logs / "retention.jsonl").open("a") as journal:
        for visit_id, item in due.items():
            journal.write(json.dumps({
                "at": now.isoformat(timespec="seconds"), "pass": "night-floor", "visit_id": visit_id,
                "name": item.name, "best_score": round(item.best, 4), "closed_at": item.closed_at,
                "records": len(item.records)}) + "\n")
    done = purge_visits(database, root, list(due), reason="night-floor",
                        events={visit_id: item.records for visit_id, item in due.items()}, unreviewed_only=True)
    names: dict[str, int] = {}
    for visit_id in done.removed:
        names[due[visit_id].name] = names.get(due[visit_id].name, 0) + 1
    records = done.rows.get("observations", 0)
    _add_to_day(logs / NIGHT_FLOOR_LOG, now, len(done.removed), records, done.bytes, names, unit="visits")
    return {"visits": len(done.removed), "records": records, "bytes": done.bytes}


def _add_to_day(path: Path, now: datetime, bouts: int, records: int, size: int, names: dict[str, int],
                unit: str = "bouts") -> None:
    """One line per day (UTC date): counts and names add up over the day's passes."""
    day = now.date().isoformat()
    lines = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    entry = next((line for line in lines if line.get("day") == day), None)
    if entry is None:
        entry = {"day": day, unit: 0, "records": 0, "bytes": 0, "names": {}}
        lines.append(entry)
    entry[unit] += bouts
    entry["records"] += records
    entry["bytes"] += size
    for name, count in names.items():
        entry["names"][name] = entry["names"].get(name, 0) + count
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(line) + "\n" for line in lines))
    temporary.replace(path)


def rejected_due(connection: Any, now: datetime) -> list[Any]:
    """Live records whose verdict is Discard or Not an animal and is more than an hour old
    (the hourly pass has had its chance and Undo its hour), outside any posted group."""
    from app.storage.jsonl import ENCOUNTER_KEY_SQL, tables
    from app.storage.observation_context import capture_time_sql, origin_sql

    available = tables(connection)
    posted = (f" AND {ENCOUNTER_KEY_SQL} NOT IN (SELECT encounter_id FROM inat_posts)"
              if "inat_posts" in available else "")
    marks = ",".join("?" * len(REJECTED))
    return list(connection.execute(
        f"SELECT e.event_id, e.modality, e.review_status, e.payload, {capture_time_sql(available)} AS captured, "
        f"{ENCOUNTER_KEY_SQL} AS k, (SELECT v.payload FROM visits v WHERE v.visit_id=json_extract(e.payload,'$.visit_id')) "
        f"AS visit FROM observations e WHERE e.review_status IN ({marks}) AND ({origin_sql(available)})='live' "
        "AND julianday(COALESCE(json_extract(e.payload,'$.review.updated_at'), e.recorded_at)) < julianday(?)" + posted,
        (*REJECTED, (now - REJECTED_AGE).isoformat())).fetchall())


def _rejected_line(row: Any, now: datetime) -> dict[str, Any]:
    """What a removed record said, for tuning later: names, scores, tier and verdict."""
    payload = json.loads(row["payload"])
    visit = json.loads(row["visit"]) if row["visit"] else {}
    line: dict[str, Any] = {"at": now.isoformat(timespec="seconds"), "event_id": row["event_id"],
                            "kind": row["modality"], "captured_at": row["captured"], "group": row["k"],
                            "verdict": row["review_status"], "verdict_at": (payload.get("review") or {}).get("updated_at")}
    if row["modality"] == "audio":
        confidence = payload.get("confidence") or 0.0
        disagrees = payload.get("cleaned_agrees") is False
        line.update(common_name=payload.get("common_name"), scientific_name=payload.get("scientific_name"),
                    confidence=confidence, cleaned_score=payload.get("cleaned_score"),
                    cleaned_agrees=payload.get("cleaned_agrees"), outside_area=payload.get("outside_area"),
                    tier="likely" if confidence >= 0.6 and not disagrees else "probable")
    else:
        found = payload.get("classification") or {}
        line.update(common_name=found.get("common_name"), scientific_name=found.get("scientific_name"),
                    score=found.get("score"), status=found.get("status"), broad_group=found.get("broad_group"),
                    detector=(payload.get("detector") or {}).get("score"),
                    tier=visit.get("tier"), visit_name=visit.get("name"))
    return line


def delete_rejected(database: Any, root: Path, logs: Path, now: datetime) -> dict[str, Any]:
    """The owner's discards go completely (since 12 Dec 2026): every record Discarded or Not an
    animal, once its hour has passed. Row, picture and details go; a recording also held by
    a record that is not rejected stays. One line per record goes to
    data/logs/discarded-records.jsonl first: the evidence for tuning, no pictures."""
    from app.services.rodents import purge_records

    with database.connection() as connection:
        due = rejected_due(connection, now)
    if not due:
        return {"records": 0, "visits": 0, "files": 0, "bytes": 0}
    with (logs / REJECTED_LOG).open("a") as output:
        for row in due:
            output.write(json.dumps(_rejected_line(row, now)) + "\n")
    done = purge_records(database, root, [row["event_id"] for row in due], reason="discarded")
    return {"records": len(done.removed), "visits": done.visits, "files": len(done.files), "bytes": done.bytes}


def ensure_backup(database: Any, logs: Path, now: datetime) -> bool:
    """One copy of the database before the first run that deletes under the rules of
    12 Dec 2026 (data/backups); the mark in the logs folder says where it went. Without
    the copy nothing is removed."""
    mark = logs / BACKUP_MARK
    if mark.exists():
        return True
    folder = Path(database.path).parent / "backups"
    target = folder / f"falcon-before-retention-v2-{now:%Y%m%dT%H%M%SZ}.sqlite3"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        source, copy = sqlite3.connect(database.path), sqlite3.connect(target)
        try:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")  # one self-contained file
        finally:
            source.close()
            copy.close()
        target.chmod(0o600)
    except (OSError, sqlite3.Error) as exc:
        log.warning("retention: database backup failed (%s); nothing removed", type(exc).__name__)
        return False
    mark.write_text(json.dumps({"at": now.isoformat(timespec="seconds"), "path": str(target),
                                "bytes": target.stat().st_size}))
    return True


def untouched_due(connection: Any, now: datetime) -> dict[str, list[str]]:
    """Visits and sound bouts, shown or hidden (field recordings only, never tests), with no
    verdict on any record and no post, older than UNTOUCHED_CLEAR_DAYS: {group key: record ids}.
    Rejected records past their hour do not count: the daily run removes them first.

    A record's age counts from the LATER of its capture time and when it was written, so a
    wrong node clock never shortens the 7 days; a record without a readable time never counts
    as old, and a group without any readable time stays."""
    from app.storage.jsonl import ENCOUNTER_KEY_SQL, UNTOUCHED_CLEAR_DAYS, tables
    from app.storage.observation_context import capture_time_sql, origin_sql

    available = tables(connection)
    captured, written = f"julianday({capture_time_sql(available)})", "julianday(e.recorded_at)"
    newest = f"COALESCE(max({captured}, {written}), {captured}, {written})"
    cut = (now - timedelta(days=UNTOUCHED_CLEAR_DAYS)).isoformat()
    marks = ",".join("?" * len(REJECTED))
    gone = (f"(e.review_status IN ({marks}) AND julianday(COALESCE(json_extract(e.payload,'$.review.updated_at'), "
            "e.recorded_at)) < julianday(?))")
    gone_args = (*REJECTED, (now - REJECTED_AGE).isoformat())
    keys = {row[0] for row in connection.execute(
        f"SELECT {ENCOUNTER_KEY_SQL} AS k FROM observations e WHERE ({origin_sql(available)})='live' "
        f"AND NOT {gone} GROUP BY k HAVING MAX(e.review_status!='unreviewed')=0 AND MAX({newest}) < julianday(?)",
        (*gone_args, cut))}
    if not keys:
        return {}
    found: dict[str, list[str]] = {}
    for event_id, key in connection.execute(
            f"SELECT e.event_id, {ENCOUNTER_KEY_SQL} FROM observations e WHERE NOT {gone}", gone_args):
        if key in keys:
            found.setdefault(key, []).append(event_id)
    return found


def clear_untouched(database: Any, root: Path, journal: Path, now: datetime) -> dict[str, Any]:
    """Untouched records cleared (since 12 Dec 2026; hidden ones only since 24 Nov): visits
    and sound bouts, shown or hidden, with no verdict 7 days after capture go completely,
    records and the recordings only they use, through the same removal as the rats at night.
    Any verdict or a post keeps them; Unsure keeps the 60-day rule for its recording."""
    from app.services.rodents import purge_visits

    with database.connection() as connection:
        due = untouched_due(connection, now)
    if not due:
        return {"visits": 0, "records": 0, "bytes": 0}
    done = purge_visits(database, root, list(due), reason="untouched-7-days", events=due, unreviewed_only=True)
    line = {"at": now.isoformat(timespec="seconds"), "pass": "untouched-clear", "visits": len(done.removed),
            "kept": len(done.kept), "records": done.rows.get("observations", 0), "files": len(done.files),
            "bytes": done.bytes}
    with journal.open("a") as output:
        output.write(json.dumps(line) + "\n")
    return {"visits": len(done.removed), "records": line["records"], "bytes": done.bytes}


def _still_rejected(database: Any, evidence_id: str) -> bool:
    """Right before removal: every linked record is still Discard / Not an animal (an Undo
    in the meantime keeps the footage)."""
    with database.connection() as connection:
        statuses = [r[0] for r in connection.execute(
            "SELECT o.review_status FROM evidence_links l JOIN observations o ON o.event_id=l.event_id "
            "WHERE l.evidence_id=?", (evidence_id,))]
    return bool(statuses) and all(s in REJECTED for s in statuses)


def _remove(database: Any, item: Candidate, journal: Path, now: datetime, pass_name: str = "daily",
            recheck: bool = False) -> int | None:
    if recheck and not _still_rejected(database, item.evidence_id):
        return None
    freed = 0
    if item.path and item.path.exists():
        if item.media_kind == "audio":
            picture = item.path.with_name(f"{item.path.stem}.spectrogram.png")
            if not picture.exists():
                samples, rate = read_wav(item.path.read_bytes())
                picture.write_bytes(spectrogram_png(samples, rate))
        for extra in (small_copy_path(item.path), shared_copy_path(item.path), item.path.with_name(f"{item.path.stem}.clean-v2.wav"),
                      item.path.with_name(f"{item.path.stem}.clean-v3.wav")):
            if extra.exists():
                freed += extra.stat().st_size
                extra.unlink()
        freed += item.path.stat().st_size
        item.path.unlink()
    message = (
        "Recording removed by the keep-marked rule (confirmed and corrected visits are kept "
        "for good); the picture and all details are kept."
    )
    with database.connection() as connection:
        connection.execute(
            "UPDATE evidence SET status='removed', payload=json_set(payload,'$.status','removed',"
            "'$.message',?) WHERE evidence_id=? AND status IN ('ready','partial')",
            (message, item.evidence_id),
        )
    with journal.open("a") as output:
        output.write(json.dumps({
            "at": now.isoformat(timespec="seconds"), "evidence_id": item.evidence_id,
            "kind": item.media_kind, "captured_at": item.captured_at, "bytes": freed, "pass": pass_name,
        }) + "\n")
    return freed


def status(database: Any, root: Path, now: datetime | None = None) -> dict[str, Any]:
    """For System: space used by recordings, per day, kept for good, next thinning."""
    now = now or datetime.now(UTC)
    marked = ",".join(f"'{m}'" for m in MARKED)
    with database.connection() as connection:
        used = connection.execute(
            "SELECT COALESCE(SUM(json_extract(payload,'$.size_bytes')),0) FROM evidence "
            "WHERE status IN ('ready','partial')").fetchone()[0]
        week = connection.execute(
            "SELECT COALESCE(SUM(json_extract(payload,'$.size_bytes')),0) FROM evidence "
            "WHERE status IN ('ready','partial') AND captured_at >= ?",
            ((now - timedelta(days=7)).isoformat(),)).fetchone()[0]
        kept = connection.execute(
            "SELECT COUNT(DISTINCT l.evidence_id) FROM evidence_links l JOIN observations o ON o.event_id=l.event_id "
            f"JOIN evidence e ON e.evidence_id=l.evidence_id WHERE o.review_status IN ({marked}) "
            "AND e.status IN ('ready','partial')").fetchone()[0]
        oldest = connection.execute(
            "SELECT MIN(e.captured_at) FROM evidence e WHERE e.status IN ('ready','partial') AND NOT EXISTS ("
            "SELECT 1 FROM evidence_links l JOIN observations o ON o.event_id=l.event_id "
            f"WHERE l.evidence_id=e.evidence_id AND o.review_status IN ({marked}))").fetchone()[0]
    small = sum(p.stat().st_size for p in root.glob("*.small.mp4")) + sum(p.stat().st_size for p in root.glob("*.shared.mp4")) if root.exists() else 0
    first = (datetime.fromisoformat(oldest) + timedelta(days=KEEP_DAYS)).date().isoformat() if oldest else None
    return {
        "used_bytes": int(used) + small, "per_day_bytes": int(week) // 7, "kept_for_good": int(kept),
        "keep_days": KEEP_DAYS, "first_thinning": first,
    }


def report(connection: Any, root: Path, logs: Path, now: datetime | None = None) -> dict[str, Any]:
    """What the next runs would remove, by class, without removing anything (needs a
    connection whose rows read by name). Confirmed, corrected and Unsure records are
    counted as kept: no rule removes them."""
    now = now or datetime.now(UTC)
    rejected = rejected_due(connection, now)
    untouched = untouched_due(connection, now)
    marker = logs / SOUND_SINCE
    since = marker.read_text().strip() if marker.exists() else None
    sound = unsure_sound_due(connection, now, since) if since else {}
    media = candidates(connection, root, now)
    kinds: dict[str, int] = {}
    ids = [event_id for members in untouched.values() for event_id in members]
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        for kind, count in connection.execute(
                f"SELECT modality, COUNT(*) FROM observations WHERE event_id IN ({','.join('?' * len(chunk))}) "
                "GROUP BY modality", chunk):
            kinds[kind] = kinds.get(kind, 0) + count
    by_verdict: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for row in rejected:
        by_verdict[row["review_status"]] = by_verdict.get(row["review_status"], 0) + 1
        by_kind[row["modality"]] = by_kind.get(row["modality"], 0) + 1
    kept = dict(connection.execute(
        "SELECT review_status, COUNT(*) FROM observations WHERE review_status IN ('correct','corrected','unknown') "
        "GROUP BY review_status").fetchall())
    return {
        "at": now.isoformat(timespec="seconds"),
        "discards": {"records": len(rejected), "groups": len({row["k"] for row in rejected}),
                     "by_verdict": by_verdict, "by_kind": by_kind},
        "untouched_7_days": {"groups": len(untouched), "records": len(ids), "by_kind": kinds},
        "uncertain_sound": {"bouts": len(sound), "records": sum(len(m) for m, _ in sound.values()),
                            "since": since or "not yet: the first pass only notes the time"},
        "recordings_thinned": {"files": len(media), "bytes": sum(c.size_bytes for c in media),
                               "after_a_discard": sum(c.rejected for c in media)},
        "kept_by_him": {"confirmed": kept.get("correct", 0), "corrected": kept.get("corrected", 0),
                        "unsure": kept.get("unknown", 0)},
    }


def main(argv: list[str] | None = None) -> int:
    """python -m app.services.retention report [--data DIR]: read only, prints JSON."""
    import argparse

    parser = argparse.ArgumentParser(description="What the next retention runs would remove (read only).")
    parser.add_argument("command", choices=["report"])
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[3] / "data")
    args = parser.parse_args(argv)
    connection = sqlite3.connect(f"file:{args.data / 'falcon.sqlite3'}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        print(json.dumps(report(connection, args.data / "evidence", args.data / "logs"), indent=1))
    finally:
        connection.close()
    return 0


class RetentionJob:
    """The full run once a day at 03:30 India time, and the discard-only pass every hour
    in between (the first one an hour after start); stop() ends the thread."""

    def __init__(self, database: Any, root: Path, logs: Path, site: Callable[[], tuple[float, float] | None] | None = None):
        # site: the site's latitude and longitude, read at each pass; None turns the night floor off.
        self.database, self.root, self.logs, self.site = database, root, logs, site
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="falcon-retention", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    @staticmethod
    def next_run(now: datetime) -> datetime:
        at = now.replace(hour=RUN_AT_UTC[0], minute=RUN_AT_UTC[1], second=0, microsecond=0)
        return at if at > now else at + timedelta(days=1)

    @staticmethod
    def next_step(now: datetime, last_hourly: datetime) -> tuple[float, bool]:
        """Seconds to wait and whether the step after it is the daily run."""
        daily = (RetentionJob.next_run(now) - now).total_seconds()
        hourly = max(0.0, (last_hourly + timedelta(seconds=HOURLY) - now).total_seconds())
        return (daily, True) if daily <= hourly else (hourly, False)

    def _loop(self) -> None:
        last_hourly = datetime.now(UTC)
        while True:
            wait, daily = self.next_step(datetime.now(UTC), last_hourly)
            if self._stop.wait(max(1.0, wait)):
                return
            try:
                site = self.site() if self.site else None
                result = run(self.database, self.root, self.logs, hourly=not daily, site=site)
                if daily or result.get("removed"):
                    log.info("retention (%s): %s", "daily" if daily else "hourly", result)
            except Exception as exc:  # noqa: BLE001
                log.warning("retention run failed: %s", type(exc).__name__)
            last_hourly = datetime.now(UTC)  # the daily run covers the hour too


if __name__ == "__main__":
    raise SystemExit(main())
