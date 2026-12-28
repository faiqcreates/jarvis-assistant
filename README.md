# JARVIS: Personal AI Assistant

A voice-first personal assistant for one user on Windows 11. It runs on your own computer: talk or type, hear the answer, search one folder of files, and open a few approved apps.

![JARVIS opens Notepad, then refuses Firefox because it is not an allowed app](docs/images/refused.png)

**Version 0.1.0.** This is a student project and an early release. Use made-up data while you try it.

## Features
- **Chat** with a local model (Ollama) or a free cloud model (Groq).
- **Push-to-talk voice.** Speech is turned into text on your computer, and replies are read aloud with Windows voices. With the local model, voice also works without internet.
- **"Hey Jarvis" (optional, off by default).** Ask hands-free, with the local model only. See [below](#hey-jarvis-optional).
- **The orb** beside the status words shows what JARVIS is doing: it moves with your voice, swirls while thinking and pulses while speaking. If Windows animation effects are off, it only changes colour.
- **Read-only file search** in one folder you choose: PDF, DOCX, XLSX, CSV, TXT and Markdown.
- **Open apps:** Notepad, Calculator and Google Chrome, only when your own message names them.
- **Stop** (button or Esc) ends a reply, a recording or speech.
- **Tool activity panel** shows each file search, file read and app request, including what was refused.
- **Audit log and usage** without message text or file names.

| | Ollama (local) | Groq (cloud) |
|---|---|---|
| Chat and voice | Yes | Yes |
| Files and apps | Yes | No, always off |
| Your messages go to | This computer only | Groq: use made-up data only |
| Needs | About 1.4 GB for the model | Internet and a free API key |

## Setup
You need Windows 11 and about 7 GB of free disk space (Ollama itself takes almost 4 GB). It was developed on a laptop with an i3-1005G1, 16 GB RAM and no graphics card. Run the commands in PowerShell.

1. **Install Python 3.12, Git and Ollama**, then close and reopen PowerShell:
   ```powershell
   winget install --id Python.Python.3.12 -e
   winget install --id Git.Git -e
   winget install --id Ollama.Ollama -e
   ```
2. **Get the code** (while the repository is private, you need access to it):
   ```powershell
   git clone https://github.com/faiqcreates/jarvis-assistant.git
   cd jarvis-assistant
   ```
3. **Install JARVIS** in its own environment:
   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install -e ".[voice]"
   ```
4. **Download the models** (486 MB for speech, 1.4 GB for chat):
   ```powershell
   .venv\Scripts\python -m app.voice.download
   ollama pull qwen3:1.7b
   ```
5. **Create the settings file and the folder JARVIS may read:**
   ```powershell
   Copy-Item .env.example .env
   New-Item -ItemType Directory -Force C:\JarvisTest
   notepad .env
   ```
   In `.env`, change `LLM_PROVIDER=groq` to `LLM_PROVIDER=ollama`, then save.
6. **Start it:**
   ```powershell
   .venv\Scripts\python -m app
   ```
   Your browser opens JARVIS. The link in the terminal is your login for this run, so don't share it. Press Ctrl+C in the terminal to stop.

**Without voice:** use `pip install -e .` in step 3 and skip the speech download.

**With Groq instead:** keep `LLM_PROVIDER=groq` and put a free key from https://console.groq.com/keys in `GROQ_API_KEY`. No billing details are needed. Never paste the key into a chat or commit `.env`.

## Using it
- **Type** a message and press Enter.
- **Talk:** hold **Hold to talk**, wait for **Listening**, speak, then release. With Ollama the text is sent at once; with Groq it waits so you can check it first.
- **Files:** put some made-up files in `C:\JarvisTest`, then try "Summarize notes.txt" or "Which file mentions the budget?".
- **Apps:** "Open Notepad", "Open Calculator" or "Open Chrome".
- **New chat** forgets the conversation. **Speak replies** turns the voice on or off. The **Log** tab shows usage and the audit log.

## Limits
**Model**
- `qwen3:1.7b` is small. It can be wrong, misread a file or misunderstand a request, so check anything important.
- What JARVIS says about opening an app comes from the actual result. In longer or mixed requests, false claims are found by their English wording, so trust the Tool activity panel over the reply.
- Groq's free plan is rate limited. JARVIS tells you when to try again.

**Files**
- Up to 10 MB per file. Only the start of a long file is read: about 6,000 characters, and 8,000 per message.
- Scanned PDFs, password-protected files, shortcuts and linked folders can't be read.
- JARVIS never changes, creates or deletes your files.

**Apps**
- Only the three listed apps. They can't be opened in a message that has already looked at files.
- Chrome must be installed in `C:\Program Files` and may restore your last tabs. JARVIS can't open websites or see what is in Chrome.

**Voice**
- English only, up to 30 seconds per recording. Transcription takes about 3 to 4 seconds on the laptop above.
- In the owner's test, 10 out of 10 spoken sentences were right, and spoken replies and use without Wi-Fi worked. That is one person and a small test, not an accuracy measurement.
- If it is too slow, set `STT_MODEL=base.en` in `.env` and repeat the speech download.

**Not included yet:** email, calendar, client records and an installer. See the [execution plan](docs/PLAN.md).

## Privacy and security
- The model can't run commands. It can only ask for typed tools, and fixed rules in code decide what is allowed.
- Text inside files is treated as data. It can't open apps or reach other files.
- File contents never go to Groq, and Ollama's cloud-hosted models are refused.
- The server listens on `127.0.0.1` only, needs a new login for each run and refuses requests from other websites.
- Conversations and tool activity stay in memory and are gone when JARVIS stops. Audio is never saved. The microphone is open only while you hold Talk or while "Hey Jarvis" is on. The audit log in `data\jarvis.db` holds only times, results and token counts.

More in the [security model](SECURITY.md).

## "Hey Jarvis" (optional)
Needs voice input and `LLM_PROVIDER=ollama`. Download the model files once (3.7 MB), then restart JARVIS:
```powershell
.venv\Scripts\python -m app.voice.wake
```
1. Turn on the **"Hey Jarvis"** switch. It is off at every start and page reload.
2. Say "Hey Jarvis", **wait for the short sound**, then ask your question.
3. JARVIS answers after about 1.5 seconds of quiet, then waits for its name again.

- **While it is on, the microphone stays open.** A red "Microphone on" sign is always in view. Turning the switch off closes the microphone at once. Turn it off for private conversations.
- It turns itself off after 30 minutes without a question. Keep the JARVIS page open, or it stops.
- **No files hands-free.** JARVIS can't search or read files, or see its earlier answers that used them. Hold to talk or type for that.
- **It can wake by mistake.** In a 2-hour test it did so once, which was exactly the limit. A TV or another person could then ask a question or open one of the approved apps.
- Questions can be up to 15 seconds long. While JARVIS thinks or speaks, use **Stop** to interrupt it.

**The trial page** measures how well it hears you and how often it wakes by mistake. Only scores and counts are saved:
```powershell
.venv\Scripts\python scripts\wake_trial.py
```
**Licence: non-commercial use only.** The three model files (3.7 MB) are from [openWakeWord](https://github.com/dscripka/openWakeWord) by David Scripka, under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Don't use them for paid work. They are not part of this repository: the download command puts them in the `data` folder and checks their fingerprints.

## If something doesn't work
| Problem | Try |
|---|---|
| "Ollama isn't running" | Start the Ollama app, then send the message again |
| "The local model isn't downloaded" | `ollama pull qwen3:1.7b` |
| "The speech model isn't downloaded" | `.venv\Scripts\python -m app.voice.download` |
| The "Hey Jarvis" switch is grey | Read the note below it: it needs the local model, voice input and its model files |
| Files are off, or no folder is set | Check `JARVIS_ALLOWED_FOLDER` in `.env`, then restart JARVIS |
| "Session ended" | Use the new link in the terminal |
| Chrome doesn't open | Install it for all users, so it is in `C:\Program Files` |

**To remove JARVIS,** stop it and delete the `jarvis-assistant` folder, which holds its settings, log and speech model. `ollama rm qwen3:1.7b` removes the chat model.

## Development
Built with Python 3.12, FastAPI, SQLite, faster-whisper and plain HTML, CSS and JavaScript.

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
```
Tests use fake model responses, so they need no API key, internet or Ollama. GitHub Actions runs the same checks for every pull request.

[Decisions](docs/DECISIONS.md) · [Architecture](docs/ARCHITECTURE.md) · [Master plan](docs/CLAUDE_CODE_MASTER_PLAN.md)
