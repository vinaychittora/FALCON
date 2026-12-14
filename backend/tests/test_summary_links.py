# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Summary numbers open Review lists with exactly that many visits (12 Dec 2026)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import AudioEvent
from app.storage.jsonl import EventStore
from tests.test_summary_api import SESSION, SOURCE, visual

NOW = datetime.now(UTC).replace(microsecond=0)
START = NOW - timedelta(hours=3)


def call(seconds: float, name: str = "Psittacula krameri", common: str = "Rose-ringed Parakeet") -> AudioEvent:
    return AudioEvent(
        job_id=SESSION, source_id=SOURCE, source_filename="Camera", start_ms=int(seconds * 1000),
        end_ms=int(seconds * 1000) + 3000, scientific_name=name, common_name=common, confidence=0.7, models={},
        source_kind="live", time_basis="server_receive_time", captured_at=(START + timedelta(seconds=seconds)).isoformat(),
    )


def seen(track: str, seconds: float, **kwargs: Any):
    event = visual(track, seconds, **kwargs)
    return event.model_copy(update={"captured_at": (START + timedelta(seconds=seconds)).isoformat()})


def setup(tmp_path: Path) -> tuple[Any, TestClient]:
    app = create_app(Settings(data_dir=tmp_path))
    client = TestClient(app)
    events = [
        *[seen("t1", 10 + i * 0.5) for i in range(3)],                    # peafowl, three frames
        seen("t2", 60),                                                    # peafowl, a glimpse
        seen("t3", 90, status="unknown", group="organism"),                # nothing known: hidden
        seen("t4", 120, status="non_wildlife", detector="person"),         # a person: not counted
        seen("t5", 301, name="Psittacula krameri", common="Rose-ringed Parakeet"),  # seen while heard
        seen("t6", 400, name="Psittacula krameri", common="Rose-ringed Parakeet"),  # seen, not heard
        call(300), call(900), call(1200, "Corvus splendens", "House Crow"),
    ]
    for event in events:
        app.state.events.append(event)
    return app, client


def review_total(client: TestClient, **params: Any) -> int:
    query = {"scope": "live", "group": "stay", "limit": 1, **params}
    response = client.get("/api/detections/encounters", params=query)
    assert response.status_code == 200, response.text
    return int(response.json()["total"])


def summary(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/summary", params={"scope": "live", **params})
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_every_link_kind_lists_exactly_the_number_it_shows(tmp_path: Path) -> None:
    app, client = setup(tmp_path)
    client.post("/api/detections/encounters/review", json={
        "encounter_ids": [f"{SESSION}:t1"], "review": {"status": "correct"}})
    for count, status in (("candidates", "counted"), ("verified", "confirmed")):
        for when in ({"period": "24h"}, {}):
            numbers = summary(client, review=count, **when)
            totals = numbers["totals"]
            assert review_total(client, review_status=status, **when) == totals["visits"]
            assert review_total(client, review_status=status, modality="visual", **when) == totals["visual"]
            assert review_total(client, review_status=status, modality="audio", **when) == totals["audio"]
            assert numbers["species"], count
            for row in numbers["species"]:
                name = row["scientific_name"]
                assert review_total(client, review_status=status, species=name, **when) == row["visits"]
                assert review_total(client, review_status=status, species=name, modality="visual", **when) == row["visual"]
                assert review_total(client, review_status=status, species=name, modality="audio", **when) == row["audio"]
    counted = {row["scientific_name"]: row for row in summary(client, period="24h")["species"]}
    # The glimpse counts in the Summary, so its link shows it (Show hidden is on in the link).
    assert counted["Pavo cristatus"]["visits"] == 2
    assert counted["Psittacula krameri"]["visual"] == 2 and counted["Psittacula krameri"]["audio"] == 2
    # The list behind the number is those very visits.
    listed = client.get("/api/detections/encounters", params={
        "scope": "live", "review_status": "counted", "species": "Pavo cristatus", "period": "24h"}).json()
    assert sorted(item["encounter_id"] for item in listed["encounters"]) == [f"{SESSION}:t1", f"{SESSION}:t2"]


def test_species_is_the_final_name_and_a_correction_moves_the_visit(tmp_path: Path) -> None:
    app, client = setup(tmp_path)
    crow = next((t for t in app.state.taxa.read().taxa if t.scientific_name == "Corvus splendens"), None)
    assert review_total(client, review_status="counted", species="Pavo cristatus") == 2
    if crow is not None:
        client.post("/api/detections/encounters/review", json={
            "encounter_ids": [f"{SESSION}:t2"], "review": {"status": "corrected", "corrected_taxon_id": crow.taxon_id}})
        assert review_total(client, review_status="counted", species="Pavo cristatus") == 1
        assert review_total(client, review_status="counted", species="Corvus splendens") == 2
        assert review_total(client, review_status="confirmed", species="Corvus splendens") == 1
    # A name that only a model guessed once, or part of a name, matches nothing.
    assert review_total(client, review_status="counted", species="Pavo") == 0


def test_seen_and_heard_keeps_picture_visits_heard_at_the_same_time(tmp_path: Path) -> None:
    _, client = setup(tmp_path)
    listed = client.get("/api/detections/encounters", params={
        "scope": "live", "modality": "seen_and_heard", "period": "24h", "review_status": "counted"}).json()
    assert [item["encounter_id"] for item in listed["encounters"]] == [f"{SESSION}:t5"]
    assert listed["total"] == 1
    assert review_total(client, modality="seen_and_heard", species="Pavo cristatus", review_status="counted") == 0
    # Seen and heard alone (no status) still lists only picture visits.
    assert review_total(client, modality="seen_and_heard", review_status="unreviewed") == 1


def test_the_next_request_sees_a_verdict_an_undo_and_a_new_record(tmp_path: Path) -> None:
    app, client = setup(tmp_path)
    ask = {"review_status": "counted", "species": "Pavo cristatus", "period": "24h"}
    assert review_total(client, **ask) == 2
    client.post("/api/detections/encounters/review", json={
        "encounter_ids": [f"{SESSION}:t2"], "review": {"status": "false_positive"}})
    assert review_total(client, **ask) == 1
    # t1, t3 (nothing known yet), t5, t6 and the three calls; t2 rejected, t4 a person.
    assert summary(client, period="24h")["totals"]["visits"] == 7
    client.post("/api/detections/encounters/review", json={  # Undo: back to "to review"
        "encounter_ids": [f"{SESSION}:t2"], "review": {"status": "unreviewed"}})
    assert review_total(client, **ask) == 2
    app.state.events.append(seen("t9", 700))
    assert review_total(client, **ask) == 3
    assert next(r for r in summary(client, period="24h")["species"]
                if r["scientific_name"] == "Pavo cristatus")["visits"] == 3


def test_review_without_these_filters_stays_on_its_own_path(tmp_path: Path, monkeypatch: Any) -> None:
    _, client = setup(tmp_path)
    calls: list[int] = []
    original = EventStore.decisive_basis

    def counting(self: EventStore, **kwargs: Any) -> Any:
        calls.append(1)
        return original(self, **kwargs)

    monkeypatch.setattr(EventStore, "decisive_basis", counting)
    for status in ("unreviewed", "confirmed", "unknown", "discarded", "hidden"):
        params = {"review_status": "unreviewed", "hidden_only": "true"} if status == "hidden" else {"review_status": status}
        review_total(client, resolved_only="true", hide_glimpses="true", **params)
    review_total(client, period="7d")
    assert calls == []
    review_total(client, species="Pavo cristatus")
    assert len(calls) == 1


def test_one_pass_serves_the_requests_of_one_filter_change(tmp_path: Path, monkeypatch: Any) -> None:
    app, client = setup(tmp_path)
    passes: list[int] = []
    original = EventStore._decisive_rows

    def counting(self: EventStore, *args: Any) -> Any:
        passes.append(1)
        return original(self, *args)

    monkeypatch.setattr(EventStore, "_decisive_rows", counting)
    summary(client, period="24h")
    for status in ("counted", "unreviewed", "confirmed", "unknown"):
        review_total(client, review_status=status, species="Pavo cristatus", period="24h")
        review_total(client, review_status=status, species="Pavo cristatus", period="24h", resolved_only="true")
    assert len(passes) == 1
