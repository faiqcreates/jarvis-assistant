"""WhisperTranscriber and the downloader, without the real model or package."""

import asyncio
import sys
import threading
import types

import pytest

from app.voice import download, whisper
from app.voice.base import VoiceError
from app.voice.models import FILES, MODELS, model_dir
from app.voice.whisper import WhisperTranscriber
from conftest import make_settings

pytestmark = pytest.mark.anyio


def add_model(tmp_path, name: str = "small.en") -> None:
    folder = model_dir(tmp_path, name)
    folder.mkdir(parents=True)
    for f in FILES:
        (folder / f).write_bytes(b"x")


@pytest.fixture
def installed(monkeypatch) -> None:
    """Pretend faster-whisper is installed (it isn't on CI)."""
    monkeypatch.setattr(whisper.importlib.util, "find_spec", lambda name: object())


def test_package_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(whisper.importlib.util, "find_spec", lambda name: None)
    problem = WhisperTranscriber(tmp_path, "small.en", 2).problem()
    assert problem is not None and problem.code == "voice_not_installed"


async def test_model_missing_or_incomplete(tmp_path, installed) -> None:
    engine = WhisperTranscriber(tmp_path, "small.en", 2)
    with pytest.raises(VoiceError) as err:
        await engine.transcribe(b"\x00\x00")
    assert err.value.code == "voice_model_missing"
    add_model(tmp_path)
    assert engine.problem() is None
    (model_dir(tmp_path, "small.en") / "model.bin").unlink()
    assert engine.problem() is not None


async def test_engine_crash_gives_safe_message(tmp_path, installed, monkeypatch) -> None:
    add_model(tmp_path)
    engine = WhisperTranscriber(tmp_path, "small.en", 2)

    def crash(pcm, cancelled):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(engine, "_run", crash)
    with pytest.raises(VoiceError) as err:
        await engine.transcribe(b"\x00\x00")
    assert err.value.code == "voice_failed"
    assert "internal detail" not in err.value.message


async def test_cancel_tells_the_worker_to_stop(tmp_path, installed, monkeypatch) -> None:
    add_model(tmp_path)
    engine = WhisperTranscriber(tmp_path, "small.en", 2)
    started, saw_cancel = threading.Event(), threading.Event()

    def slow(pcm, cancelled):
        started.set()
        if cancelled.wait(timeout=5):
            saw_cancel.set()
        return "late text"

    monkeypatch.setattr(engine, "_run", slow)
    task = asyncio.create_task(engine.transcribe(b"\x00\x00"))
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await asyncio.to_thread(saw_cancel.wait, 5)


# Downloader


def fake_hub(monkeypatch, tmp_path, snapshot) -> None:
    monkeypatch.setattr(download, "Settings", lambda: make_settings(tmp_path))
    monkeypatch.setitem(
        sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot)
    )


def test_download_is_pinned_and_anonymous(tmp_path, monkeypatch) -> None:
    calls = []

    def snapshot(repo, **kwargs):
        calls.append((repo, kwargs))
        add_model(tmp_path)

    fake_hub(monkeypatch, tmp_path, snapshot)
    assert download.main() == 0
    assert download.main() == 0  # already there: no second download
    [(repo, kwargs)] = calls
    assert (repo, kwargs["revision"]) == MODELS["small.en"][:2]
    assert len(kwargs["revision"]) == 40
    assert kwargs["token"] is False


def test_download_failure_is_reported(tmp_path, monkeypatch, capsys) -> None:
    def snapshot(repo, **kwargs):
        raise OSError("no internet")

    fake_hub(monkeypatch, tmp_path, snapshot)
    assert download.main() == 1
    assert "Run it again" in capsys.readouterr().err
