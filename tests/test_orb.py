"""The orb: the page includes it, and it adds no new access. Movement is checked in a browser."""

import re

import pytest

from app.main import FRONTEND_DIR
from app.security import SECURITY_HEADERS
from conftest import FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio


def read(name: str) -> str:
    return (FRONTEND_DIR / name).read_text(encoding="utf-8")


async def test_page_has_orb_beside_status_words(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        page = (await client.get("/")).text
        script = await client.get("/static/orb.js")
    # Hidden from screen readers, because the words next to it say the same thing.
    assert '<div id="orb" class="orb" data-phase="ready" aria-hidden="true"></div>' in page
    assert 'id="state" class="state" role="status"' in page
    assert page.index("/static/orb.js") < page.index("/static/app.js")
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]


async def test_page_with_orb_still_needs_login(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        r = await client.get("/")
    assert r.status_code == 401
    assert 'id="orb"' not in r.text


async def test_security_rules_unchanged(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        r = await client.get("/")
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'; style-src 'self';" in csp
    assert "unsafe" not in csp
    assert SECURITY_HEADERS["Permissions-Policy"].startswith("microphone=(self),")
    assert "style=" not in r.text  # inline styles would be blocked by these rules


def test_orb_opens_no_microphone_and_sends_nothing() -> None:
    orb = read("orb.js")
    for name in ("getUserMedia", "fetch", "XMLHttpRequest", "WebSocket", "sendBeacon", "http"):
        assert name not in orb
    assert "innerHTML" not in orb
    assert read("voice.js").count("getUserMedia") == 1


def test_every_state_has_a_look() -> None:
    labels = re.search(r"const LABELS = \{(.*?)\};", read("app.js"), re.S)
    assert labels
    states = set(re.findall(r"^\s*(\w+):", labels.group(1), re.M))
    styled = set(re.findall(r'\.orb\[data-phase="(\w+)"\]', read("styles.css")))
    # Ready and opening keep the basic look: dim and still.
    assert states - styled == {"ready", "opening"}
    assert styled <= states


def test_orb_is_still_when_animations_are_off() -> None:
    css = read("styles.css")
    block = css[css.index("@media (prefers-reduced-motion: reduce)") :]
    assert "animation: none" in block
    assert "transform: none" in block
