# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""Opt-in startup and supervised observation using the private saved camera profile."""

import threading
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.config import Settings
from app.nodes.client import NodeError
from app.schemas_live import LiveStart
from app.services.configuration import load_analysis_settings
from app.services.live import LiveService
from app.storage.cameras import CameraStore
from app.taxonomy.cache import atomic_json

SOURCE_PATTERN = r"^(camera|node:[A-Za-z0-9][A-Za-z0-9_.:-]{0,99})$"
LAST_SOURCE = "last-source.json"  # in data/state: the field source that last started observing


class AppliancePreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    auto_observe: bool = False
    # "camera" (the saved IP camera) or "node:<node id>" (a paired FALCON sensor node).
    # Since 12 Dec 2026 no longer offered: the automatic start uses the source that last
    # started observing. Kept as the fallback when none is recorded; left out of a change,
    # the stored value stays as it is.
    source: str | None = Field(default=None, pattern=SOURCE_PATTERN)


class LastSource(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source: str = Field(pattern=SOURCE_PATTERN)


class ApplianceStatus(BaseModel):
    auto_observe: bool
    camera_saved: bool
    state: str
    message: str
    # The source the next automatic start uses, and the name Live shows for it.
    source: str = "camera"
    source_name: str | None = None
    # True when that source is the one that last started observing (data/state/last-source.json);
    # False when none is recorded yet and the stored preference stands in.
    last_used: bool = False


class ApplianceService:
    def __init__(
        self, settings: Settings, cameras: CameraStore, live: LiveService,
        *, connect_timeout: float = 30, retry_delay: float = 5,
        retry_max_delay: float = 900, stable_seconds: float = 60,
        stall_seconds: float = 180, nodes: Any = None,
    ):
        self.settings, self.cameras, self.live, self.nodes = settings, cameras, live, nodes
        self.path = settings.data_dir / "private" / "appliance.json"
        self.last_path = settings.data_dir / "state" / LAST_SOURCE
        self.connect_timeout, self.retry_delay = connect_timeout, retry_delay
        # An unattended box keeps trying a camera or node that is not there yet (after a
        # power cut the router and camera may come up long after FALCON), waiting longer
        # each time, up to 15 minutes. A rejected password is the exception: it stops.
        self.retry_max_delay, self.stable_seconds = retry_max_delay, stable_seconds
        self.stall_seconds = stall_seconds
        self._mutex = threading.RLock()
        self._cancel = threading.Event()
        self._preserve_live_on_cancel = False
        self._worker: threading.Thread | None = None
        self._owned_session: str | None = None
        self._observing_session: str | None = None
        self._enabled = False
        self._stored = "camera"  # the stored preference: the fallback when no source is recorded
        self._source = "camera"  # the source the automatic start uses
        self._state = "disabled"
        self._message = "Automatic observation is off."
        if self.path.exists():
            try:
                preferences = AppliancePreferences.model_validate_json(self.path.read_text())
                self._enabled = preferences.auto_observe
                self._stored = preferences.source or "camera"
            except (OSError, ValueError):
                self._message = "Automatic observation settings could not be read; startup is disabled."
        self._source = self._choose()
        if self._enabled:
            self._state = "scheduled"
            self._message = f"{self._source_label()} will start when FALCON next starts."

    # The source that last started observing: recorded by every start of a field source
    # (Start on Live, a node's Observe live, the automatic start); never media tests or uploads.
    def last_source(self) -> str | None:
        try:
            return LastSource.model_validate_json(self.last_path.read_text()).source
        except (OSError, ValueError):
            return None

    def remember(self, source: str) -> None:
        """Record the field source that just started observing (no secret: "camera" or
        "node:<id>"). Written atomically; a failure never stops the observation."""
        try:
            LastSource(source=source)
            atomic_json(self.last_path, {"source": source})
        except (OSError, ValueError):
            return
        with self._mutex:
            if self._state in {"disabled", "scheduled"}:
                self._source = self._choose()
                if self._state == "scheduled":
                    self._message = f"{self._source_label()} will start when FALCON next starts."

    def _exists(self, source: str) -> bool:
        if source.startswith("node:"):
            if self.nodes is None:
                return False
            try:
                self.nodes.store.get(source.split(":", 1)[1])
                return True
            except KeyError:
                return False
        return bool(self.cameras.public().saved)

    def _choose(self) -> str:
        """The recorded last source while it still exists (node still paired, camera still
        saved); otherwise the stored preference, as before 12 Dec 2026."""
        last = self.last_source()
        return last if last is not None and self._exists(last) else self._stored

    def _node_id(self) -> str | None:
        return self._source.split(":", 1)[1] if self._source.startswith("node:") else None

    def _source_name(self, source: str | None = None) -> str | None:
        """The name Live shows for the source (LivePage liveSources); by default the
        source this service holds."""
        source = self._source if source is None else source
        node_id = source.split(":", 1)[1] if source.startswith("node:") else None
        profile = self.cameras.public()
        if node_id is None:
            return profile.name if profile.saved else None
        try:
            node = self.nodes.store.get(node_id) if self.nodes is not None else None
        except KeyError:
            return None
        if node is None:
            return None
        if getattr(node, "video_source", "node") == "ip" and profile.saved:
            return f"{node.name} · {profile.name} + node sound"
        return str(node.name)

    def _source_label(self) -> str:
        if self._node_id() is None:
            return "The saved camera"
        name = self._source_name()
        return f"Sensor node {name}" if name else "The selected sensor node"

    def _request(self) -> LiveStart:
        config = load_analysis_settings(self.settings)
        node_id = self._node_id()
        if node_id is not None:
            if self.nodes is None:
                raise KeyError(node_id)
            status = self.nodes.ensure_streaming(node_id)
            self.nodes.observing = node_id
            request: LiveStart = self.nodes.live_request(node_id, config, status)
            return request
        profile = self.cameras.public()
        if not profile.saved:
            raise KeyError("camera")
        request = LiveStart(
            name=profile.name, url=SecretStr(profile.url),
            username=SecretStr(profile.username) if profile.username else None,
            config=config.model_copy(update={
                "audio_enabled": profile.audio_enabled, "roi": profile.area, "detector_size": profile.detector_size,
            }),
            use_saved_credentials=True, save_profile=False,
        )
        return self.cameras.resolve(request)

    def status(self) -> ApplianceStatus:
        with self._mutex:
            if self._state == "observing":
                current = self.live.state()
                if current.session_id != self._observing_session:
                    self._state, self._message = "suspended", "A different camera session took over."
                elif current.status in {"failed", "stopped", "idle"} and not (
                    self._worker and self._worker.is_alive()
                ):
                    self._state, self._message = "failed", "The automatic camera session stopped. Check Sources before starting it again."
            # What the NEXT start would use, even while a running automatic observation
            # still holds the source it started with (self._source stays as it is).
            last = self.last_source()
            following = last if last is not None and self._exists(last) else self._stored
            return ApplianceStatus(
                auto_observe=self._enabled,
                camera_saved=self.cameras.public().saved,
                state=self._state,
                message=self._message,
                source=following,
                source_name=self._source_name(following),
                last_used=following == last,
            )

    def configure(self, preferences: AppliancePreferences) -> ApplianceStatus:
        # Left out (the System card since 12 Dec 2026), the stored source stays as it is.
        stored = preferences.source or self._stored
        if preferences.source is not None and preferences.source.startswith("node:"):
            if not self._exists(preferences.source):
                raise ValueError("Pair this sensor node before choosing it for automatic observation.")
        last = self.last_source()
        chosen = last if last is not None and self._exists(last) else stored
        if preferences.auto_observe and not self._exists(chosen):
            raise ValueError(
                "Save a camera profile before enabling automatic observation." if chosen == "camera"
                else "Pair this sensor node before choosing it for automatic observation."
            )
        with self._mutex:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.path.parent.chmod(0o700)
            atomic_json(self.path, {"auto_observe": preferences.auto_observe, "source": stored})
            self.path.chmod(0o600)
            self._enabled, self._stored, self._source = preferences.auto_observe, stored, chosen
            if not self._enabled:
                self._preserve_live_on_cancel = True
                self._cancel.set()
                self._state = "disabled"
                self._message = "Automatic observation is off. Any current observation can be stopped in Sources."
            elif self._cancel.is_set() or not self._worker or not self._worker.is_alive():
                self._state = "scheduled"
                self._message = f"{self._source_label()} will start when FALCON next starts."
        return self.status()

    def startup(self) -> None:
        with self._mutex:
            if not self._enabled or (self._worker and self._worker.is_alive()):
                return
            self._source = self._choose()
            self._cancel = threading.Event()
            self._preserve_live_on_cancel = False
            self._state = "starting"
            self._message = "Preparing the saved camera for automatic observation."
            self._worker = threading.Thread(
                target=self._observe, daemon=True, name="falcon-auto-observe"
            )
            self._worker.start()

    def suspend(self, wait: bool = False) -> None:
        """Explicit user actions take priority for the remainder of this startup."""
        with self._mutex:
            self._preserve_live_on_cancel = False
            self._cancel.set()
            if self._enabled:
                self._state = "suspended"
                self._message = "Automatic observation is suspended until the next FALCON start."
        worker = self._worker
        if wait and worker and worker is not threading.current_thread():
            worker.join(timeout=20)

    def shutdown(self) -> None:
        self.suspend()
        worker = self._worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout=5)

    def _state_change(self, state: str, message: str) -> None:
        with self._mutex:
            if not self._cancel.is_set():
                self._state, self._message = state, message

    def _stop_owned_attempt(self, preserve_live: bool = False) -> None:
        # Never stop a manual session that replaced this startup attempt.
        session = self._owned_session
        self._owned_session = None
        if session:
            current = self.live.state()
            established = self._observing_session == session
            if current.session_id == session and not (
                preserve_live and (current.status == "live" or established)
            ):
                self.live.stop(wait=True)
        self._observing_session = None

    def _stuck_seconds(self) -> float:
        stuck = getattr(self.live, "stuck_for", None)
        return float(stuck()) if callable(stuck) else 0.0

    def _retry_seconds(self, failures: int) -> float:
        # A stream that briefly connects then crashes must not reset the delay.
        # Clamp even programmatic overrides so recovery never busy-spins.
        maximum = max(0.01, self.retry_max_delay)
        return min(maximum, max(0.01, self.retry_delay) * 2 ** min(max(failures - 1, 0), 16))

    def _observe(self) -> None:
        ever_connected = False
        failures = 0
        try:
            while not self._cancel.is_set():
                if self.live.analyzer.lock.locked() or self.live.state().status in {
                    "connecting", "live", "reconnecting", "stopping",
                }:
                    self._state_change(
                        "suspended", "The analysis engine is in use. Automatic startup was skipped."
                    )
                    return
                try:
                    request = self._request()
                except KeyError:
                    self._state_change(
                        "failed", "The saved camera profile is unavailable." if self._node_id() is None
                        else "The selected sensor node is no longer paired."
                    )
                    return
                except NodeError as exc:
                    # A node that is still booting or out of range: retry like a camera outage.
                    failures += 1
                    delay = self._retry_seconds(failures)
                    self._state_change("waiting", f"Waiting for the sensor node ({exc}). Retrying in {delay:g} seconds.")
                    self._cancel.wait(delay)
                    continue
                except Exception:
                    self._state_change(
                        "failed", "The saved camera or analysis settings could not be loaded. Check them in System and Sensors."
                    )
                    return
                self._state_change(
                    "starting", "Reconnecting the saved camera after an analysis failure."
                    if ever_connected else f"Connecting the saved camera (attempt {failures + 1})."
                )
                if self._cancel.is_set():
                    return
                try:
                    started = self.live.start(request)
                except RuntimeError:
                    if self._stuck_seconds() > 0:
                        self._state_change(
                            "failed", "A stalled analysis did not stop. Restart FALCON; the boot service restarts it automatically."
                        )
                    else:
                        self._state_change(
                            "suspended", "The analysis engine is in use. Automatic startup was skipped."
                        )
                    return
                except Exception:
                    self._state_change(
                        "failed", "Automatic observation could not start. Check the camera and species library."
                    )
                    return
                self._owned_session = started.session_id
                self.remember(self._source)
                deadline = time.monotonic() + self.connect_timeout
                waiting = False
                authentication_failed = False
                stable_since: float | None = None
                while not self._cancel.is_set():
                    state = self.live.state()
                    if state.session_id != self._owned_session:
                        self._owned_session = None
                        self._state_change("suspended", "A different camera session took over.")
                        return
                    if state.status == "live":
                        ever_connected = True
                        self._observing_session = self._owned_session
                        self._state_change("observing", "Automatic observation is running.")
                        if stable_since is None:
                            stable_since = time.monotonic()
                        elif time.monotonic() - stable_since >= self.stable_seconds:
                            failures = 0
                    else:
                        stable_since = None
                    if state.status == "failed":
                        authentication_failed = "authentication failed" in (state.error or "").casefold()
                        break
                    if self._stuck_seconds() >= self.stall_seconds:
                        self._state_change(
                            "waiting", "Analysis stopped making progress. Restarting the camera session."
                        )
                        break
                    if state.status in {"stopping", "stopped", "idle"}:
                        # A stop is a control action, not a recoverable crash.
                        self._state_change("suspended", "The automatic camera session was stopped.")
                        return
                    if state.status == "reconnecting" and self._observing_session:
                        self._state_change(
                            "waiting", "Camera connection interrupted. The current session is reconnecting."
                        )
                    elif state.status != "live" and not waiting and time.monotonic() >= deadline:
                        waiting = True
                        self._state_change(
                            "waiting", "Waiting for the saved camera. Connection retries continue automatically."
                        )
                    self._cancel.wait(0.25)
                if self._cancel.is_set():
                    return
                self._stop_owned_attempt()
                if authentication_failed:
                    # Never try a rejected password again on its own: repeated wrong logins
                    # can lock the camera's account.
                    self._state_change(
                        "failed", "Camera authentication failed. Check the saved local account in Sources, "
                        "then start observing."
                    )
                    return
                failures += 1
                delay = self._retry_seconds(failures)
                self._state_change(
                    "waiting", f"Camera analysis stopped. Automatic recovery will retry in {delay:g} seconds."
                )
                self._cancel.wait(delay)
        except Exception:
            # Native camera errors can contain credentials. Expose no exception text.
            self._state_change("failed", "Automatic observation stopped. Check the saved camera.")
        finally:
            self._stop_owned_attempt(preserve_live=self._preserve_live_on_cancel)
