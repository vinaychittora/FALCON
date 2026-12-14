# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""The automatic start resumes the field source that last started observing (12 Dec 2026)."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.schemas import AnalysisSettings
from app.schemas_live import LiveStart, LiveState
from app.services.appliance import AppliancePreferences, ApplianceService
from app.storage.cameras import CameraStore
from app.taxonomy.cache import atomic_json
from tests.test_appliance import Camera, save, setup, wait_for


class Nodes:
    """Paired nodes as the automatic start sees them."""

    def __init__(self, paired: dict[str, str]):
        self.paired = paired
        self.observing: str | None = None
        self.store = self

    def get(self, node_id: str) -> SimpleNamespace:
        if node_id not in self.paired:
            raise KeyError(node_id)
        return SimpleNamespace(node_id=node_id, name=node_id, video_source=self.paired[node_id])

    def ensure_streaming(self, node_id: str) -> dict[str, str]:
        return {}

    def live_request(self, node_id: str, config: AnalysisSettings, status: dict[str, str]) -> LiveStart:
        return LiveStart(name=node_id, url=SecretStr(f"rtsp://node.test/{node_id}"), config=config, save_profile=False)


def with_nodes(tmp_path: Path, paired: dict[str, str]) -> tuple[ApplianceService, CameraStore, Camera, Nodes]:
    service, cameras, camera = setup(tmp_path)
    nodes = Nodes(paired)
    service = ApplianceService(service.settings, cameras, camera, connect_timeout=0.02, retry_delay=0.01, nodes=nodes)
    return service, cameras, camera, nodes


def test_startup_resumes_the_source_that_last_observed(tmp_path: Path) -> None:
    service, cameras, camera, nodes = with_nodes(tmp_path, {"falcon-node": "ip"})
    save(cameras)
    # The stored list choice was the camera; the rig last ran as the node.
    service.configure(AppliancePreferences(auto_observe=True, source="camera"))
    service.remember("node:falcon-node")
    later = ApplianceService(service.settings, cameras, camera, nodes=nodes)
    status = later.status()
    assert status.source == "node:falcon-node" and status.last_used
    assert status.source_name == f"falcon-node · {cameras.public().name} + node sound"
    later.startup()
    wait_for(later, "observing")
    assert camera.requests[0].name == "falcon-node" and nodes.observing == "falcon-node"
    # Only the switch is sent now: the stored key is left as it was.
    later.configure(AppliancePreferences(auto_observe=True))
    assert json.loads(service.path.read_text()) == {"auto_observe": True, "source": "camera"}
    later.shutdown()


def test_the_card_names_what_the_next_start_uses_while_an_automatic_start_runs(tmp_path: Path) -> None:
    service, cameras, camera, nodes = with_nodes(tmp_path, {"falcon-node": "ip"})
    save(cameras)
    service.configure(AppliancePreferences(auto_observe=True))
    service.remember("node:falcon-node")
    later = ApplianceService(service.settings, cameras, camera, nodes=nodes)
    later.startup()
    wait_for(later, "observing")
    # The owner stops on Live and starts the saved camera there: the record now says camera.
    later.suspend(wait=True)
    later.remember("camera")
    status = later.status()
    assert status.source == "camera" and status.last_used
    assert status.source_name == cameras.public().name
    # The automatic observation that ran keeps the source it started with.
    assert later._source == "node:falcon-node"
    later.shutdown()


def test_a_recorded_node_no_longer_paired_falls_back_to_the_stored_source(tmp_path: Path) -> None:
    service, cameras, camera, nodes = with_nodes(tmp_path, {})
    save(cameras)
    service.configure(AppliancePreferences(auto_observe=True))
    atomic_json(service.last_path, {"source": "node:gone"})
    later = ApplianceService(service.settings, cameras, camera, nodes=nodes)
    assert later.status().source == "camera" and not later.status().last_used
    later.startup()
    wait_for(later, "observing")
    assert camera.requests[0].password is not None
    assert camera.requests[0].password.get_secret_value() == "fixture-secret"
    later.shutdown()


def test_without_a_record_startup_behaves_as_before_and_records_what_it_started(tmp_path: Path) -> None:
    service, cameras, camera = setup(tmp_path)
    save(cameras)
    service.configure(AppliancePreferences(auto_observe=True))
    assert not service.last_path.exists() and not service.status().last_used
    service.startup()
    wait_for(service, "observing")
    assert json.loads(service.last_path.read_text()) == {"source": "camera"}
    assert service.status().last_used
    service.shutdown()


def test_the_record_is_written_atomically_and_holds_no_secret(tmp_path: Path) -> None:
    service, cameras, _ = setup(tmp_path)
    save(cameras)
    service.remember("camera")
    service.remember("not a source")  # refused: the record stays as it was
    text = service.last_path.read_text()
    assert json.loads(text) == {"source": "camera"}
    assert [p.name for p in service.last_path.parent.iterdir() if p.name.startswith("last-source")] == ["last-source.json"]
    assert "fixture" not in text and "rtsp" not in text
    service.last_path.write_text("{broken")
    assert service.last_source() is None


def test_live_start_records_the_saved_camera_not_a_typed_one_and_stop_keeps_it(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, model_dir=tmp_path / "models"))
    with TestClient(app) as client:
        app.state.live.start = Mock(return_value=LiveState(status="connecting", session_id="s"))
        record = app.state.appliance.last_path
        typed = client.post("/api/live/start", json={"name": "Typed", "url": "rtsp://typed.test/a", "save_profile": False})
        assert typed.status_code == 202 and not record.exists()
        save(app.state.cameras)
        saved = client.post("/api/live/start", json={
            "name": "Saved", "url": "rtsp://camera.test/stream1", "use_saved_credentials": True, "save_profile": False})
        assert saved.status_code == 202 and json.loads(record.read_text()) == {"source": "camera"}
        client.post("/api/live/stop")
        assert json.loads(record.read_text()) == {"source": "camera"}
        card = client.get("/api/appliance").json()
        assert card["source"] == "camera" and card["last_used"] is True
        assert card["source_name"] == app.state.cameras.public().name


def test_a_media_test_or_upload_is_never_recorded() -> None:
    # Only the three field-source starts write the record; media tests and uploads
    # run through their own services and never call it.
    root = Path(__file__).resolve().parents[1] / "app"
    callers = sorted(
        str(path.relative_to(root)) for path in root.rglob("*.py") if ".remember(" in path.read_text()
    )
    assert callers == ["api/live.py", "api/nodes.py", "services/appliance.py"]
