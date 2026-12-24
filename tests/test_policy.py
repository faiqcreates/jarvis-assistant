"""The policy layer refuses everything that isn't explicitly allowed."""

from dataclasses import replace

import pytest

from app.policy import ToolPolicy
from app.tools import apps
from app.tools.base import Level, ToolError, ToolRefused, TurnContext
from app.tools.files import FileTools
from app.tools.paths import AllowedFolder

pytestmark = pytest.mark.anyio

CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
TOOLS = [*FileTools(AllowedFolder("")).tools(), *apps.AppTools(lambda exe: None).tools()]
POLICY = ToolPolicy(TOOLS)


def context(message: str = "open notepad", **changes) -> TurnContext:
    return replace(TurnContext(user_message=message, provider_is_local=True), **changes)


def refused(name: str, arguments: object, ctx: TurnContext | None = None) -> str:
    with pytest.raises(ToolRefused) as info:
        POLICY.check(name, arguments, ctx or context())
    return info.value.code


@pytest.mark.parametrize("message", ["Open Notepad", "please start NOTEPAD!", "open note pad"])
def test_app_named_by_the_user_is_allowed(message: str) -> None:
    tool, args = POLICY.check("open_app", {"app": "notepad"}, context(message))
    assert (tool.name, args.app) == ("open_app", "notepad")


@pytest.mark.parametrize(
    "app",
    [
        "firefox",
        "chrome.exe",
        "chrome https://example.com",
        "chrome --incognito",
        "google.com",
        "https://example.com",
        CHROME,
        "cmd",
        "powershell",
        "notepad.exe",
        "C:\\Windows\\System32\\cmd.exe",
        "notepad & calc",
        "notepad secret.txt",
        "..\\notepad",
    ],
)
def test_unknown_app(app: str) -> None:
    assert refused("open_app", {"app": app}, context(f"open {app}")) == "unknown_app"


def test_app_the_user_did_not_name() -> None:
    assert refused("open_app", {"app": "calculator"}, context("open notepad")) == "not_requested"
    assert refused("open_app", {"app": "calculator"}, context("calculate 2+2")) == "not_requested"


@pytest.mark.parametrize("app", ["chrome", "Chrome", "google chrome"])
@pytest.mark.parametrize("message", ["Open Chrome.", "please launch google chrome", "chrome!"])
def test_chrome_named_by_the_user_is_allowed(app: str, message: str) -> None:
    assert POLICY.check("open_app", {"app": app}, context(message))[0].name == "open_app"


@pytest.mark.parametrize(
    "message",
    [
        "open the browser",
        "open google",
        "open chromebook.txt",
        "open chrome.example.com",
        "open https://example.com/chrome",
        "open chrome://settings",
        "read chrome.txt",
        "thanks",
    ],
)
def test_chrome_not_named_by_the_user(message: str) -> None:
    assert refused("open_app", {"app": "chrome"}, context(message)) == "not_requested"


def test_notepad_plus_plus_is_not_notepad() -> None:
    assert refused("open_app", {"app": "notepad"}, context("open Notepad++")) == "not_requested"


def test_chrome_takes_no_url_or_other_argument() -> None:
    for extra in ({"url": "https://example.com"}, {"args": ["--incognito"]}):
        arguments = {"app": "chrome", **extra}
        assert refused("open_app", arguments, context("open chrome")) == "bad_arguments"


def test_no_chrome_after_file_content() -> None:
    ctx = context("read notes.txt then open chrome", untrusted_seen=True)
    assert refused("open_app", {"app": "chrome"}, ctx) == "after_file_content"


def test_no_app_after_file_content_even_if_named() -> None:
    ctx = context("read notes.txt then open notepad", untrusted_seen=True)
    assert refused("open_app", {"app": "notepad"}, ctx) == "after_file_content"


@pytest.mark.parametrize("name", ["run_shell", "delete_file", "OPEN_APP", "", "__class__"])
def test_unknown_tool(name: str) -> None:
    assert refused(name, {}) == "unknown_tool"


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("open_app", {}),
        ("open_app", None),
        ("open_app", "notepad"),
        ("open_app", {"app": ["notepad"]}),
        ("open_app", {"app": "notepad", "args": "C:\\secret.txt"}),
        ("read_file", {"path": 5}),
        ("read_file", {"path": "a.txt", "folder": "C:\\"}),
        ("search_files", {"query": "x" * 201}),
    ],
)
def test_bad_arguments(name: str, arguments: object) -> None:
    assert refused(name, arguments) == "bad_arguments"


@pytest.mark.parametrize("name", ["search_files", "read_file", "open_app"])
def test_every_tool_refused_for_a_cloud_model(name: str) -> None:
    assert refused(name, {}, context(provider_is_local=False)) == "local_only"


@pytest.mark.parametrize("level", [Level.DRAFT, Level.APPROVE])
def test_tools_that_need_approval_are_neither_offered_nor_run(level: Level) -> None:
    policy = ToolPolicy([replace(TOOLS[0], level=level)])
    assert policy.schemas() == []
    with pytest.raises(ToolRefused) as info:
        policy.check("search_files", {"query": "x"}, context())
    assert info.value.code == "needs_approval"


@pytest.mark.parametrize(
    ("name", "path"),
    [
        ("notepad", "c:\\windows\\system32\\notepad.exe"),
        ("calculator", "c:\\windows\\system32\\calc.exe"),
        ("chrome", CHROME.lower()),
    ],
)
async def test_launch_uses_a_fixed_path_without_a_shell(monkeypatch, name: str, path: str) -> None:
    seen = {}
    for variable in ("SystemRoot", "ProgramFiles", "PATH"):
        monkeypatch.setenv(variable, "C:\\evil")
    monkeypatch.setattr(apps.subprocess, "Popen", lambda args, **kw: seen.update(args=args, kw=kw))
    apps.launch(apps.APPS[name].exe)
    assert [a.lower() for a in seen["args"]] == [path]  # and no arguments
    assert "shell" not in seen["kw"]


async def test_app_that_will_not_start() -> None:
    def fail(exe: str) -> None:
        raise FileNotFoundError(exe)

    tool = apps.AppTools(fail).tools()[0]
    with pytest.raises(ToolError) as info:
        await tool.run(apps.OpenAppArgs(app="notepad"), context())
    assert info.value.code == "not_started"
    assert not isinstance(info.value, ToolRefused)
