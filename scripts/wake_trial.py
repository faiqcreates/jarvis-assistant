"""Trial of the "Hey Jarvis" wake word. Separate from JARVIS, which does not use it.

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
import hashlib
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
from typing import Any, Literal, Protocol

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import PROJECT_ROOT, Settings
from app.security import AccessPolicy, ApiError, error_response, install_security

HOST = "127.0.0.1"  # fixed: never listen on other network interfaces
PORT = 8766  # JARVIS uses 8765
COOKIE = "jarvis_trial"  # its own name, so a running JARVIS stays logged in
SCRIPTS = Path(__file__).parent

BASE_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"
# name: (size in bytes, SHA-256). The fingerprints match the ones in the project's Git history.
FILES = {
    "melspectrogram.onnx": (
        1_087_958,
        "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    ),
    "embedding_model.onnx": (
        1_326_578,
        "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    ),
    "hey_jarvis_v0.1.onnx": (
        1_271_370,
        "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
    ),
}

STEP = 1280  # samples the models take at a time: 80 ms at 16 kHz
STEP_BYTES = STEP * 2
STEPS_PER_SECOND = 12.5
MAX_STEPS = 25  # most sound accepted in one request: 2 seconds
THRESHOLD = 0.5  # openWakeWord's standard setting. Fixed, so it can't be tuned to get a pass.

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


# --- Model files ---------------------------------------------------------------------------


def problem_with(path: Path) -> str | None:
    size, digest = FILES[path.name]
    if not path.is_file():
        return "missing"
    if path.stat().st_size != size or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        return "damaged or changed"
    return None


def check_files(folder: Path) -> list[str]:
    found = {name: problem_with(folder / name) for name in FILES}
    return [f"{name}: {problem}" for name, problem in found.items() if problem]


def download(folder: Path, client: httpx.Client) -> None:
    """Fetch what is missing. A file gets its real name only after its fingerprint is checked."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, (size, _) in FILES.items():
        target = folder / name
        if problem_with(target) is None:
            print(f"{name}: already here, fingerprint correct")
            continue
        data = bytearray()
        with client.stream("GET", BASE_URL + name) as response:
            response.raise_for_status()
            for block in response.iter_bytes():
                data += block
                if len(data) > size:
                    raise ValueError(f"{name} is larger than expected")
        if hashlib.sha256(data).hexdigest() != FILES[name][1]:
            raise ValueError(f"{name} doesn't match its fingerprint")
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
        print(f"{name}: downloaded, fingerprint correct")


# --- Listening -----------------------------------------------------------------------------


class Detector(Protocol):
    def reset(self) -> None: ...

    def score(self, pcm: bytes) -> float:
        """How sure the model is, from 0 to 1, that "Hey Jarvis" was just said."""


class WakeModel:
    """The three openWakeWord models in a row: sound, speech patterns, "Hey Jarvis".

    Follows openWakeWord's own streaming steps, without its extra packages. Keeps about
    2 seconds of sound, as numbers in memory, and constantly overwrites them.
    """

    def __init__(self, folder: Path) -> None:
        import numpy as np
        import onnxruntime as ort

        self.np = np
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        self._sound, self._patterns, self._phrase = (
            ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])
            for name in FILES
        )
        self.reset()

    def reset(self) -> None:
        np = self.np
        self._tail = np.zeros(480, np.float32)  # 30 ms of overlap between steps
        self._mel = np.zeros((0, 32), np.float32)
        self._features = np.zeros((0, 96), np.float32)

    def score(self, pcm: bytes) -> float:
        np = self.np
        samples = np.frombuffer(pcm, "<i2").astype(np.float32)
        window = np.concatenate([self._tail, samples])
        self._tail = window[-480:]
        mel = self._sound.run(None, {"input": window[None]})[0].reshape(-1, 32) / 10 + 2
        self._mel = np.concatenate([self._mel, mel])[-76:]
        if len(self._mel) < 76:
            return 0.0
        found = self._patterns.run(None, {"input_1": self._mel[None, :, :, None]})[0]
        self._features = np.concatenate([self._features, found.reshape(1, 96)])[-16:]
        if len(self._features) < 16:
            return 0.0  # the first 2 seconds
        return float(self._phrase.run(None, {"x.1": self._features[None]})[0].item())


class Wakes:
    """Counts one wake per phrase: it must be quiet for a second before the next one counts."""

    def __init__(self) -> None:
        self._below = int(STEPS_PER_SECOND)

    def feed(self, score: float) -> bool:
        if score < THRESHOLD:
            self._below += 1
            return False
        woke = self._below >= int(STEPS_PER_SECOND)
        self._below = 0
        return woke


def is_sound(pcm: bytes) -> bool:
    samples = memoryview(pcm).cast("h")
    return sum(s * s for s in samples) > SOUND_RMS**2 * len(samples)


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
    folder = settings.jarvis_data_dir / "wake-trial"

    if command == "download":
        print("Models: openWakeWord by David Scripka, CC BY-NC-SA 4.0, non-commercial use only.")
        try:
            with httpx.Client(follow_redirects=True, timeout=60) as client:
                download(folder, client)
        except (httpx.HTTPError, OSError, ValueError) as err:
            print(f"Download failed: {err}", file=sys.stderr)
            return 1
        return 0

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
