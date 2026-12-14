# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""A USB microphone when plugged in, otherwise the audio HAT (rig 2, 10 Dec 2026)."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from falcon_node import media
from falcon_node.agent import Agent
from falcon_node.config import NodeState
from tests import test_media_and_api
from tests.test_media_and_api import call

node = test_media_and_api.node  # the running-node pytest fixture

# `arecord -l` and `amixer -c Microphone scontents` as the rig 2 node printed them.
BOTH = """**** List of CAPTURE Hardware Devices ****
card 1: Microphone [USB Lavalier Microphone], device 0: USB Audio [USB Audio]
  Subdevices: 1/1
  Subdevice #0: subdevice #0
card 2: Zero [RPi Codec Zero], device 0: Raspberry Pi Codec Zero HiFi da7213-hifi-0 [Raspberry Pi Codec Zero HiFi da7213-hifi-0]
  Subdevices: 0/1
  Subdevice #0: subdevice #0
"""
HAT_ONLY = """**** List of CAPTURE Hardware Devices ****
card 1: Zero [RPi Codec Zero], device 0: Raspberry Pi Codec Zero HiFi da7213-hifi-0 [Raspberry Pi Codec Zero HiFi da7213-hifi-0]
  Subdevices: 0/1
"""
MIC_CONTROLS = """Simple mixer control 'Mic',0
  Capabilities: cvolume cvolume-joined cswitch cswitch-joined
  Capture channels: Mono
  Limits: Capture 0 - 100
  Mono: Capture 100 [100%] [-2.00dB] [on]
"""
USB = media.Microphone("plughw:CARD=Microphone,DEV=0", "Microphone", "USB Lavalier Microphone", 1, "usb")


class Result:
    def __init__(self, stdout: str = "") -> None:
        self.returncode, self.stdout = 0, stdout


def fake_alsa(monkeypatch: pytest.MonkeyPatch, listing: dict[str, str], commands: list[list[str]] | None = None) -> None:
    def run(command: list[str], **kwargs: Any) -> Result:
        if commands is not None:
            commands.append(command)
        if command[:2] == ["arecord", "-l"]:
            return Result(listing["arecord"])
        if command[-1] == "scontents":
            return Result(MIC_CONTROLS)
        return Result()

    monkeypatch.setattr(media, "run", run)
    monkeypatch.setattr(media, "usb_card", lambda card: card == "Microphone")


def test_usb_microphone_first_by_card_id_and_mono(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_alsa(monkeypatch, {"arecord": BOTH})
    found = media.detect_microphone("auto", 2)
    assert found == USB  # card id, not number; one channel; kind usb
    fake_alsa(monkeypatch, {"arecord": HAT_ONLY})
    hat = media.detect_microphone("auto", 2)
    assert hat == media.Microphone("plughw:CARD=Zero,DEV=0", "Zero", "DA7212 audio HAT", 2, "hat")
    # An explicit device in node.conf is used as written.
    fixed = media.detect_microphone("alsa:plughw:CARD=Zero,DEV=0", 2)
    assert fixed is not None and fixed.card == "Zero" and fixed.kind == "hat"


def test_usb_gain_sets_its_own_control_and_switches_capture_on(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    fake_alsa(monkeypatch, {"arecord": BOTH}, commands)
    assert media.capture_control("Microphone") == "Mic"
    media.apply_mixer(USB, media.MicrophoneSettings(audio_gain_percent=21), None)
    assert commands[-1] == ["amixer", "-q", "-c", "Microphone", "sset", "Mic", f"{media.USB_DEFAULT_GAIN}%", "cap"]
    commands.clear()
    hat = media.Microphone("plughw:CARD=Zero,DEV=0", "Zero", "DA7212 audio HAT", 2, "hat")
    media.apply_mixer(hat, media.MicrophoneSettings(audio_gain_percent=21, usb_gain_percent=70), None)
    assert commands == [["amixer", "-q", "-c", "Zero", "sset", "Mixin PGA", "21%"]]  # the HAT keeps its own gain


def test_usb_gain_is_kept_where_an_old_node_does_not_look(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"microphone": {"audio_channel": "right", "audio_gain_percent": 21}}))
    state = NodeState(path)  # a state file written by node 1.0.0
    assert state.microphone == media.MicrophoneSettings("right", 21, None)
    state.microphone = state.microphone.updated({"usb_gain_percent": 70})
    state.save()
    saved = json.loads(path.read_text())
    # Node 1.0.0 (the way back) refuses unknown keys inside "microphone".
    assert saved["microphone"] == {"audio_channel": "right", "audio_gain_percent": 21}
    assert saved["usb_gain_percent"] == 70
    assert NodeState(path).microphone == media.MicrophoneSettings("right", 21, 70)


def test_plugging_and_pulling_the_usb_microphone(
    node: tuple[Agent, str], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    agent, base = node
    restarts: list[str] = []
    monkeypatch.setattr(agent.stream, "restart", lambda which="all": restarts.append(which))
    agent.microphone = media.Microphone("plughw:CARD=Zero,DEV=0", "Zero", "DA7212 audio HAT", 2, "hat")
    listing = {"arecord": BOTH}
    fake_alsa(monkeypatch, listing)
    caplog.set_level(logging.INFO, logger="falcon-node")
    agent.check_microphone()
    assert agent.microphone.kind == "hat" and not restarts  # one sighting is not enough
    agent.check_microphone()
    assert agent.microphone == USB and restarts == ["microphone"]
    assert "Microphone changed: DA7212 audio HAT -> USB Lavalier Microphone" in caplog.text
    status, body = call(base, "GET", "/api/v1/status")
    assert status == 200 and body["components"]["microphone"]["description"] == "USB Lavalier Microphone"
    assert body["components"]["microphone"]["kind"] == "usb"
    assert body["microphone_settings"]["audio_gain_percent"] == media.USB_DEFAULT_GAIN
    listing["arecord"] = HAT_ONLY  # pulled out
    agent.check_microphone()
    agent.check_microphone()
    assert agent.microphone.kind == "hat" and restarts == ["microphone", "microphone"]
    assert caplog.text.count("Microphone changed") == 2


def test_a_flapping_plug_changes_nothing(node: tuple[Agent, str], monkeypatch: pytest.MonkeyPatch) -> None:
    agent, _ = node
    restarts: list[str] = []
    monkeypatch.setattr(agent.stream, "restart", lambda which="all": restarts.append(which))
    agent.microphone = media.Microphone("plughw:CARD=Zero,DEV=0", "Zero", "DA7212 audio HAT", 2, "hat")
    listing = {"arecord": BOTH}
    fake_alsa(monkeypatch, listing)
    for text in (BOTH, HAT_ONLY, BOTH, HAT_ONLY):
        listing["arecord"] = text
        agent.check_microphone()
    assert agent.microphone.kind == "hat" and not restarts


def test_an_empty_or_failed_listing_never_takes_the_microphone_away(
    node: tuple[Agent, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent, _ = node
    restarts: list[str] = []
    monkeypatch.setattr(agent.stream, "restart", lambda which="all": restarts.append(which))
    agent.microphone = USB
    listing = {"arecord": ""}  # arecord printed nothing (timed out, busy)
    fake_alsa(monkeypatch, listing)
    for _ in range(4):
        agent.check_microphone()
    assert agent.microphone == USB and not restarts
    monkeypatch.setattr(media, "run", lambda command, **kwargs: None)  # arecord could not run at all
    for _ in range(4):
        agent.check_microphone()
    assert agent.microphone == USB and not restarts


def test_the_usb_microphone_command_with_his_settings() -> None:
    # state.json on rig 2: audio_channel "right", gain 21 (the HAT's).
    command = media.build_microphone_pipeline(
        USB, media.MicrophoneSettings("right", 21, None), "rtsp://127.0.0.1:8554/falcon-audio",
    )
    assert command == [[
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostats", "-nostdin",
        "-thread_queue_size", "8192", "-f", "alsa", "-channels", "1",
        "-sample_rate", "48000", "-i", "plughw:CARD=Microphone,DEV=0",
        "-map", "0:a:0", "-af", "anull", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "1",
        "-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:8554/falcon-audio",
    ]]  # one channel in, no pan filter (the "right" choice is for the HAT), the same AAC out
    hat = media.Microphone("plughw:CARD=Zero,DEV=0", "Zero", "DA7212 audio HAT", 2, "hat")
    hat_command = media.build_microphone_pipeline(hat, media.MicrophoneSettings("right", 21, None), "rtsp://x")[0]
    assert hat_command[hat_command.index("-channels") + 1] == "2" and "pan=mono|c0=c1" in hat_command


def test_falcon_gain_slider_sets_the_microphone_in_use(node: tuple[Agent, str], monkeypatch: pytest.MonkeyPatch) -> None:
    agent, base = node
    commands: list[list[str]] = []
    fake_alsa(monkeypatch, {"arecord": BOTH}, commands)
    monkeypatch.setattr(agent.stream, "restart", lambda which="all": None)
    agent.state.microphone = media.MicrophoneSettings("right", 21, None)
    agent.microphone = USB
    status, _ = call(base, "PUT", "/api/v1/microphone", {"audio_gain_percent": 70})
    assert status == 200
    assert agent.state.microphone == media.MicrophoneSettings("right", 21, 70)  # the HAT's 21 is kept
    assert commands[-1] == ["amixer", "-q", "-c", "Microphone", "sset", "Mic", "70%", "cap"]


def test_a_node_without_auto_never_rescans(node: tuple[Agent, str], monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    agent, _ = node
    agent.config = replace(agent.config, microphone="alsa:plughw:CARD=Zero,DEV=0")
    called: list[bool] = []
    monkeypatch.setattr(media, "detect_microphone", lambda *a, **k: called.append(True))
    agent.check_microphone()
    assert not called
