""" "Hey Jarvis": the switch, the sound and the hands-free question.

Only for the local model. Nothing heard is written to disk or to the audit log.
"""

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from app.api.chat import reply_to
from app.api.voice import transcribe_audio
from app.security import ApiError, SessionDep
from app.voice.wake import IDLE_SECONDS, MAX_STEPS, STEP_BYTES, HandsFree, NotListening

router = APIRouter(prefix="/api/wake")

LOCAL_ONLY = '"Hey Jarvis" works only with the local model. Set LLM_PROVIDER=ollama in .env.'


def _off() -> ApiError:
    return ApiError(409, "not_listening", '"Hey Jarvis" is off, or on in another tab.')


async def _problem(request: Request) -> tuple[int, str, str] | None:
    """Why it can't be turned on: (HTTP status, code, message)."""
    state = request.app.state
    if not state.router.provider.is_local:
        return 403, "local_only", LOCAL_ONLY
    problem = state.transcriber.problem() or await asyncio.to_thread(state.hands_free.problem)
    return (503, problem.code, problem.message) if problem else None


@router.get("/status")
async def status(request: Request, session: SessionDep) -> dict[str, Any]:
    problem = await _problem(request)
    return {"ready": problem is None, "problem": problem[2] if problem else None}


@router.post("/on")
async def turn_on(request: Request, session: SessionDep) -> dict[str, int]:
    state = request.app.state
    if problem := await _problem(request):
        state.audit.record("hands_free", "refused", session=session.label, error_code=problem[1])
        raise ApiError(*problem)
    try:
        run = await state.hands_free.turn_on(session.id)
    except Exception as err:
        code = getattr(err, "code", "wake_failed")
        state.audit.record("hands_free", "error", session=session.label, error_code=code)
        raise ApiError(503, code, 'Couldn\'t start "Hey Jarvis".') from err
    state.audit.record("hands_free", "ok", session=session.label, detail="on")
    return {"run": run}


@router.post("/off")
async def turn_off(request: Request, session: SessionDep, run: int) -> dict[str, str]:
    if await request.app.state.hands_free.turn_off(session.id, run):
        request.app.state.audit.record("hands_free", "ok", session=session.label, detail="off")
    return {"status": "ok"}


@router.post("/audio")
async def audio(request: Request, session: SessionDep, run: int) -> dict[str, str]:
    state = request.app.state
    if not state.hands_free.is_on(session.id, run):
        raise _off()
    pcm = bytearray()
    async for block in request.stream():
        pcm += block
        if len(pcm) > MAX_STEPS * STEP_BYTES:
            raise ApiError(413, "audio_too_long", "Too much sound at once.")
    if not pcm or len(pcm) % STEP_BYTES:
        raise ApiError(422, "invalid_audio", "That sound is damaged.")
    try:
        heard = await state.hands_free.hear(session.id, run, bytes(pcm))
    except NotListening as err:
        raise _off() from err
    if heard == "off":
        state.audit.record("hands_free", "ok", session=session.label, detail="off: not used")
        minutes = IDLE_SECONDS // 60
        message = f'"Hey Jarvis" turned off after {minutes} minutes without use.'
        return {"state": heard, "message": message}
    return {"state": heard}


@router.post("/resume")
async def resume(request: Request, session: SessionDep, run: int) -> dict[str, str]:
    try:
        await request.app.state.hands_free.resume(session.id, run)
    except NotListening as err:
        raise _off() from err
    return {"state": "waiting"}


@router.post("/question")
async def question(request: Request, session: SessionDep, run: int) -> dict[str, Any]:
    """Turn the question that was heard into text. The text also stays here for /answer."""
    hands_free: HandsFree = request.app.state.hands_free
    try:
        sound = hands_free.take_audio(session.id, run)
    except NotListening as err:
        raise _off() from err
    if sound is None:
        raise ApiError(409, "no_question", "There is no question to answer.")
    result = await transcribe_audio(request, session, sound)
    if not hands_free.is_on(session.id, run):
        return {"status": "cancelled"}  # turned off meanwhile
    if result["status"] == "ok":
        hands_free.keep_text(result["text"])
    return result


@router.post("/answer")
async def answer(
    request: Request,
    session: SessionDep,
    run: int,
    web: bool = False,
    search: bool = False,
    groq: bool = False,
) -> dict[str, Any]:
    """`web`, `search` and `groq`: the "Web search", "Hands-free search" and "Groq for search
    answers" switches are on. Groq is used only if a search is really made."""
    try:
        text = request.app.state.hands_free.take_text(session.id, run)
    except NotListening as err:
        raise _off() from err
    if text is None:
        raise ApiError(409, "no_question", "There is no question to answer.")
    return await reply_to(
        request, session, text, hands_free=True, web=web, hands_free_search=search, groq=groq
    )
