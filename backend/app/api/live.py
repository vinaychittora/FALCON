# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response, StreamingResponse

from app.schemas_live import CameraProfile, CameraProfileWrite, LiveStart, LiveState
from app.services.review_names import resolve_review_names

router = APIRouter(prefix="/api/live", tags=["live camera"])


@router.get("/state", response_model=LiveState)
def state(request: Request) -> LiveState:
    result = request.app.state.live.state()
    result.visual = resolve_review_names(result.visual, request.app.state.taxa)
    result.audio = resolve_review_names(result.audio, request.app.state.taxa)
    return result


@router.post("/start", response_model=LiveState, status_code=202)
async def start(request: Request) -> LiveState:
    # FastAPI's default validation error echoes invalid input, which could contain
    # camera passwords. Return only field names and safe validator messages here.
    try:
        body = LiveStart.model_validate(await request.json())
    except ValidationError as exc:
        messages = [
            f"{'.'.join(str(part) for part in item['loc']) or 'camera'}: {item['msg']}"
            for item in exc.errors(include_input=False, include_context=False)
        ]
        raise HTTPException(422, "; ".join(messages)) from None
    except (ValueError, TypeError):
        raise HTTPException(422, "Enter a valid camera connection request") from None
    await run_in_threadpool(request.app.state.appliance.suspend, wait=True)
    # A camera observed directly is no node's session: without this the node observed
    # before would stay "observed" and its camera self-heal and night mode would act.
    nodes = getattr(request.app.state, "nodes", None)
    previous = nodes.observing if nodes is not None else None
    if nodes is not None:
        nodes.observing = None
    try:
        saved_camera = body.use_saved_credentials
        body = request.app.state.cameras.resolve(body)
        if saved_camera:
            # The saved camera's detection area, as when a node uses it as its picture.
            cameras = request.app.state.cameras
            body = body.model_copy(update={"config": body.config.model_copy(
                update={"roi": cameras.area(), "detector_size": cameras.detector_size()})})
        if body.save_profile:
            request.app.state.cameras.save(
                CameraProfileWrite(
                    name=body.name,
                    url=body.url,
                    username=body.username,
                    password=body.password,
                    audio_enabled=body.config.audio_enabled,
                )
            )
        state = request.app.state.live.start(body)
        if saved_camera or body.save_profile:
            # The saved camera is a field source the automatic start can resume; a camera
            # typed in without saving is not (its password is not kept).
            request.app.state.appliance.remember("camera")
        return state
    except ValueError as exc:
        if nodes is not None:
            nodes.observing = previous
        raise HTTPException(422, str(exc)) from None
    except RuntimeError as exc:
        if nodes is not None:
            nodes.observing = previous
        raise HTTPException(409, str(exc)) from None


@router.post("/stop", response_model=LiveState)
def stop(request: Request) -> LiveState:
    request.app.state.appliance.suspend()
    return request.app.state.live.stop()


class PauseChange(BaseModel):
    paused: bool


@router.put("/pause", response_model=LiveState)
def pause(body: PauseChange, request: Request) -> LiveState:
    """Pause detection for camera work (allowed from a signed-in phone at the camera)."""
    return request.app.state.live.pause(body.paused)


@router.get("/scenery")
def scenery(request: Request) -> dict:
    """Learned scenery spots (the bowl, a stone)."""
    return request.app.state.live.scenery()


@router.post("/scenery/forget")
def forget_scenery(request: Request) -> dict:
    """Forget every learned spot; they are learned again."""
    return request.app.state.live.forget_scenery()


@router.post("/scenery/{spot_id}/forget")
def forget_spot(spot_id: int, request: Request) -> dict:
    """Forget one learned spot by its number."""
    result = request.app.state.live.forget_spot(spot_id)
    if result is None:
        raise HTTPException(404, "No saved spot with that number")
    return result


@router.get("/preview.jpg")
def preview(request: Request) -> Response:
    data = request.app.state.live.jpeg()
    if data is None:
        raise HTTPException(
            503, "Waiting for a live camera frame", headers={"Cache-Control": "no-store"}
        )
    headers = {"Cache-Control": "no-store, max-age=0"}
    if request.app.state.live.person_in_view():
        # Read by the friends' view server, which pauses its picture; this view is unchanged.
        headers["X-Falcon-Person"] = "1"
    return Response(data, media_type="image/jpeg", headers=headers)


@router.get("/audio.pcm")
def listen(request: Request, denoise: bool = True) -> StreamingResponse:
    """Listen live: raw 48 kHz mono signed 16-bit PCM while a live session has sound.

    For hearing the site in the web UI only. The sound is passed through from memory
    and never stored; it stops when the listener disconnects or the session ends.
    `denoise` (default on) lowers the microphone's steady hiss in this copy only.
    """
    stream = request.app.state.live.listen(denoise=denoise)
    if stream is None:
        raise HTTPException(
            409, "Live sound is available while observing a source with a microphone"
        )
    return StreamingResponse(
        stream,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Sample-Rate": "48000",
            "X-Channels": "1",
            "X-Sample-Format": "s16le",
        },
    )


@router.get("/profile", response_model=CameraProfile)
def saved_profile(request: Request) -> CameraProfile:
    return request.app.state.cameras.public()


@router.put("/profile", response_model=CameraProfile)
async def save_profile(request: Request) -> CameraProfile:
    try:
        body = CameraProfileWrite.model_validate(await request.json())
    except ValidationError as exc:
        messages = [
            f"{'.'.join(str(part) for part in item['loc']) or 'camera'}: {item['msg']}"
            for item in exc.errors(include_input=False, include_context=False)
        ]
        raise HTTPException(422, "; ".join(messages)) from None
    except (ValueError, TypeError):
        raise HTTPException(422, "Enter a valid camera profile") from None
    try:
        return request.app.state.cameras.save(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.delete("/profile", response_model=CameraProfile)
def forget_profile(request: Request) -> CameraProfile:
    request.app.state.cameras.delete()
    return request.app.state.cameras.public()
