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

### Doc conflicts resolved
- `CLAUDE.md` named `docs/PLAN.md` as source of truth; the master plan takes priority (noted in `CLAUDE.md`).
- Branch names follow the master plan (`phase-N-name`), not `feat/...` from `PLAN.md`.
- Defender alerts are Phase 8 (master plan), not an optional extra.
