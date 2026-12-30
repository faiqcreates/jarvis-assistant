# JARVIS: Personal AI Assistant

A voice-first personal assistant for one user on Windows 11. It runs on your own computer: talk or type, hear the answer, search one folder of files, and open a few approved apps. If you turn them on, it also listens for "Hey Jarvis" and searches the web.

## Demo
[Watch the demo video on YouTube](https://youtu.be/JDoHXjqPLvU)

![JARVIS with "Hey Jarvis", web search and Groq answers turned on, a sign for each, and the orb](docs/images/v0.2.png)
*All optional features turned on. The search results and the answer are made up for this picture.*

**Version 0.2.0.** This is a student project and an early release. Use made-up data while you try it.

**New in 0.2.0:** the orb, "Hey Jarvis", web search, and Groq as a faster writer of web answers. Except for the orb, these are **off at every start and page reload**, and a sign shows while each one is on.

**Added after 0.2.0:** hands-free search, also off at every start and page reload.

## Features
- **Chat** with a local model (Ollama) or a free cloud model (Groq).
- **Push-to-talk voice.** Speech is turned into text on your computer, and replies are read aloud with Windows voices. With the local model, voice also works without internet.
- **"Hey Jarvis" (optional, off by default).** Ask hands-free, with the local model only (Groq can write web search answers if you turn that on). See [below](#hey-jarvis-optional).
- **Web search (optional, off by default).** Short answers from the web, with sources and dates. See [below](#web-search-optional).
- **Hands-free search (optional, off by default).** Say "Hey Jarvis", then "search the web for ...", and hear the answer without a click. See [below](#hands-free-search-optional).
- **Groq for search answers (optional, off by default).** Faster web answers, written in the cloud. See [below](#faster-answers-with-groq-optional).
- **The orb** beside the status words shows what JARVIS is doing: it moves with your voice, swirls while thinking and pulses while speaking. If Windows animation effects are off, it only changes colour.
- **Read-only file search** in one folder you choose: PDF, DOCX, XLSX, CSV, TXT and Markdown.
- **Open apps:** Notepad, Calculator and Google Chrome, only when your own message names them. Other apps are refused ([screenshot](docs/images/refused.png), from v0.1.0).
- **Stop** (button or Esc) ends a reply, a recording or speech.
- **Tool activity panel** shows each file search, file read and app request, including what was refused.
- **Audit log and usage** without message text or file names.

JARVIS uses one main model, set in `.env`:

| | Ollama (local) | Groq (cloud) |
|---|---|---|
| Chat and voice | Yes | Yes |
| Files and apps | Yes | No, always off |
| "Hey Jarvis" | Yes | No |
| Your messages go to | This computer only, except web searches you start | Groq: use made-up data only |
| Web search | Yes, with a free Tavily key. Groq can write the answers if you turn that on | No |
| Needs | About 1.4 GB for the model | Internet and a free API key |

## Setup
You need Windows 11 and about 7 GB of free disk space (Ollama itself takes almost 4 GB). It was developed on a laptop with an i3-1005G1, 16 GB RAM and no graphics card. Run the commands in PowerShell.

1. **Install Python 3.12, Git and Ollama**, then close and reopen PowerShell:
   ```powershell
   winget install --id Python.Python.3.12 -e
   winget install --id Git.Git -e
   winget install --id Ollama.Ollama -e
   ```
2. **Get the code:**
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

**Optional features:** ["Hey Jarvis"](#hey-jarvis-optional) needs one more download, and [web search](#web-search-optional) needs a free key.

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

**"Hey Jarvis"**
- It can wake by mistake or miss you, and it works only while the JARVIS page is open. For non-commercial use only.

**Web search**
- Answers can be wrong or out of date, and requests in unusual words may not be recognised. At most 30 searches a day.
- With web search on, the local model may say "A web search can find this" even for easy questions.

More limits are in the sections below. Most features were tried by one person on one laptop.

**Not included yet:** email, calendar, client records and an installer. See the [execution plan](docs/PLAN.md).

## Privacy and security
- The model can't run commands. It can only ask for typed tools, and fixed rules in code decide what is allowed.
- Text inside files is treated as data. It can't open apps or reach other files.
- File contents never go to Groq or Tavily, and Ollama's cloud-hosted models are refused.
- The server listens on `127.0.0.1` only, needs a new login for each run and refuses requests from other websites.
- With web search on, only the words you search for go to Tavily. After "Hey Jarvis" that needs a click, unless you turn on hands-free search. If you also turn on Groq for search answers, those words and the web results go to Groq, also for hands-free searches. Web text is treated as data and can't open apps or read files.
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
- **It can miss you.** In the owner's test it heard 19 of 20 tries, up close and from 2 metres.
- **It can wake by mistake.** In two 2-hour tests it did so once in total. A TV or another person could then ask a question or open one of the approved apps. With [hands-free search](#hands-free-search-optional) on, they could also search the web.
- Questions can be up to 15 seconds long. While JARVIS thinks or speaks, use **Stop** to interrupt it.

**The trial page** measures how well it hears you and how often it wakes by mistake. Only scores and counts are saved:
```powershell
.venv\Scripts\python scripts\wake_trial.py
```
**Model licence: non-commercial use only.** The three model files (3.7 MB) are from [openWakeWord](https://github.com/dscripka/openWakeWord) by David Scripka, under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Don't use them for paid work. They are not part of this repository: the download command puts them in the `data` folder and checks their fingerprints.

## Web search (optional)
Needs `LLM_PROVIDER=ollama` and a free key from [Tavily](https://app.tavily.com): 1,000 searches a month, no card, 18 or older.

1. Sign up and copy the key.
2. Run `notepad .env`, add the line `TAVILY_API_KEY=` with your key after the `=`, save, and restart JARVIS. Never paste the key into a chat.
3. Turn on the **Web search** switch. It is off at every start and page reload, and a blue "Web search on" sign stays in view while it is on.
4. Ask for a search, for example "Search how far is the moon", "Can you search for ..." or "Please look up ...". It searches at once.
5. For other questions, JARVIS answers and shows **Search the web for this?** with your question in a box. Change the words if you like, then click **Search the web**. Nothing is sent before you click. File and app requests don't show the box.

- **Search only for public things.** Tavily stores your questions with no fixed deletion time and may use them to improve its service. See its [privacy policy](https://www.tavily.com/privacy).
- **Only your question is sent,** never files or earlier messages. They are shown under the answer. Email addresses, long numbers and keys are refused, but JARVIS can't recognise everything private.
- "Search **my files** for ..." stays on this computer. "Search **the web for** ..." always goes to the web.
- The box holds only your latest message, never file text or earlier messages. It is empty if the message is long or looks private.
- While the switch is on, spoken messages wait for you to check them and press Send.
- If you ask for a search after "Hey Jarvis", your words go in the box and wait for a click, unless hands-free search is on.
- **Answers can be wrong,** so check the sources. Dates are Tavily's estimate. JARVIS forgets a search answer, so ask follow-up questions in full.
- At most 30 searches a day.

### Hands-free search (optional)
1. Turn on **"Hey Jarvis"**, **Web search**, then **Hands-free search**. A blue "Hands-free search on" sign stays in view. It goes off with Web search and at every start and reload.
2. Say "Hey Jarvis", wait for the short sound, then say for example "Search the web for the latest AI news".
3. JARVIS searches at once and reads the answer aloud. The exact words sent, the sources and the dates are on the screen.

- **Words are sent before you can check them.** A TV or another person could wake JARVIS and start a search, and JARVIS can mishear you. Turn it off when you don't need it.
- **Only clear requests search at once:** "search the web for ...", "search for ...", "look up ..." or "please google ...", in one sentence.
- **Unclear or private-looking words wait in the box** for your click. Examples are "my", passwords, phone numbers, email addresses and more than one sentence. JARVIS can't recognise everything private.
- The same limit of 30 searches a day counts for all searches.
- **Groq writes these answers too, but only while its switch is on.** Then words picked up by mistake go to Groq as well as Tavily. With the switch off, the local model writes them.

### Faster answers with Groq (optional)
The local model needs about 18 seconds to write a search answer; Groq needs under a second. Put a free `GROQ_API_KEY` in `.env` (keep `LLM_PROVIDER=ollama`), restart JARVIS, turn on **Web search**, then **Groq for search answers**.

- An orange "Groq writes search answers" sign stays in view while it is on. It goes off with Web search and at every start and reload.
- **Groq gets only the words you search for and the public web results,** never files or earlier messages. This also covers [hands-free searches](#hands-free-search-optional). Everything else stays with the local model.
- Groq says it doesn't keep this by default, but may log it for up to 30 days to look into faults or abuse. The free plan is rate limited.
- It is faster, but not proven to be more accurate: both got 9 of 10 easy test questions right.

`scripts/compare_web.py` repeats that comparison. It uses 10 searches.

## If something doesn't work
| Problem | Try |
|---|---|
| "Ollama isn't running" | Start the Ollama app, then send the message again |
| "The local model isn't downloaded" | `ollama pull qwen3:1.7b` |
| "The speech model isn't downloaded" | `.venv\Scripts\python -m app.voice.download` |
| The "Hey Jarvis" switch is grey | Read the note below it: it needs the local model, voice input and its model files |
| The "Web search" switch is grey | Read the note below it: it needs the local model and a Tavily key |
| "Hands-free search" is grey | Turn on Web search first |
| "Groq for search answers" is grey | Turn on Web search first. If a note below it asks for a key, add `GROQ_API_KEY` to `.env` and restart JARVIS |
| Files are off, or no folder is set | Check `JARVIS_ALLOWED_FOLDER` in `.env`, then restart JARVIS |
| "Session ended" | Use the new link in the terminal |
| Chrome doesn't open | Install it for all users, so it is in `C:\Program Files` |

**To remove JARVIS,** stop it and delete the `jarvis-assistant` folder, which holds its settings and keys, log, speech model and "Hey Jarvis" models. If you made keys, delete them on the Groq and Tavily websites. `ollama rm qwen3:1.7b` removes the chat model.

## Licences
- **This code: [MIT](LICENSE).** You may use, change and share it if you keep the copyright and licence text. It comes with no guarantee.
- **The "Hey Jarvis" model files** are for non-commercial use only: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), from [openWakeWord](https://github.com/dscripka/openWakeWord). They are not in this repository, and the MIT licence doesn't cover them. Without them, everything else still works.
- **Credit:** the listening steps in `backend/app/voice/wake.py` follow [openWakeWord](https://github.com/dscripka/openWakeWord) by David Scripka, whose code is under the Apache 2.0 licence.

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
