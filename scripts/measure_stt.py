"""Measure transcription speed: `.venv\\Scripts\\python scripts\\measure_stt.py [model]`.

Uses sentences spoken by a Windows voice, so it shows speed, not accuracy for a real voice.
Close other heavy programs first. Settings run one after another, never at the same time.
"""

import asyncio
import ctypes
import ctypes.wintypes as wt
import os
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from app.config import Settings
from app.voice.base import BYTES_PER_SECOND, SAMPLE_RATE
from app.voice.whisper import WhisperTranscriber

RUNS = 3
SENTENCES = {
    "short": "What is on my list for today?",
    "medium": "Please write a short and friendly message to thank the team for finishing "
    "the report on time.",
    "long": "I have three meetings tomorrow, and I need to prepare for each of them. "
    "Tell me how to split two hours of work, starting with the most important one, "
    "and suggest where I should take a short break.",
}
SPEAK = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
$s.SetOutputToWaveFile($env:JARVIS_WAV, $f)
$s.Speak($env:JARVIS_TEXT)
$s.Dispose()
"""


def speak(text: str, path: Path) -> bytes:
    env = {**os.environ, "JARVIS_WAV": str(path), "JARVIS_TEXT": text}
    command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", SPEAK]
    subprocess.run(command, env=env, check=True)  # noqa: S603 - fixed script, no user input
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (SAMPLE_RATE, 1, 2)  # noqa: S101
        return w.readframes(w.getnframes())


def peak_memory_mb() -> float:
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("faults", wt.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak", "now", "a", "b", "c", "d", "e", "f")
        ]

    c = Counters(cb=ctypes.sizeof(Counters))
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wt.HANDLE
    k32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.peak / 1e6


async def timed(engine: WhisperTranscriber, pcm: bytes) -> tuple[float, str]:
    times, text = [], ""
    for _ in range(RUNS):
        start = time.perf_counter()
        text = await engine.transcribe(pcm)
        times.append(time.perf_counter() - start)
    print("   runs:", ", ".join(f"{t:.2f}" for t in times))
    return statistics.median(times), text


async def main() -> None:
    settings = Settings()
    model = sys.argv[1] if len(sys.argv) > 1 else settings.stt_model
    with tempfile.TemporaryDirectory() as tmp:
        clips = {name: speak(text, Path(tmp) / f"{name}.wav") for name, text in SENTENCES.items()}

    best: tuple[float, int, int] | None = None
    for threads in (2, 4):
        engine = WhisperTranscriber(settings.jarvis_data_dir, model, threads)
        if (problem := engine.problem()) is not None:
            raise SystemExit(problem.message)
        start = time.perf_counter()
        engine.load()
        print(f"{model}, {threads} threads: loaded in {time.perf_counter() - start:.1f} s")
        await engine.transcribe(clips["short"])  # warm-up, not counted
        for beam in (1, 5):
            engine._beam_size = beam
            median, _ = await timed(engine, clips["medium"])
            seconds = len(clips["medium"]) / BYTES_PER_SECOND
            print(f"  medium ({seconds:.1f} s audio), beam {beam}: median {median:.2f} s")
            if best is None or median < best[0]:
                best = (median, threads, beam)
        engine.close()
        del engine

    assert best is not None  # noqa: S101
    _, threads, beam = best
    print(f"Fastest: {threads} threads, beam {beam}")
    engine = WhisperTranscriber(settings.jarvis_data_dir, model, threads, beam)
    engine.load()
    await engine.transcribe(clips["short"])
    for name, pcm in clips.items():
        median, text = await timed(engine, pcm)
        print(f"  {name} ({len(pcm) / BYTES_PER_SECOND:.1f} s audio): median {median:.2f} s")
        print(f"    said:  {SENTENCES[name]}\n    heard: {text}")
    engine.close()
    print(f"Peak memory of this process: {peak_memory_mb():.0f} MB")


if __name__ == "__main__":
    asyncio.run(main())
