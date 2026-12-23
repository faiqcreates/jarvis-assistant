# JARVIS: Personal AI Executive Assistant

A voice-first desktop assistant for Windows 11 that answers questions, reads approved files, summarizes email and calendar, and acts only with your permission.

> **Status:** Phase 0 (project setup). No application features yet.

## Principles
- Read-only by default. Access is limited to allow-listed folders and apps.
- Nothing is sent, deleted or changed without your approval.
- The model never runs shell commands. It requests typed tools that a policy layer checks.
- Email, web pages and documents are untrusted input.
- Every access and action is logged.

## MVP (v0.1)
- [ ] Typed chat with a hosted model
- [ ] Push-to-talk speech input and spoken replies, with a stop button
- [ ] Read-only search of one test folder
- [ ] Tool activity panel and audit log

## Stack
| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI |
| UI | Local web page first, desktop wrapper later |
| Model | Groq free plan or local Ollama, behind a swappable interface |
| Speech | faster-whisper (local), Windows built-in voices |
| Storage | SQLite |

## Development setup (Windows, PowerShell)
Requires Python 3.12 (`winget install --id Python.Python.3.12 -e`).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[dev]"
```

Always install with `.venv\Scripts\python -m pip`, never the global `pip`.

## Checks
```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
```
GitHub Actions runs the same checks on Windows for every pull request. It uses no API keys.

## Documents
- [Master plan](docs/CLAUDE_CODE_MASTER_PLAN.md)
- [Decisions](docs/DECISIONS.md)
- [Execution plan](docs/PLAN.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security model](SECURITY.md)
