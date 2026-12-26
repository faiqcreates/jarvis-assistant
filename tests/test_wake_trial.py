"""The "Hey Jarvis" trial, with a fake detector: no microphone, model files or network."""

import hashlib
import importlib.util
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from app.main import FRONTEND_DIR
from conftest import TOKEN, FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio

SCRIPTS = FRONTEND_DIR.parent / "scripts"
spec = importlib.util.spec_from_file_location("wake_trial", SCRIPTS / "wake_trial.py")
trial = importlib.util.module_from_spec(spec)
sys.modules["wake_trial"] = trial
spec.loader.exec_module(trial)

BASE = "http://127.0.0.1:8766"
QUIET = b"\x00\x00" * trial.STEP
LOUD = b"\x00\x10" * trial.STEP


class FakeDetector:
    """The score is taken from a list, then 0. Records the sound it was given."""

    def __init__(self, scores: list[float] | None = None) -> None:
        self.scores = scores or []
        self.heard: list[bytes] = []
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1

    def score(self, pcm: bytes) -> float:
        self.heard.append(pcm)
        return self.scores.pop(0) if self.scores else 0.0


@asynccontextmanager
async def open_trial(folder: Path, detector: FakeDetector, *, login=True, origin=BASE):
    app = trial.create_app(detector, folder, token=TOKEN)
    transport = httpx.ASGITransport(app=app)
    headers = {"Origin": origin} if origin else {}
    async with httpx.AsyncClient(transport=transport, base_url=BASE, headers=headers) as client:
        if login:
            assert (await client.get(f"/?t={TOKEN}")).status_code == 303
        yield client


def voice_scores(name: str, heard: int) -> list[float]:
    test = trial.VoiceTest(name)
    scores = [0.0] * test.lead
    for i in range(trial.TRIES):
        scores += [0.0] * 20 + [0.9 if i < heard else 0.2] * 5 + [0.0] * (test.EVERY - 25)
    return scores


async def run_test(client: httpx.AsyncClient, name: str, steps: int, sound: bytes = LOUD) -> dict:
    run = (await client.post("/api/start", json={"test": name})).json()["run"]
    last: dict = {}
    for _ in range(0, steps, 25):
        r = await client.post(f"/api/audio?run={run}", content=sound * 25)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["done"]:
            break
    return last


# --- Listening is off by default, and only for the logged-in page ---


async def test_listening_is_off_until_started_and_after_stop(tmp_path) -> None:
    detector = FakeDetector()
    async with open_trial(tmp_path, detector) as client:
        assert (await client.post("/api/audio?run=0", content=LOUD)).status_code == 409
        run = (await client.post("/api/start", json={"test": "close"})).json()["run"]
        assert (await client.post(f"/api/audio?run={run}", content=LOUD)).status_code == 200
        before = detector.resets
        await client.post("/api/stop", json={})
        assert detector.resets > before  # the last seconds of sound are forgotten
        assert (await client.post(f"/api/audio?run={run}", content=LOUD)).status_code == 409
    assert len(detector.heard) == 1


async def test_sound_from_an_older_test_is_refused(tmp_path) -> None:
    detector = FakeDetector()
    async with open_trial(tmp_path, detector) as client:
        old = (await client.post("/api/start", json={"test": "close"})).json()["run"]
        await client.post("/api/start", json={"test": "far"})
        assert (await client.post(f"/api/audio?run={old}", content=LOUD)).status_code == 409
    assert detector.heard == []


async def test_login_is_needed(tmp_path) -> None:
    detector = FakeDetector()
    async with open_trial(tmp_path, detector, login=False) as client:
        assert (await client.get("/")).status_code == 401
        assert (await client.get("/?t=wrong")).status_code == 401
        client.cookies.set(trial.COOKIE, "expired")
        assert (await client.get("/api/results")).status_code == 401
        assert (await client.post("/api/start", json={"test": "close"})).status_code == 401
        assert (await client.post("/api/audio?run=1", content=LOUD)).status_code == 401
    assert detector.heard == []


@pytest.mark.parametrize("origin", [None, "https://example.com"])
async def test_other_websites_are_refused(tmp_path, origin) -> None:
    async with open_trial(tmp_path, FakeDetector(), origin=None) as client:
        headers = {"Origin": origin} if origin else {}
        r = await client.post("/api/start", json={"test": "close"}, headers=headers)
    assert r.status_code == 403


@pytest.mark.parametrize(("body", "status"), [(b"", 422), (b"\x00" * 100, 422), (LOUD * 26, 413)])
async def test_bad_sound_is_refused(tmp_path, body, status) -> None:
    detector = FakeDetector()
    async with open_trial(tmp_path, detector) as client:
        run = (await client.post("/api/start", json={"test": "close"})).json()["run"]
        assert (await client.post(f"/api/audio?run={run}", content=body)).status_code == status
        assert (await client.post("/api/start", json={"test": "other"})).status_code == 422
    assert detector.heard == []


async def test_sound_is_never_saved(tmp_path) -> None:
    async with open_trial(tmp_path, FakeDetector(voice_scores("close", 10))) as client:
        assert (await run_test(client, "close", 2000))["done"]
    assert [p.name for p in tmp_path.iterdir()] == ["results.jsonl"]
    line = json.loads((tmp_path / "results.jsonl").read_text(encoding="utf-8"))
    assert set(line) == {"time", "test", "finished", "heard", "tries", "scores"}


# --- Counting ---


async def test_voice_tests_against_the_goals(tmp_path) -> None:
    detector = FakeDetector(voice_scores("close", 9))
    async with open_trial(tmp_path, detector) as client:
        assert "Heard: 9" in (await run_test(client, "close", 2000))["note"]
        detector.scores = voice_scores("far", 8)
        await run_test(client, "far", 2000)
        lines = (await client.get("/api/results")).json()["summary"]
    assert [x["outcome"] for x in lines] == ["Passed", "Failed", "Not done", "Not done"]
    assert lines[1]["value"] == "17"


async def test_stopped_test_does_not_count(tmp_path) -> None:
    async with open_trial(tmp_path, FakeDetector(voice_scores("close", 10))) as client:
        run = (await client.post("/api/start", json={"test": "close"})).json()["run"]
        await client.post(f"/api/audio?run={run}", content=LOUD * 25)
        await client.post("/api/stop", json={})
        lines = (await client.get("/api/results")).json()["summary"]
    assert lines[0]["outcome"] == "Not done"
    assert json.loads((tmp_path / "results.jsonl").read_text())["finished"] is False


def test_one_phrase_counts_once() -> None:
    wakes = trial.Wakes()
    scores = [0.0, 0.6, 0.9, 0.3, 0.7] + [0.0] * 12 + [0.5]
    assert sum(wakes.feed(s) for s in scores) == 2


@pytest.mark.parametrize(
    ("count", "share", "outcome"),
    [(0, 1.0, "Passed"), (1, 1.0, "Passed"), (2, 1.0, "Failed"), (0, 0.1, "Not done")],
)
def test_mistake_goal(count, share, outcome) -> None:
    result = {"test": "mistakes", "finished": True, "mistakes": [{}] * count, "sound_share": share}
    assert trial.summary([result])[2]["outcome"] == outcome


def test_mistake_test_lasts_two_hours_of_sound() -> None:
    test = trial.MistakeTest()
    steps = 2 * 60 * 60 * 25 // 2
    for i in range(steps):
        assert not test.done
        test.feed(0.9 if i == 750 else 0.0, sound=i % 2 == 0)
    assert test.done
    assert test.result() == {
        "mistakes": [{"minute": 1.0, "score": 0.9}],
        "minutes": 120.0,
        "sound_share": 0.5,
    }


def test_quiet_and_sound() -> None:
    assert not trial.is_sound(QUIET)
    assert trial.is_sound(LOUD)


# --- Model files ---


def fake_files(monkeypatch, content: bytes) -> None:
    digest = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr(trial, "FILES", {"a.onnx": (len(content), digest)})


def test_download_checks_the_fingerprint(tmp_path, monkeypatch) -> None:
    fake_files(monkeypatch, b"good file")
    calls = []

    def reply(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, content=b"good file")

    (tmp_path / "a.onnx").write_bytes(b"damaged!!")
    assert trial.check_files(tmp_path) == ["a.onnx: damaged or changed"]
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        trial.download(tmp_path, client)
        trial.download(tmp_path, client)  # already correct: not fetched again
    assert trial.check_files(tmp_path) == []
    assert calls == [trial.BASE_URL + "a.onnx"]


@pytest.mark.parametrize("content", [b"evil file", b"much too long for this file", b"cut"])
def test_wrong_download_is_not_kept(tmp_path, monkeypatch, content) -> None:
    fake_files(monkeypatch, b"good file")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    with httpx.Client(transport=transport) as client, pytest.raises(ValueError):
        trial.download(tmp_path, client)
    assert list(tmp_path.iterdir()) == []
    assert trial.check_files(tmp_path) == ["a.onnx: missing"]


def test_trial_does_not_start_without_the_files(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(trial, "serve", lambda folder: pytest.fail("started"))
    assert trial.main([]) == 1
    assert "wake_trial.py download" in capsys.readouterr().err


# --- JARVIS itself is unchanged ---


async def test_jarvis_does_not_use_the_wake_word(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        for path in ("/wake_trial.js", "/static/wake_trial.js", "/api/start"):
            assert (await client.get(path)).status_code == 404
    for path in (FRONTEND_DIR.parent / "backend" / "app").rglob("*.py"):
        assert "wake_trial" not in path.read_text(encoding="utf-8")
