# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
import threading

import pytest
from pydantic import SecretStr

from app.media.rtsp_source import RTSPSource
from app.nodes.service import NodeManager
from app.nodes.store import NodeStore
from app.schemas import AnalysisSettings
from app.schemas_live import CameraProfileWrite
from app.storage.cameras import CameraStore
from app.storage.database import Database

KEY = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX"
STATUS = {"stream": {"rtsp_port": 8554, "rtsp_path": "falcon", "audio": True}}


def manager(tmp_path):
    db = Database(tmp_path / "f.sqlite3")
    store = NodeStore(db, CameraStore(db, tmp_path / "camera.key"))
    store.save("falcon-node", "falcon-node", "http://falcon-node.test:8780", KEY)
    return NodeManager(store, None), store


def test_node_camera_is_the_default(tmp_path):
    nodes, store = manager(tmp_path)
    assert store.get("falcon-node").video_source == "node"
    request = nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    assert request.url.get_secret_value() == "rtsp://falcon-node.test:8554/falcon" and request.audio_url is None


def test_ip_camera_picture_with_node_sound(tmp_path):
    nodes, store = manager(tmp_path)
    store.cameras.save(CameraProfileWrite(
        name="Waterhole", url=SecretStr("rtsp://camera.test:554/stream1"),
        username=SecretStr("admin"), password=SecretStr("secret"),
    ))
    store.update("falcon-node", video_source="ip")
    request = nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    assert request.connection_url() == "rtsp://admin:secret@camera.test:554/stream1"
    audio = request.audio_url.get_secret_value()
    assert audio.startswith("rtsp://falcon:") and audio.endswith("@falcon-node.test:8554/falcon")
    assert request.config.audio_enabled is True


def test_ip_camera_without_a_saved_camera_is_explained(tmp_path):
    nodes, store = manager(tmp_path)
    store.update("falcon-node", video_source="ip")
    with pytest.raises(Exception, match="no IP camera is saved"):
        nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    with pytest.raises(ValueError):
        store.update("falcon-node", video_source="usb")


class Client:
    def __init__(self, calls):
        self.calls = calls

    def stream(self, action):
        self.calls.append(action)


def observed(tmp_path, source):
    nodes, store = manager(tmp_path)
    store.cameras.save(CameraProfileWrite(
        name="Backyard", url=SecretStr("rtsps://camera.test:554/video/live?channel=1&subtype=0"),
        username=SecretStr("admin"), password=SecretStr("p@ss:w/rd#?%+ x"),
    ))
    store.update("falcon-node", video_source=source)
    calls = []
    nodes.client = lambda node_id: Client(calls)
    nodes.observing = "falcon-node"
    status = {**STATUS, "stream": {**STATUS["stream"], "night": {"mode": "auto", "applied_by": "falcon"}}}
    nodes._snapshots["falcon-node"] = type("S", (), {"status": status})()  # noqa: SLF001
    nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    return nodes, store, calls


def test_node_camera_keeps_its_self_heal_and_night_picture(tmp_path):
    nodes, _, calls = observed(tmp_path, "node")
    assert nodes.observed_picture_from_node() is True
    assert nodes.night_mode() == "auto"
    assert nodes.restart_observed_camera() is True and calls == ["restart_camera"]


def test_ip_camera_picture_is_never_treated_as_the_node_webcam(tmp_path):
    nodes, _, calls = observed(tmp_path, "ip")
    assert nodes.observed_picture_from_node() is False
    assert nodes.night_mode() is None  # no FALCON night processing on the camera's frames
    assert nodes.restart_observed_camera() is False and calls == []  # the node's camera is not restarted


def test_switching_the_setting_does_not_change_the_running_session(tmp_path):
    nodes, store, _ = observed(tmp_path, "ip")
    store.update("falcon-node", video_source="node")  # takes effect at the next start
    assert nodes.observed_picture_from_node() is False and nodes.restart_observed_camera() is False
    nodes.live_request("falcon-node", AnalysisSettings(), STATUS)
    assert nodes.observed_picture_from_node() is True


def test_nothing_observed_through_a_node_is_not_a_node_picture(tmp_path):
    nodes, _ = manager(tmp_path)
    assert nodes.observed_picture_from_node() is False and nodes.restart_observed_camera() is False


def test_reader_opens_sound_from_the_node_and_picture_from_the_camera():
    opened = []

    def open_container(url, **kwargs):
        opened.append((url, kwargs["options"]["allowed_media_types"]))
        raise OSError("test: no network")

    source = RTSPSource(
        "rtsp://camera/stream1", threading.Event(), 0.0, lambda *_: None, lambda *_: None,
        lambda *_: None, lambda *_: None, open_container=open_container, audio_url="rtsp://node/falcon",
    )
    for media in ("video", "audio", "video+audio"):
        try:
            source._open(media)  # noqa: SLF001
        except OSError:
            pass
    assert opened == [
        ("rtsp://camera/stream1", "video"), ("rtsp://node/falcon", "audio"), ("rtsp://node/falcon", "video+audio"),
    ]
