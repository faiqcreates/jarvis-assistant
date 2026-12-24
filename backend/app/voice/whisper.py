"""faster-whisper on the CPU. Audio stays in memory and never leaves this computer."""

import asyncio
import importlib.util
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.voice.base import VoiceError
from app.voice.models import is_downloaded, model_dir


class WhisperTranscriber:
    def __init__(self, data_dir: Path, model: str, threads: int, beam_size: int = 5) -> None:
        self.model = model
        self._folder = model_dir(data_dir, model)
        self._threads = threads
        self._beam_size = beam_size
        self._engine: Any = None
        # One worker: two transcriptions at once would only slow each other down.
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")

    def problem(self) -> VoiceError | None:
        if importlib.util.find_spec("faster_whisper") is None:
            return VoiceError(
                "voice_not_installed",
                "Voice input isn't installed. Run: "
                '.venv\\Scripts\\python -m pip install -e ".[voice]"',
            )
        if not is_downloaded(self._folder):
            return VoiceError(
                "voice_model_missing",
                f"The speech model {self.model} isn't downloaded. Run: "
                ".venv\\Scripts\\python -m app.voice.download",
            )
        return None

    async def transcribe(self, pcm: bytes) -> str:
        problem = self.problem()
        if problem is not None:
            raise problem
        cancelled = threading.Event()
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(self._pool, self._run, pcm, cancelled)
        except asyncio.CancelledError:
            # A pass already running can't be interrupted; its result is dropped.
            cancelled.set()
            raise
        except Exception as err:
            raise VoiceError(
                "voice_failed", "Couldn't transcribe that. Try again, or type your message."
            ) from err

    def load(self) -> None:
        """Load the model (blocking). Later calls do nothing."""
        if self._engine is None:
            from faster_whisper import WhisperModel

            # A local folder path: faster-whisper never contacts Hugging Face.
            self._engine = WhisperModel(
                str(self._folder), device="cpu", compute_type="int8", cpu_threads=self._threads
            )

    def _run(self, pcm: bytes, cancelled: threading.Event) -> str:
        if cancelled.is_set():
            return ""
        import numpy as np

        self.load()
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        segments, _ = self._engine.transcribe(
            audio,
            language="en",
            beam_size=self._beam_size,
            vad_filter=True,  # skip silence, so it doesn't become invented words
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        parts = []
        for segment in segments:  # a generator: the work happens here
            if cancelled.is_set():
                return ""
            parts.append(segment.text.strip())
        return " ".join(p for p in parts if p)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
