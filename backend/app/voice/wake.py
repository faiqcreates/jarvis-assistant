"""Listening for "Hey Jarvis". Off until the user turns it on.

  .venv\\Scripts\\python -m app.voice.wake    download the three model files (3.7 MB)

The models are from openWakeWord (https://github.com/dscripka/openWakeWord) by David Scripka,
licensed CC BY-NC-SA 4.0: non-commercial use only. They stay in the data folder, outside Git.
Sound is only ever held in memory. JARVIS itself never downloads a model.
"""

import asyncio
import hashlib
import importlib.util
import math
import sys
import time
from collections import deque
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Protocol

import httpx

from app.config import Settings
from app.voice.base import VoiceError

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
THRESHOLD = 0.5  # openWakeWord's standard setting, used unchanged in the trial

IDLE_SECONDS = 30 * 60  # turns off after this long without a hands-free question
WAIT_STEPS = int(5 * STEPS_PER_SECOND)  # how long to wait for a question to start
PAUSE_STEPS = int(1.5 * STEPS_PER_SECOND)  # this much quiet ends the question
QUESTION_STEPS = int(15 * STEPS_PER_SECOND)  # longest question, for example with a TV on
SPEECH_STEPS = 3  # a click or knock is shorter than this


# --- Model files ---------------------------------------------------------------------------


def model_folder(data_dir: Path) -> Path:
    return data_dir / "wake-trial"  # shared with the trial, so nothing is downloaded twice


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


def download_command(folder: Path) -> int:
    print("Models: openWakeWord by David Scripka, CC BY-NC-SA 4.0, non-commercial use only.")
    try:
        with httpx.Client(follow_redirects=True, timeout=60) as client:
            download(folder, client)
    except (httpx.HTTPError, OSError, ValueError) as err:
        print(f"Download failed: {err}", file=sys.stderr)
        return 1
    return 0


# --- Hearing the name ----------------------------------------------------------------------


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
        self._tail = np.zeros(480, np.float32)  # 30 ms of overlap between steps
        self._mel = np.zeros((0, 32), np.float32)
        self._features = np.zeros((0, 96), np.float32)
        # The models need 2 seconds of sound before they can answer. Starting from silence
        # means a name said straight after a reset is heard too.
        for _ in range(30):
            self.score(bytes(STEP_BYTES))
        self._silence = (self._tail, self._mel, self._features)

    def reset(self) -> None:
        """Forget all sound. The arrays are replaced at each step, never changed."""
        self._tail, self._mel, self._features = self._silence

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
            return 0.0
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


def loudness(pcm: bytes) -> float:
    """From 0 to 32768."""
    samples = memoryview(pcm).cast("h")
    return math.sqrt(sum(s * s for s in samples) / len(samples))


# --- Hearing the question ------------------------------------------------------------------


class Question:
    """Collects the sound after the name, until the speaker has been quiet for a moment."""

    def __init__(self, background: float) -> None:
        # Speech must be clearly louder than the room, for example than a fan.
        self._speech = min(500.0, max(150.0, background * 2.5))
        self.audio = bytearray()
        self._steps = self._loud = self._quiet = 0

    def feed(self, step: bytes) -> str | None:
        """ "question" when it is complete, "nothing" if nobody spoke, or None to go on."""
        self.audio += step
        self._steps += 1
        if loudness(step) > self._speech:
            self._loud += 1
            self._quiet = 0
        else:
            self._quiet += 1
        spoke = self._loud >= SPEECH_STEPS
        if not spoke:
            return "nothing" if self._steps >= WAIT_STEPS else None
        if self._quiet >= PAUSE_STEPS or self._steps >= QUESTION_STEPS:
            return "question"
        return None


# --- On and off ----------------------------------------------------------------------------


class NotListening(Exception):
    """Listening is off, or another page has taken over."""


class Stage(StrEnum):
    WAITING = "waiting"  # for the name
    LISTENING = "listening"  # to the question
    BUSY = "busy"  # transcribing, thinking or speaking: sound is ignored


class HandsFree:
    """The "Hey Jarvis" switch. One page at a time can have it on.

    The question stays here from sound to text to answer. The page can't supply its own text,
    so the server always knows which requests are hands-free.
    """

    def __init__(
        self,
        folder: Path,
        load: Callable[[Path], Detector] = WakeModel,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._folder = folder
        self._load = load
        self._clock = clock
        self._detector: Detector | None = None
        self._lock = asyncio.Lock()
        self._owner: str | None = None
        self._run = 0  # goes up each time it is turned on, so an older page is refused
        self._clear()

    def _clear(self) -> None:
        """Forget all sound and text."""
        self._stage = Stage.WAITING
        self._wakes = Wakes()
        self._levels: deque[float] = deque(maxlen=int(5 * STEPS_PER_SECOND))
        self._question: Question | None = None
        self._audio: bytes | None = None
        self._text: str | None = None
        if self._detector is not None:
            self._detector.reset()

    def problem(self) -> VoiceError | None:
        if any(importlib.util.find_spec(name) is None for name in ("numpy", "onnxruntime")):
            return VoiceError(
                "voice_not_installed",
                '"Hey Jarvis" needs voice input. Run: '
                '.venv\\Scripts\\python -m pip install -e ".[voice]"',
            )
        if check_files(self._folder):
            return VoiceError(
                "wake_model_missing",
                'The "Hey Jarvis" files are missing or damaged. Run: '
                ".venv\\Scripts\\python -m app.voice.wake",
            )
        return None

    def is_on(self, owner: str, run: int) -> bool:
        return self._owner == owner and self._run == run

    def _check(self, owner: str, run: int) -> None:
        if not self.is_on(owner, run):
            raise NotListening

    async def turn_on(self, owner: str) -> int:
        async with self._lock:
            if self._detector is None:
                try:
                    self._detector = await asyncio.to_thread(self._load, self._folder)
                except Exception as err:
                    raise VoiceError("wake_failed", 'Couldn\'t start "Hey Jarvis".') from err
            self._clear()
            self._owner = owner
            self._run += 1
            self._used = self._clock()
            return self._run

    async def turn_off(self, owner: str, run: int) -> bool:
        """False if it was already off, or on for another page."""
        async with self._lock:
            if not self.is_on(owner, run):
                return False
            self._owner = None
            self._clear()
            return True

    async def hear(self, owner: str, run: int, pcm: bytes) -> str:
        """Take some sound and say what happened: a stage, "woke", "question", "nothing" or
        "off" when it has not been used for 30 minutes."""
        async with self._lock:
            self._check(owner, run)
            if self._stage is Stage.BUSY:
                return Stage.BUSY
            if self._stage is Stage.WAITING and self._clock() - self._used >= IDLE_SECONDS:
                self._owner = None
                self._clear()
                return "off"
            for i in range(0, len(pcm), STEP_BYTES):
                step = pcm[i : i + STEP_BYTES]
                if self._question is not None:
                    ended = self._question.feed(step)
                    if ended:
                        if ended == "question":
                            self._audio = bytes(self._question.audio)
                        self._question = None
                        self._stage = Stage.BUSY
                        return ended
                    continue
                self._levels.append(loudness(step))
                assert self._detector is not None  # noqa: S101 - set by turn_on
                if self._wakes.feed(await asyncio.to_thread(self._detector.score, step)):
                    background = sorted(self._levels)[len(self._levels) // 5]
                    self._question = Question(background)
                    self._stage = Stage.LISTENING
                    return "woke"  # the rest is still the name, not the question
            return self._stage

    async def resume(self, owner: str, run: int) -> None:
        """Wait for the name again, after an answer or Stop."""
        async with self._lock:
            self._check(owner, run)
            self._clear()

    def take_audio(self, owner: str, run: int) -> bytes | None:
        self._check(owner, run)
        audio, self._audio = self._audio, None
        return audio

    def keep_text(self, text: str) -> None:
        """The question had words, so this counts as use."""
        self._text = text
        self._used = self._clock()

    def take_text(self, owner: str, run: int) -> str | None:
        self._check(owner, run)
        text, self._text = self._text, None
        return text


if __name__ == "__main__":
    raise SystemExit(download_command(model_folder(Settings().jarvis_data_dir)))
