"""User cancellation: Stop cancels the model call in progress."""

import asyncio

import pytest

from conftest import FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio


async def test_stop_cancels_request_in_progress(tmp_path) -> None:
    provider = FakeProvider(block=True)
    app, audit = build_app(tmp_path, provider)
    async with open_client(app) as client:
        chat = asyncio.create_task(client.post("/api/chat", json={"message": "long task"}))
        await asyncio.wait_for(provider.started.wait(), timeout=5)

        stop = await client.post("/api/stop")
        r = await asyncio.wait_for(chat, timeout=5)

    assert stop.json() == {"cancelled": True}
    assert r.status_code == 200
    assert r.json() == {"status": "cancelled"}
    assert provider.was_cancelled is True
    statuses = [(e["event"], e["status"]) for e in audit.recent()]
    assert ("chat", "cancelled") in statuses
    assert audit.usage_today() == []


async def test_second_message_while_busy_is_refused(tmp_path) -> None:
    provider = FakeProvider(block=True)
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        first = asyncio.create_task(client.post("/api/chat", json={"message": "one"}))
        await asyncio.wait_for(provider.started.wait(), timeout=5)
        second = await client.post("/api/chat", json={"message": "two"})
        provider.release.set()
        await asyncio.wait_for(first, timeout=5)
    assert second.status_code == 409
    assert second.json()["code"] == "busy"
    assert len(provider.calls) == 1


async def test_cancelled_message_not_added_to_history(tmp_path) -> None:
    provider = FakeProvider(block=True)
    app, _ = build_app(tmp_path, provider)
    async with open_client(app) as client:
        chat = asyncio.create_task(client.post("/api/chat", json={"message": "forget me"}))
        await asyncio.wait_for(provider.started.wait(), timeout=5)
        await client.post("/api/stop")
        await asyncio.wait_for(chat, timeout=5)

        provider.block = False
        await client.post("/api/chat", json={"message": "fresh"})
    assert [m.content for m in provider.calls[1][1:]] == ["fresh"]


async def test_stop_when_idle(tmp_path) -> None:
    app, audit = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        r = await client.post("/api/stop")
    assert r.json() == {"cancelled": False}
    assert audit.recent()[0]["detail"] == "idle"
