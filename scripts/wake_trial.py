"""Trial of the "Hey Jarvis" wake word. A separate page that uses the same
name detection as JARVIS.

  .venv\\Scripts\\python scripts\\wake_trial.py download   get the three model files (3.7 MB)
  .venv\\Scripts\\python scripts\\wake_trial.py            open the test page
  .venv\\Scripts\\python scripts\\wake_trial.py speed      does listening slow the laptop?

The models are from openWakeWord (https://github.com/dscripka/openWakeWord) by David Scripka,
licensed CC BY-NC-SA 4.0: non-commercial use only. They stay in the data folder, outside Git.

The microphone is off until a test is started on the page. Sound stays on this computer and in
memory. Only results (times, scores, counts) are saved, in data/wake-trial/results.jsonl.
"""

import argparse
import asyncio
import json
import secrets
import statistics
import sys
import threading
import time
import webbrowser
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import PROJECT_ROOT, Settings
from app.security import AccessPolicy, ApiError, error_response, install_security
from app.voice.wake import (
    MAX_STEPS,
    STEP,
    STEP_BYTES,
    STEPS_PER_SECOND,
    Detector,
    WakeModel,
    Wakes,
    check_files,
    download_command,
    loudness,
    model_folder,
)

HOST = "127.0.0.1"  # fixed: never listen on other network interfaces
PORT = 8766  # JARVIS uses 8765
COOKIE = "jarvis_trial"  # its own name, so a running JARVIS stays logged in
SCRIPTS = Path(__file__).parent

# Goals agreed before the trial.
TRIES = 10  # in each of the two voice tests
MIN_CLOSE = 9
MIN_TOTAL = 18
MAX_MISTAKES = 1
MISTAKE_SECONDS = 2 * 60 * 60
MAX_SLOWDOWN = 1.10
MIN_SOUND = 0.25  # a mistake test in a silent room proves nothing
SOUND_RMS = 100  # of 32768

TestName = Literal["close", "far", "mistakes"]


def is_sound(pcm: bytes) -> bool:
    return loudness(pcm) > SOUND_RMS


# --- The tests. Time is counted in sound received, so sleep or a frozen page adds nothing. ---


class VoiceTest:
    """Asks for "Hey Jarvis" ten times and notes which ones were heard."""

    SAY = 50  # 4 seconds to say it
    EVERY = 75  # then 2 seconds of rest, which still count for this try

    def __init__(self, name: TestName) -> None:
        self.name = name
        self.lead = int((12 if name == "far" else 4) * STEPS_PER_SECOND)  # time to walk away
        self.step = 0
        self.wakes = Wakes()
        self.best = [0.0] * TRIES
        self.heard = [False] * TRIES

    @property
    def done(self) -> bool:
        return self.step >= self.lead + TRIES * self.EVERY

    def feed(self, score: float, sound: bool) -> None:
        number = (self.step - self.lead) // self.EVERY
        self.step += 1
        woke = self.wakes.feed(score)
        if 0 <= number < TRIES:
            self.best[number] = max(self.best[number], score)
            self.heard[number] = self.heard[number] or woke

    def view(self) -> dict[str, Any]:
        since = self.step - self.lead
        if self.done:
            prompt = "Finished"
        elif since < 0:
            prompt = f"Get ready: {int(-since / STEPS_PER_SECOND) + 1}"
        else:
            prompt = 'Say "Hey Jarvis"' if since % self.EVERY < self.SAY else "Wait…"
        tried = min(TRIES, max(0, -(-since // self.EVERY)))
        return {"prompt": prompt, "note": f"Try {tried} of {TRIES}. Heard: {sum(self.heard)}"}

    def result(self) -> dict[str, Any]:
        return {
            "heard": sum(self.heard),
            "tries": TRIES,
            "scores": [round(b, 2) for b in self.best],
        }


class MistakeTest:
    """Listens to other speech for two hours and notes every wrong wake."""

    name: TestName = "mistakes"

    def __init__(self) -> None:
        self.step = 0
        self.with_sound = 0
        self.wakes = Wakes()
        self.mistakes: list[dict[str, float]] = []

    @property
    def done(self) -> bool:
        return self.step >= MISTAKE_SECONDS * STEPS_PER_SECOND

    @property
    def sound_share(self) -> float:
        return self.with_sound / self.step if self.step else 0.0

    def feed(self, score: float, sound: bool) -> None:
        self.step += 1
        self.with_sound += sound
        if self.wakes.feed(score):
            minute = round(self.step / STEPS_PER_SECOND / 60, 1)
            self.mistakes.append({"minute": minute, "score": round(score, 2)})

    def view(self) -> dict[str, Any]:
        left = max(0, round(MISTAKE_SECONDS - self.step / STEPS_PER_SECOND))
        clock = f"{left // 3600}:{left // 60 % 60:02}:{left % 60:02}"
        note = f"Mistakes: {len(self.mistakes)}. Sound heard {self.sound_share:.0%} of the time."
        if self.step > 60 * STEPS_PER_SECOND and self.sound_share < MIN_SOUND:
            note += " Too quiet: turn the speech up or move it closer."
        return {"prompt": "Finished" if self.done else f"{clock} left", "note": note}

    def result(self) -> dict[str, Any]:
        return {
            "mistakes": self.mistakes,
            "minutes": round(self.step / STEPS_PER_SECOND / 60, 1),
            "sound_share": round(self.sound_share, 2),
        }


def summary(results: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Newest finished run of each test against the goals."""
    last = {r["test"]: r for r in results if r["finished"]}
    lines = []

    def add(name: str, value: str, passed: bool | None) -> None:
        outcome = {True: "Passed", False: "Failed", None: "Not done"}[passed]
        lines.append({"check": name, "value": value, "outcome": outcome})

    close, far, mistakes, speed = (last.get(n) for n in ("close", "far", "mistakes", "speed"))
    goal = f"at least {MIN_CLOSE} of {TRIES}"
    if close:
        add(f"Close voice ({goal})", f"{close['heard']}", close["heard"] >= MIN_CLOSE)
    else:
        add(f"Close voice ({goal})", "", None)
    goal = f"at least {MIN_TOTAL} of {2 * TRIES}"
    if close and far:
        total = close["heard"] + far["heard"]
        add(f"Close and far together ({goal})", f"{total}", total >= MIN_TOTAL)
    else:
        add(f"Close and far together ({goal})", f"far: {far['heard']}" if far else "", None)
    goal = f"no more than {MAX_MISTAKES} in 2 hours"
    if not mistakes:
        add(f"Wakes by mistake ({goal})", "", None)
    elif mistakes["sound_share"] < MIN_SOUND and len(mistakes["mistakes"]) <= MAX_MISTAKES:
        add(f"Wakes by mistake ({goal})", "too quiet to count, repeat it", None)
    else:
        count = len(mistakes["mistakes"])
        add(f"Wakes by mistake ({goal})", f"{count}", count <= MAX_MISTAKES)
    if speed:
        change = f"{(speed['ratio'] - 1) * 100:+.0f}%"
        add("Slower speech to text (no more than 10%)", change, speed["ratio"] <= MAX_SLOWDOWN)
    else:
        add("Slower speech to text (no more than 10%)", "", None)
    return lines


class Results:
    def __init__(self, path: Path) -> None:
        self.path = path

    def add(self, test: str, finished: bool, values: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        line = {"time": now, "test": test, "finished": finished, **values}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def all(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x]


# --- The local page ------------------------------------------------------------------------


class NoAudit:
    """The shared security code reports refused requests. The trial keeps no audit log."""

    def record(self, *args: object, **kwargs: object) -> None:
        return None


class Start(BaseModel):
    test: TestName


def create_app(detector: Detector, folder: Path, *, token: str, port: int = PORT) -> FastAPI:
    app = FastAPI(title="Trial", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.policy = policy = AccessPolicy(token, port)
    app.state.audit = NoAudit()
    app.state.test = None  # listening is off until a test is started
    app.state.run = 0  # goes up on every start, so sound from an older test is refused
    results = Results(folder / "results.jsonl")
    lock = asyncio.Lock()
    install_security(app)

    def login(request: Request) -> None:
        if not policy.token_ok(request.cookies.get(COOKIE)):
            raise ApiError(401, "unauthorized", "Open the trial using the link in the terminal.")

    def finish(finished: bool) -> None:
        test = app.state.test
        app.state.test = None
        detector.reset()  # forget the last seconds of sound
        if test is not None:
            results.add(test.name, finished, test.result())

    @app.exception_handler(ApiError)
    async def api_error(request: Request, err: ApiError) -> JSONResponse:
        return error_response(err)

    @app.get("/")
    async def index(request: Request, t: str | None = None) -> Response:
        if t is not None and policy.token_ok(t):
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(COOKIE, t, httponly=True, samesite="strict", path="/")
            return response
        if t is not None or not policy.token_ok(request.cookies.get(COOKIE)):
            return HTMLResponse("Open the trial using the link in the terminal.", status_code=401)
        return FileResponse(SCRIPTS / "wake_trial.html")

    @app.get("/wake_trial.js")
    async def script() -> FileResponse:
        return FileResponse(SCRIPTS / "wake_trial.js")

    @app.get("/api/results", dependencies=[Depends(login)])
    async def show() -> dict[str, Any]:
        return {"summary": summary(results.all())}

    @app.post("/api/start", dependencies=[Depends(login)])
    async def start(body: Start) -> dict[str, Any]:
        async with lock:
            finish(False)
            app.state.run += 1
            app.state.test = MistakeTest() if body.test == "mistakes" else VoiceTest(body.test)
            return {"run": app.state.run, **app.state.test.view()}

    @app.post("/api/stop", dependencies=[Depends(login)])
    async def stop() -> dict[str, Any]:
        async with lock:
            finish(False)
        return {"status": "stopped"}

    @app.post("/api/audio", dependencies=[Depends(login)])
    async def audio(request: Request, run: int) -> dict[str, Any]:
        pcm = bytearray()
        async for block in request.stream():
            pcm += block
            if len(pcm) > MAX_STEPS * STEP_BYTES:
                raise ApiError(413, "too_long", "Too much sound at once.")
        if not pcm or len(pcm) % STEP_BYTES:
            raise ApiError(422, "invalid_audio", "That sound is damaged.")
        async with lock:
            test = app.state.test
            if test is None or run != app.state.run:
                raise ApiError(409, "not_listening", "Listening is off.")
            for i in range(0, len(pcm), STEP_BYTES):
                if test.done:
                    break
                step = bytes(pcm[i : i + STEP_BYTES])
                test.feed(await asyncio.to_thread(detector.score, step), is_sound(step))
            done, view = test.done, test.view()
            if done:
                finish(True)
        return {"done": done, **view}

    app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "frontend"), name="static")
    return app


# --- Commands ------------------------------------------------------------------------------


def measure_speed(folder: Path, settings: Settings) -> None:
    """Speech to text with and without the wake word running at its normal pace."""
    import tempfile

    from measure_stt import SENTENCES, speak

    from app.voice.whisper import WhisperTranscriber

    with tempfile.TemporaryDirectory() as tmp:
        clip = speak(SENTENCES["medium"], Path(tmp) / "clip.wav")
    engine = WhisperTranscriber(settings.jarvis_data_dir, settings.stt_model, settings.stt_threads)
    if (problem := engine.problem()) is not None:
        raise SystemExit(problem.message)
    engine.load()
    model = WakeModel(folder)
    steps = [clip[i : i + STEP_BYTES] for i in range(0, len(clip) - STEP_BYTES, STEP_BYTES)]
    costs: list[float] = []

    def listen(stop: threading.Event) -> None:
        due = time.perf_counter()
        i = 0
        while not stop.wait(max(0.0, due - time.perf_counter())):
            began = time.perf_counter()
            model.score(steps[i % len(steps)])
            costs.append(time.perf_counter() - began)
            due += STEP / 16_000
            i += 1

    async def timed(listening: bool) -> float:
        stop = threading.Event()
        thread = threading.Thread(target=listen, args=(stop,))
        if listening:
            thread.start()
        began = time.perf_counter()
        await engine.transcribe(clip)
        took = time.perf_counter() - began
        stop.set()
        if listening:
            thread.join()
        return took

    async def compare() -> tuple[list[float], list[float]]:
        await engine.transcribe(clip)  # warm-up, not counted
        off, on = [], []
        for i in range(6):  # taking turns, and swapping who goes first, evens out other load
            for listening in (False, True) if i % 2 == 0 else (True, False):
                (on if listening else off).append(await timed(listening))
        return off, on

    off, on = asyncio.run(compare())
    engine.close()
    ratio = statistics.median(on) / statistics.median(off)
    step_ms = statistics.median(costs) * 1000
    print("Listening off:", ", ".join(f"{t:.2f}" for t in off), "s")
    print("Listening on: ", ", ".join(f"{t:.2f}" for t in on), "s")
    print(f"Speech to text with listening on: {(ratio - 1) * 100:+.0f}% (goal: no more than +10%)")
    print(f"Work for each 80 ms of sound: {step_ms:.1f} ms")
    values = {
        "ratio": round(ratio, 3),
        "off": round(statistics.median(off), 2),
        "on": round(statistics.median(on), 2),
        "step_ms": round(step_ms, 1),
    }
    Results(folder / "results.jsonl").add("speed", True, values)


def serve(folder: Path) -> None:
    token = secrets.token_urlsafe(32)
    app = create_app(WakeModel(folder), folder, token=token)
    url = f"http://{HOST}:{PORT}/?t={token}"
    print('"Hey Jarvis" trial. The microphone stays off until you start a test on the page.')
    print(f"Open: {url}")
    print("This link is your login for this run. Don't share it. Press Ctrl+C to stop.")
    threading.Timer(1.5, webbrowser.open, args=[url]).start()
    # access_log=False: the access log would print the login link's token.
    uvicorn.run(
        app, host=HOST, port=PORT, access_log=False, server_header=False, log_level="warning"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Trial of the "Hey Jarvis" wake word.')
    parser.add_argument("command", nargs="?", default="run", choices=["run", "download", "speed"])
    command = parser.parse_args(argv).command
    settings = Settings()
    folder = model_folder(settings.jarvis_data_dir)

    if command == "download":
        return download_command(folder)

    if problems := check_files(folder):
        print("The model files aren't ready:", *problems, sep="\n  ", file=sys.stderr)
        print("Run: .venv\\Scripts\\python scripts\\wake_trial.py download", file=sys.stderr)
        return 1
    try:
        if command == "speed":
            measure_speed(folder, settings)
        else:
            serve(folder)
    except ImportError:
        print('Run: .venv\\Scripts\\python -m pip install -e ".[voice]"', file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        raise SystemExit(main())
