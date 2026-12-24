"""Start JARVIS: `.venv\\Scripts\\python -m app`."""

import secrets
import sys
import threading
import webbrowser

import uvicorn
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app

HOST = "127.0.0.1"  # fixed: never listen on other network interfaces


def main() -> int:
    try:
        settings = Settings()
    except ValidationError as err:
        print("JARVIS can't start: a setting in .env is invalid.", file=sys.stderr)
        for e in err.errors():
            field = ".".join(str(p) for p in e["loc"]).upper()
            print(f"  {field}: {e['msg']}", file=sys.stderr)
        return 2

    token = secrets.token_urlsafe(32)
    app = create_app(settings, token=token)
    url = f"http://{HOST}:{settings.jarvis_port}/?t={token}"

    provider = settings.llm_provider
    model = settings.groq_model if provider == "groq" else settings.ollama_model
    print(f"JARVIS starting with {provider} ({model}).")
    if provider == "groq":
        print("Cloud model: use synthetic data only.")
    print(f"Open: {url}")
    print("This link is your login for this run. Don't share it. Press Ctrl+C to stop.")

    threading.Timer(1.5, webbrowser.open, args=[url]).start()
    # access_log=False: the access log would print the login link's token.
    uvicorn.run(
        app,
        host=HOST,
        port=settings.jarvis_port,
        access_log=False,
        server_header=False,
        log_level="warning",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
