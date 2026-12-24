# JARVIS: Personal AI Executive Assistant

A voice-first desktop assistant for Windows 11 that answers questions, reads approved files, summarizes email and calendar, and acts only with your permission.

> **Status:** Phase 3 (files and apps). Typed or push-to-talk chat with Groq or a local Ollama model, spoken replies, and, with the local model only, read-only file search in one folder and opening Notepad, Calculator or Google Chrome. No email yet.

## Principles
- Read-only by default. Access is limited to allow-listed folders and apps.
- Nothing is sent, deleted or changed without your approval.
- The model never runs shell commands. It requests typed tools that a policy layer checks.
- Email, web pages and documents are untrusted input.
- Every access and action is logged.

## MVP (v0.1)
- [x] Typed chat with a hosted or local model
- [x] Push-to-talk speech input and spoken replies, with a stop button
- [x] Read-only search of one test folder
- [x] Audit log and tool activity panel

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

For voice input, also install the speech packages (about 92 MB) and the speech model (486 MB):
```powershell
.venv\Scripts\python -m pip install -e ".[dev,voice]"
.venv\Scripts\python -m app.voice.download
```
Without them, typed chat still works.

Always install with `.venv\Scripts\python -m pip`, never the global `pip`.

## Run it
1. Copy `.env.example` to `.env`. Open `.env` in your editor and set your own values. Never paste keys into a chat.
   - **Groq (cloud, synthetic data only):** create a free key at https://console.groq.com/keys and put it in `GROQ_API_KEY`. No billing details are needed.
   - **Ollama (local, for private data):** install it with `winget install --id Ollama.Ollama -e`, run `ollama pull qwen3:1.7b`, then set `LLM_PROVIDER=ollama`.
2. Start JARVIS:
   ```powershell
   .venv\Scripts\python -m app
   ```
   Your browser opens the chat. The terminal shows a login link that only works for this run. Don't share it.
3. Chat. **Stop** (or Esc) cancels a reply in progress, **New chat** forgets the conversation, and the **Log** tab shows usage and the audit log.
4. Talk: hold **Hold to talk** (or hold Space while it is focused), wait for **Listening**, speak, then release.
   - With Groq, the text waits in the message box so you can check it before it goes to the cloud. With Ollama, it is sent straight away.
   - Replies to spoken messages are read aloud. Turn this off with **Speak replies**. Stop and Esc also stop recording and speech.
5. Files and apps (local model only): in `.env`, set `LLM_PROVIDER=ollama` and `JARVIS_ALLOWED_FOLDER=C:\JarvisTest`, then restart JARVIS. Try "Summarize notes.txt", "Which file mentions the budget?" or "Open Notepad". **Tool activity** shows each step and anything refused.
6. Press Ctrl+C in the terminal to stop JARVIS.

### What to expect
- The badge at the top shows where your messages go: "Cloud (Groq): synthetic data only" or "Local (Ollama)". With Groq, don't type private details.
- Groq's free plan is rate limited (for `openai/gpt-oss-20b` in December 2026: 100 requests a day, 8,000 tokens a minute; check yours at https://console.groq.com/settings/limits). JARVIS shows when to try again.
- The audit log (`data/jarvis.db`) stores metadata only: time, provider, model, result, token counts and timing. It never stores message text.
- Conversations live in memory only and are gone when JARVIS stops.

### Files and apps
- Reads PDF, DOCX, XLSX, CSV, TXT and Markdown inside the one allowed folder, up to 10 MB per file. Nothing is ever changed or deleted.
- Only the start of a long file is read (about 6,000 characters, 8,000 per message). The panel says when text was cut. Scanned PDFs have no text to read.
- Shortcuts, junctions and hard links in the folder are refused, because they can lead outside it.
- Apps: Notepad, Calculator and Google Chrome only, and only when your own message names them. They can't be opened in a message that has already looked at files.
- With Groq these tools are off, so file contents never go to the cloud. Ollama's cloud-hosted models are refused too.
- Chrome opens as it would from its icon, so it may restore your last tabs. JARVIS can't choose a web page or see what's in Chrome. It must be the normal install in `C:\Program Files`.
- What JARVIS says about opening an app comes from the actual result, not from the model. Any other app gets "not allowed" and the list of allowed apps.
- The local model is small and can misread a file. The Tool activity panel shows what was really read or opened.

### Voice
- English only, up to 30 seconds per recording. On an i3-1005G1, transcription takes about 3 to 4 seconds; the first one after starting also loads the model (about 2 s).
- Speech is turned into text on this computer. Audio is never saved, and neither audio nor transcripts go in the audit log.
- Only voices installed in Windows are used. Edge's "Online (Natural)" voices are skipped because they send text to the cloud.
- Stop drops a transcription at once, but the CPU may stay busy for a few seconds while the current pass ends.
- If transcription is too slow, set `STT_MODEL=base.en` in `.env` and run the download again (148 MB). Compare speeds with `.venv\Scripts\python scripts\measure_stt.py`.

### Security
- Listens on `127.0.0.1` only. Other devices on your network can't reach it.
- Each run has a random login token. The page swaps it for an HttpOnly, SameSite=Strict cookie.
- Requests with an unexpected Host or Origin header are refused, which blocks other websites and DNS rebinding.
- Ollama must be on this computer; any other `OLLAMA_URL` is rejected.

## Checks
```powershell
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
```
GitHub Actions runs the same checks on Windows for every pull request. Tests use fake model responses, so they need no API key, no internet and no Ollama.

## Documents
- [Master plan](docs/CLAUDE_CODE_MASTER_PLAN.md)
- [Decisions](docs/DECISIONS.md)
- [Execution plan](docs/PLAN.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security model](SECURITY.md)
