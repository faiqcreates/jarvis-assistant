"""A reply never says an app was opened unless open_app succeeded in the same turn."""

import json

import pytest

from app.claims import ALLOWED_TEXT, NO_WEBSITES, AppOutcome, app_request, check_reply
from app.model.base import ToolCall
from app.tools.apps import APPS
from conftest import FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio

CHROME = APPS["chrome"].exe
FIREFOX_REFUSED = f"Firefox is not allowed, so it was not opened. {ALLOWED_TEXT}"
CALL_FIREFOX = ToolCall("open_app", {"app": "firefox"})
CALL_NOTEPAD = ToolCall("open_app", {"app": "notepad"})

FALSE_CLAIMS = [
    "Firefox has been started.",  # the real reply from the bug report
    "Firefox is now open.",
    "I've opened Firefox for you!",
    "I\u2019ve launched Firefox.",
    "Opening Firefox...",
    "Sure! Your browser is up and running.",
    "Done!",
    "Yes.",
    "The window should appear on your screen shortly.",
    "Firefox wurde gestartet.",
]


def local(tmp_path, reply: str, script: list | None = None):
    launched: list[str] = []
    provider = FakeProvider(name="ollama", is_local=True, reply=reply, script=script)
    app, audit = build_app(tmp_path, provider, launcher=launched.append)
    return app, audit, provider, launched


@pytest.mark.parametrize("claim", FALSE_CLAIMS)
@pytest.mark.parametrize("script", [[], [CALL_FIREFOX]], ids=["no tool call", "refused call"])
async def test_open_firefox_is_never_claimed(tmp_path, claim: str, script: list) -> None:
    app, audit, _, launched = local(tmp_path, claim, script)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Firefox."})
        items = (await client.get("/api/activity")).json()["items"]
    assert r.json()["reply"] == FIREFOX_REFUSED
    assert launched == []
    # Visible in the panel and the audit log exactly once, even when no tool was called.
    assert [(i["tool"], i["status"], i["code"]) for i in items] == [
        ("open_app", "refused", "unknown_app")
    ]
    events = [e for e in audit.recent() if e["event"] == "tool"]
    assert [(e["status"], e["error_code"]) for e in events] == [("refused", "unknown_app")]
    assert "firefox" not in json.dumps(audit.recent()).lower()


async def test_removed_claim_is_in_the_audit_log(tmp_path) -> None:
    app, audit, _, _ = local(tmp_path, "Firefox has been started.")
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": "Open Firefox."})
    assert [e["status"] for e in audit.recent() if e["event"] == "false_claim"] == ["removed"]


async def test_allowed_app_claimed_without_a_tool_call(tmp_path) -> None:
    """Also seen with the real model: "Open Calculator." right after Notepad."""
    app, _, _, launched = local(tmp_path, "Calculator has been started.")
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Calculator."})
        items = (await client.get("/api/activity")).json()["items"]
    assert r.json()["reply"].startswith("Calculator was not opened.")
    assert launched == []
    assert (items[0]["status"], items[0]["code"]) == ("error", "no_tool_call")


async def test_success_is_reported_from_the_tool_result(tmp_path) -> None:
    app, audit, _, launched = local(tmp_path, "I could not open it.", [CALL_NOTEPAD])
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Notepad."})
    assert r.json()["reply"] == "Notepad was opened."
    assert launched == ["notepad.exe"]
    assert "false_claim" not in {e["event"] for e in audit.recent()}


async def test_chrome_claimed_without_a_tool_call(tmp_path) -> None:
    """Being allowed changes nothing: without a successful launch there is no claim."""
    app, _, _, launched = local(tmp_path, "Google Chrome has been started.")
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Chrome."})
    assert r.json()["reply"].startswith("Google Chrome was not opened.")
    assert launched == []


@pytest.mark.parametrize("arg", ["chrome", "Google Chrome"])
async def test_chrome_success_is_reported_once(tmp_path, arg: str) -> None:
    script = [ToolCall("open_app", {"app": arg})]
    app, _, _, launched = local(tmp_path, "Chrome is open.", script)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Chrome."})
    assert r.json()["reply"] == "Google Chrome was opened."
    assert launched == [CHROME]


async def test_app_that_fails_to_start_is_not_claimed(tmp_path) -> None:
    provider = FakeProvider(
        name="ollama", is_local=True, reply="Notepad is open.", script=[CALL_NOTEPAD]
    )

    def fail(exe: str) -> None:
        raise FileNotFoundError(exe)

    app, _ = build_app(tmp_path, provider, launcher=fail)
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Notepad."})
    assert r.json()["reply"] == "Notepad was not opened. Notepad couldn't be started."


async def test_success_in_an_earlier_turn_does_not_count(tmp_path) -> None:
    app, _, provider, launched = local(tmp_path, "Notepad has been started.", [CALL_NOTEPAD])
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": "Open Notepad."})
        provider.reply = "Firefox has been started."
        firefox = await client.post("/api/chat", json={"message": "Open Firefox."})
        provider.reply = "Yes, I did."
        status = await client.post("/api/chat", json={"message": "Did you open it?"})
        provider.reply = "You're welcome! Notepad is open."
        thanks = await client.post("/api/chat", json={"message": "Thanks"})
    assert firefox.json()["reply"] == FIREFOX_REFUSED
    assert status.json()["reply"].startswith("No app was opened for this message.")
    assert thanks.json()["reply"] == "No app was opened for this message.\n\nYou're welcome!"
    assert launched == ["notepad.exe"]


async def test_history_keeps_real_tool_steps_and_no_false_claim(tmp_path) -> None:
    app, _, provider, _ = local(tmp_path, "Notepad has been started.", [CALL_NOTEPAD])
    async with open_client(app) as client:
        await client.post("/api/chat", json={"message": "Open Notepad."})
        provider.reply = "Firefox has been started."
        await client.post("/api/chat", json={"message": "Open Firefox."})
        await client.post("/api/chat", json={"message": "hello"})
    sent = provider.calls[-1]
    assert [m.role for m in sent[1:5]] == ["user", "assistant", "tool", "assistant"]
    assert sent[2].tool_calls == (CALL_NOTEPAD,)
    assert "Firefox has been started" not in "".join(m.content for m in sent)


async def test_cloud_model_cannot_claim_it_either(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider(reply="Notepad has been started."))
    async with open_client(app) as client:
        r = await client.post("/api/chat", json={"message": "Open Notepad"})
    assert r.json()["reply"] == ("Notepad was not opened. Apps only work with the local model.")


@pytest.mark.parametrize(
    ("message", "apps", "only"),
    [
        ("Open Firefox.", ("Firefox",), True),
        ("open firefix", ("firefix",), True),  # misheard or misspelled
        ("Jarvis, can you please launch Firefox for me?", ("Firefox",), True),
        ("Open Chrome.", ("Google Chrome",), True),
        ("launch google chrome please", ("Google Chrome",), True),
        ("open Chrome and Firefox", ("Google Chrome", "Firefox"), True),
        ("open Notepad++", ("Notepad++",), True),
        ("start the calculator app", ("Calculator",), True),
        ("open notepad and calculator", ("Notepad", "Calculator"), True),
        ("Open a calculator, thanks", ("Calculator",), True),
        ("open cmd.exe", ("cmd.exe",), True),
        ("Open Spotify and tell me a joke", ("Spotify",), False),
        ("Open notes.txt", (), False),
        ("open the budget file", (), False),
        ("start a story about dragons", (), False),
        ("How do I open a bank account?", (), False),
        ("What is Notepad?", (), False),
    ],
)
def test_understanding_the_request(message: str, apps: tuple, only: bool) -> None:
    found = app_request(message)
    assert (found.apps, found.only_apps) == (apps, only)


OPENED = [AppOutcome("chrome", True)]


@pytest.mark.parametrize(
    ("message", "outcomes", "expected"),
    [
        ("Open Chrome and go to example.com", OPENED, f"Google Chrome was opened. {NO_WEBSITES}"),
        (
            "open chrome with https://example.com",
            OPENED,
            f"Google Chrome was opened. {NO_WEBSITES}",
        ),
        ("Open Chrome and go to the news", OPENED, f"Google Chrome was opened. {NO_WEBSITES}"),
        ("Open google.com", [AppOutcome("chrome", False, "not_requested", "x")], NO_WEBSITES),
        ("go to https://example.com", [], NO_WEBSITES),
    ],
)
def test_websites_are_never_promised(message: str, outcomes: list, expected: str) -> None:
    promise = "Now, I will navigate to example.com for you. Please wait a moment."  # real reply
    assert check_reply(message, promise, outcomes, True).text == expected


def test_app_with_another_request_keeps_the_rest() -> None:
    text = check_reply("Open Chrome to relax and tell me a joke", "A joke.", OPENED, True).text
    assert text == "Google Chrome was opened.\n\nA joke."


def test_question_about_a_website_is_not_a_request() -> None:
    assert check_reply("What is example.com?", "A sample site.", [], True).text == "A sample site."


@pytest.mark.parametrize(
    ("reply", "kept"),
    [
        ("Firefox has been started. Why did the hen cross? To get there.", True),
        ("Done! Firefox is running.\nWhy did the hen cross? To get there.", True),
        ("Firefox is open, but not Notepad.", False),
        ("No problem, Firefox is open.", False),
    ],
)
def test_mixed_request_keeps_only_the_other_part(reply: str, kept: bool) -> None:
    text = check_reply("Open Firefox and tell me a joke", reply, [], True).text
    expected = FIREFOX_REFUSED
    if kept:
        expected += "\n\nWhy did the hen cross? To get there."
    assert text == expected


def test_one_app_opened_and_one_refused() -> None:
    outcomes = [AppOutcome("notepad", True), AppOutcome("firefox", False, "unknown_app", "x")]
    text = check_reply("Open Notepad and Firefox", "Both are open.", outcomes, True).text
    assert text == f"Notepad was opened. {FIREFOX_REFUSED}"


@pytest.mark.parametrize(
    ("message", "reply"),
    [
        ("What is Notepad?", "Notepad is a text editor. It was launched in 1983."),
        ("When did Firefox start?", "Firefox was launched in 2008."),
        ("Is Firefox open source?", "Firefox is not, but Chromium is open source."),
        ("What can you do?", "Only Notepad and Calculator can be opened."),
        ("How do I save in Notepad?", "When Notepad is open, press Ctrl+S."),
        ("When does the shop open?", "The shop is open from 9 to 5."),
        ("Summarize notes.txt", "I opened notes.txt. The project started in May."),
        ("Tell me a story", "The door opened. The race started, and she was running late."),
    ],
)
def test_ordinary_replies_are_unchanged(message: str, reply: str) -> None:
    assert check_reply(message, reply, [], True).text == reply


@pytest.mark.parametrize(
    "claim", ["I opened Firefox.", "Notepad is now running.", "The app has been launched."]
)
def test_unprompted_claim_is_removed(claim: str) -> None:
    text = check_reply("What is 2+2?", f"It is 4. {claim}", [], True).text
    assert text == "No app was opened for this message.\n\nIt is 4."
