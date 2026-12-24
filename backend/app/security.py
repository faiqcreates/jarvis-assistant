"""Local-only access control.

- The server binds to 127.0.0.1 (see __main__.py).
- Host header must be 127.0.0.1:<port> or localhost:<port> (blocks DNS rebinding).
- Origin, when present, must be our own page; state-changing requests must send it.
- A random session token is printed once in the terminal link; the page swaps it for an
  HttpOnly, SameSite=Strict cookie. Every /api call needs that cookie.
"""

import secrets
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from app.session import Session

AUTH_COOKIE = "jarvis_auth"
SID_COOKIE = "jarvis_sid"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

LOGIN_HELP = (
    "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>JARVIS</title></head>"
    "<body><h1>JARVIS</h1><p>Open JARVIS using the link printed in the terminal "
    "where you started it.</p></body></html>"
)


class ApiError(Exception):
    """An error returned to the page as {status, code, message, retry_after}."""

    def __init__(
        self, status: int, code: str, message: str, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def error_response(err: ApiError) -> JSONResponse:
    headers = {}
    if err.retry_after is not None:
        headers["Retry-After"] = f"{max(0, round(err.retry_after))}"
    return JSONResponse(
        {
            "status": "error",
            "code": err.code,
            "message": err.message,
            "retry_after": err.retry_after,
        },
        status_code=err.status,
        headers=headers,
    )


class AccessPolicy:
    def __init__(self, token: str, port: int) -> None:
        if len(token) < 32:
            raise ValueError("session token is too short")
        self._token = token
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.allowed_origins = {f"http://{host}" for host in self.allowed_hosts}

    def token_ok(self, value: str | None) -> bool:
        if not value:
            return False
        return secrets.compare_digest(value.encode(), self._token.encode())


def install_security(app: FastAPI) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        policy: AccessPolicy = request.app.state.policy
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        reason = None
        if host not in policy.allowed_hosts:
            reason = "bad_host"
        elif origin is not None and origin not in policy.allowed_origins:
            reason = "bad_origin"
        elif request.method in UNSAFE_METHODS and origin is None:
            reason = "missing_origin"
        if reason:
            request.app.state.audit.record("access_denied", "refused", detail=reason)
            response: Response = JSONResponse(
                {"status": "error", "code": "forbidden", "message": "Request refused."},
                status_code=403,
            )
        else:
            response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response


def require_session(request: Request) -> Session:
    """FastAPI dependency for /api routes: valid cookie or 401."""
    policy: AccessPolicy = request.app.state.policy
    sid = request.cookies.get(SID_COOKIE)
    if not policy.token_ok(request.cookies.get(AUTH_COOKIE)) or not sid:
        request.app.state.audit.record("access_denied", "refused", detail="no_session")
        raise ApiError(401, "unauthorized", "Open JARVIS using the link in the terminal.")
    return request.app.state.sessions.get(sid)


# Use as a parameter type: `session: SessionDep`.
SessionDep = Annotated[Session, Depends(require_session)]
