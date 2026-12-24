# Decisions

Document priority: `SECURITY.md` first, then `docs/CLAUDE_CODE_MASTER_PLAN.md`, then the other docs.

## Phase 0 (2026-12-24)

### Confirmed defaults
| Topic | Decision |
|---|---|
| Language | English first, Urdu later |
| Email and calendar | Gmail and Google Calendar |
| Client records | Local SQLite, synthetic data |
| Model | Groq free plan for development (synthetic data); Ollama locally for private data. Swappable, set in `.env` |
| API budget | Zero. No billing details anywhere |
| Speech to text | faster-whisper `small`, CPU, int8. Speed to be measured in Phase 2 |
| Text to speech | Windows built-in voices (Microsoft David, Zira; en-US) |
| UI | Plain HTML, CSS and JavaScript served by FastAPI |
| Allowed folder | `C:\JarvisTest` (created in Phase 3) |

### Setup
| Topic | Decision |
|---|---|
| Python | 3.12 (installed alongside the existing 3.15). Wider library support, e.g. faster-whisper |
| Packages | Installed only with `.venv\Scripts\python -m pip` |
| Build / lint / test | setuptools, ruff, pytest. Package found under `backend/` so `import app` works |
| CI | GitHub Actions on `windows-latest`, Python 3.12, no secrets, read-only token |
| Repo | Private GitHub repo. Branch per phase: `phase-N-name`. PRs are merged by the owner only |
| Git identity | Repo-local, GitHub no-reply email |
| Ollama | Installed in Phase 1 |

### Machine
Intel Core i3-1005G1 (2 cores, 4 threads), 16 GB RAM, Intel UHD graphics (no usable GPU), about 26 GB free.
Risk: Whisper `small` and Ollama models will be slow on this CPU. Measure in Phases 2 and 4 before committing to sizes.

### Doc conflicts resolved (Phase 0)
- `CLAUDE.md` named `docs/PLAN.md` as source of truth; the master plan takes priority (noted in `CLAUDE.md`).
- Branch names follow the master plan (`phase-N-name`), not `feat/...` from `PLAN.md`.
- Defender alerts are Phase 8 (master plan), not an optional extra.

## Phase 1 (2026-12-24)

### Models
| Topic | Decision |
|---|---|
| Groq model | `openai/gpt-oss-20b`, set by `GROQ_MODEL` in `.env`. `llama-3.1-8b-instant` was deprecated for free and developer tiers on 2026-08-16 (Groq deprecations page), and is absent from this account's model list; Groq names `openai/gpt-oss-20b` as its replacement |
| Model check | Before the first chat, JARVIS confirms `GROQ_MODEL` is in Groq's live model list and refuses with a clear message if not |
| Groq free limits seen | `openai/gpt-oss-20b`: 100 requests/day, 8,000 tokens/minute (from response headers, Dec 2026) |
| Reasoning | `reasoning_effort: low` for `openai/gpt-oss-*` models, so answers are fast and fit the 1,024-token reply cap |
| Ollama model | `qwen3:1.7b`, thinking off (`think: false`). `qwen3:4b` only if answers aren't good enough |
| Ollama speed | Measured on the i3-1005G1 with Ollama 0.40.25: replies at 17-19 tokens/s, prompt reading at 115-120 tokens/s, about 2 s per short answer through JARVIS. The first request also loads the model (about 2.3 s). Answers are short and basic but sensible; `qwen3:4b` is not pulled |
| Ollama binding | Listens on 127.0.0.1:11434 only (checked); `OLLAMA_HOST` is not set |
| Ollama missing model | `/api/chat` returns HTTP 404 `model '<name>' not found` (checked on the real server), which JARVIS turns into "Run: ollama pull <name>" |

### Design
| Topic | Decision |
|---|---|
| HTTP client | `httpx` directly for both providers (no SDKs); tests use `httpx.MockTransport` and `httpx.ASGITransport` |
| Test client | Not Starlette's `TestClient`: in Starlette 1.11 it warns that `httpx` support is deprecated in favour of a new `httpx2` package. Using httpx's ASGI transport avoids a new dependency |
| Provider choice | `LLM_PROVIDER` in `.env` only; no switch in the page. A badge always shows where messages go |
| Privacy rule | Requests marked private are refused by any non-local provider. Phase 1 chat is treated as synthetic data |
| Audit log | SQLite, metadata only (no message text). Usage counted per UTC day |
| Conversations | In memory only, last 20 messages / 16,000 characters |
| Replies | Not streamed in Phase 1 |
| Login | Random token per run, printed once in the terminal link, swapped for an HttpOnly SameSite=Strict cookie. The uvicorn access log is off so the token isn't printed again |
| Access checks | Host must be `127.0.0.1:<port>` or `localhost:<port>`; Origin must match when present and is required for POST |
| Errors | Clear messages for no internet, invalid key, rate limit (with `retry-after`), timeouts, server errors, Ollama not running and model not downloaded. No automatic retries |

## Phase 2 (2026-12-24)

| Topic | Decision |
|---|---|
| Speech model | faster-whisper 1.2.1, `small.en` (English-only `small`), CPU, int8, 2 threads, beam size 5. `base.en` can be set with `STT_MODEL` but isn't downloaded |
| Speed limit | A sentence of about 6 s must be transcribed in 5 s or less once the model is loaded |
| Measured on the i3-1005G1 | 5.5 s of audio, median of 3 runs: 3.3 s (2 threads, beam 1), 3.4 s (2, beam 5), 3.4 s (4, beam 1), 3.6 s (4, beam 5). Beam 1: 2.4 s of audio took 3.5 s, 12.8 s took 3.3 s. Load about 2 s. Peak memory 798 MB. Audio was a Windows voice, so this shows speed, not accuracy for a real voice |
| Dependency | `faster-whisper` in an optional `voice` extra (17 packages, about 92 MB). CI doesn't install it; tests use a fake transcriber |
| Model download | Only by `python -m app.voice.download`, pinned to an exact revision, into `data/models/`. JARVIS never downloads at runtime |
| Audio format | The page sends raw 16 kHz 16-bit PCM, at most 30 s, so the server never decodes media files |
| After talking | Cloud model: the text waits for review. Local model: sent at once, unless a message was already half typed |
| Spoken replies | Browser `speechSynthesis`, only voices with `localService` true and no "Online" in the name. Only for spoken messages, with a switch |
| Stop | Silences speech and closes the microphone in the page first, then calls `/api/stop`. A running Whisper pass can't be interrupted; its result is dropped |
| Bug fixed from Phase 1 | Stop pressed while a reply was arriving showed "Unexpected response (HTTP 200)" instead of "Stopped" |

### Voice review by the owner (2026-12-24)
| Check | Result |
|---|---|
| Real voice | The sentences spoken were heard correctly. How many was not recorded |
| Spoken replies | Worked |
| Stop during speech | Worked |
| All 10 test sentences | **Not completed** |
| Wi-Fi off test | **Not done** |
| Delay after releasing the button | Not recorded |

The master plan's "Done when" for this phase (10 test sentences reviewed, stop works during speech) is therefore only partly met: stop is confirmed, the 10-sentence review is still open.
