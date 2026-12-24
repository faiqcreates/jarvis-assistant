"""Local server access control: token, cookie, Host and Origin checks, headers."""

import pytest

from app.security import AUTH_COOKIE, SID_COOKIE, AccessPolicy
from conftest import TOKEN, FakeProvider, build_app, open_client

pytestmark = pytest.mark.anyio


async def test_api_requires_session(tmp_path) -> None:
    app, audit = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        r = await client.get("/api/status")
    assert r.status_code == 401
    assert r.json()["code"] == "unauthorized"
    assert audit.recent()[0]["detail"] == "no_session"


async def test_page_without_token_shows_help_not_app(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        r = await client.get("/")
    assert r.status_code == 401
    assert "link printed in the terminal" in r.text


async def test_wrong_token_refused_and_sets_no_cookie(tmp_path) -> None:
    app, audit = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        r = await client.get("/?t=" + "x" * 43)
        assert r.status_code == 401
        assert AUTH_COOKIE not in client.cookies
        assert (await client.get("/api/status")).status_code == 401
    assert any(e["detail"] == "bad_token" for e in audit.recent())


async def test_correct_token_sets_strict_httponly_cookies_and_strips_url(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        r = await client.get(f"/?t={TOKEN}")
        assert r.status_code == 303
        assert r.headers["location"] == "/"
        set_cookie = ",".join(r.headers.get_list("set-cookie")).lower()
        assert "httponly" in set_cookie
        assert "samesite=strict" in set_cookie
        assert SID_COOKIE in client.cookies
        assert (await client.get("/api/status")).status_code == 200
        page = await client.get("/")
        assert page.status_code == 200
        assert "<title>JARVIS</title>" in page.text


async def test_forged_cookie_refused(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app, login=False) as client:
        client.cookies.set(AUTH_COOKIE, "forged-" + "a" * 40)
        client.cookies.set(SID_COOKIE, "abc")
        assert (await client.get("/api/status")).status_code == 401


@pytest.mark.parametrize(
    "host", ["evil.example", "evil.example:8765", "127.0.0.1:9999", "0.0.0.0:8765"]
)
async def test_wrong_host_header_refused(tmp_path, host: str) -> None:
    """Blocks DNS rebinding: a site whose name resolves to 127.0.0.1."""
    app, audit = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        r = await client.get("/api/status", headers={"Host": host})
    assert r.status_code == 403
    assert audit.recent()[0]["detail"] == "bad_host"


async def test_localhost_host_allowed(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        r = await client.get(
            "/api/status", headers={"Host": "localhost:8765", "Origin": "http://localhost:8765"}
        )
    assert r.status_code == 200


async def test_foreign_origin_refused_even_with_valid_cookie(tmp_path) -> None:
    provider = FakeProvider()
    app, audit = build_app(tmp_path, provider)
    async with open_client(app) as client:
        r = await client.post(
            "/api/chat", json={"message": "hi"}, headers={"Origin": "https://evil.example"}
        )
    assert r.status_code == 403
    assert provider.calls == []
    assert audit.recent()[0]["detail"] == "bad_origin"


async def test_post_without_origin_refused(tmp_path) -> None:
    provider = FakeProvider()
    app, audit = build_app(tmp_path, provider)
    async with open_client(app, origin=None) as client:
        r = await client.post("/api/chat", json={"message": "hi"})
    assert r.status_code == 403
    assert provider.calls == []
    assert audit.recent()[0]["detail"] == "missing_origin"


async def test_security_headers_present(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        for path in ("/", "/api/status", "/static/app.js"):
            r = await client.get(path)
            assert r.status_code == 200, path
            csp = r.headers["content-security-policy"]
            assert "script-src 'self'" in csp
            assert "frame-ancestors 'none'" in csp
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["referrer-policy"] == "no-referrer"


async def test_api_docs_disabled(tmp_path) -> None:
    app, _ = build_app(tmp_path, FakeProvider())
    async with open_client(app) as client:
        for path in ("/docs", "/openapi.json", "/redoc"):
            assert (await client.get(path)).status_code == 404


def test_short_token_rejected() -> None:
    with pytest.raises(ValueError):
        AccessPolicy("short", 8765)
