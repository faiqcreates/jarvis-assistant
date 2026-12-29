"""Push-to-talk: raw 16 kHz mono 16-bit PCM in, text out.

Audio is held in memory only. Neither audio nor transcripts are written to the audit log.
The text goes back to the page; it reaches a model only through /api/chat, like typed text.
"""

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Request

from app.security import ApiError, SessionDep
from app.session import MAX_MESSAGE_CHARS, Session
from app.voice.base import BYTES_PER_SECOND, MAX_SECONDS, MIN_SECONDS, VoiceError

router = APIRouter(prefix="/api/voice")

MAX_BYTES = MAX_SECONDS * BYTES_PER_SECOND
MIN_BYTES = int(MIN_SECONDS * BYTES_PER_SECOND)

ERROR_STATUS = {"voice_not_installed": 503, "voice_model_missing": 503}


async def read_audio(request: Request) -> bytes:
    """Read the body, giving up as soon as it is too long."""
    audio = bytearray()
    async for chunk in request.stream():
        audio += chunk
        if len(audio) > MAX_BYTES:
            raise ApiError(413, "audio_too_long", f"Keep recordings under {MAX_SECONDS} seconds.")
    if len(audio) % 2:
        raise ApiError(422, "invalid_audio", "That recording is damaged. Try again.")
    if len(audio) < MIN_BYTES:
        raise ApiError(422, "audio_too_short", "Hold the button while you talk.")
    return bytes(audio)


@router.get("/status")
async def status(request: Request, session: SessionDep) -> dict[str, Any]:
    transcriber = request.app.state.transcriber
    problem = transcriber.problem()
    return {
        "ready": problem is None,
        "problem": problem.message if problem else None,
        "model": transcriber.model,
        "max_seconds": MAX_SECONDS,
        # Text headed for a cloud model waits for the user to check it first.
        "auto_send": request.app.state.router.provider.is_local,
    }


@router.post("/transcribe")
async def transcribe(request: Request, session: SessionDep) -> dict[str, Any]:
    return await transcribe_audio(request, session, await read_audio(request))


async def transcribe_audio(request: Request, session: Session, audio: bytes) -> dict[str, Any]:
    state = request.app.state
    if session.busy():  # checked with no await before the task is registered
        raise ApiError(409, "busy", "Still working on the last request. Press Stop to cancel it.")

    started = time.perf_counter()
    task = asyncio.create_task(state.transcriber.transcribe(audio))
    session.task = task

    def record(status: str, error_code: str | None = None) -> None:
        state.audit.record(
            "transcribe",
            status,
            session=session.label,
            provider="local",
            model=state.transcriber.model,
            error_code=error_code,
            latency_ms=int((time.perf_counter() - started) * 1000),
            detail=f"audio_seconds={len(audio) / BYTES_PER_SECOND:.1f}",
        )

    try:
        text = await task
    except asyncio.CancelledError:
        record("cancelled")
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            task.cancel()  # the server itself is stopping this request
            raise
        return {"status": "cancelled"}
    except VoiceError as err:
        record("error", err.code)
        raise ApiError(ERROR_STATUS.get(err.code, 500), err.code, err.message) from err
    finally:
        if session.task is task:
            session.task = None

    text = text.strip()[:MAX_MESSAGE_CHARS]
    if not text:
        record("no_speech")
        return {"status": "no_speech"}
    record("ok")
    return {"status": "ok", "text": text}
