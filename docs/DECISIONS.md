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
| Repo | Private GitHub repo at first (see "Going public"). Branch per phase: `phase-N-name`. PRs are merged by the owner only |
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

### Voice review by the owner (2026-12-24, updated 2026-12-25)
| Check | Result |
|---|---|
| Real voice | Worked: the sentences spoken were heard correctly |
| Spoken replies | Worked |
| Stop during speech | Worked |
| Wi-Fi off test | **Passed**: voice also worked with Wi-Fi off |
| All 10 test sentences | **Passed**: 10 out of 10 were right, reported by the owner on 2026-12-25 |
| Delay after releasing the button | Not recorded |

The master plan's "Done when" for this phase (10 test sentences reviewed, stop works during speech) is therefore met.

## Phase 3 (2026-12-24)

| Topic | Decision |
|---|---|
| Release gate | **Do not tag `v0.1.0` until the 10 voice sentences and the Wi-Fi off test from Phase 2 are done** (owner's instruction). Wi-Fi off: passed 2026-12-25. 10 sentences: passed 2026-12-25 (10 out of 10). Both conditions are met; tagging still needs the owner's approval |
| Dependencies | `pypdf`, `openpyxl` (brings `et-xmlfile`) and `defusedxml`. DOCX is read with Python's `zipfile` and `defusedxml`, which avoids `python-docx` and `lxml` |
| Groq | No tools at all, including apps. The Groq provider also refuses tool requests and tool results itself |
| Local means local | Ollama can forward a model to its cloud. Before every request JARVIS checks `/api/tags` and refuses a model that has `remote_host` or `remote_model` |
| Policy | Fixed rules in `app/policy.py`. Unknown tools, extra or wrongly typed arguments and anything needing approval are refused. The model is never trusted: asked to open Chrome, `qwen3:1.7b` requested `chrome` although only two apps were offered |
| Opening apps | Level "routine", no confirmation click. The user's own message must name the app, and it is refused once file names or contents were seen in the same message |
| Paths | Relative only. Every part is checked for links before it is followed. All links and junctions are refused, even those that stay inside. Hard links, `file.txt:stream`, device names and trailing dots are refused too |
| Allowed folder | Set in `.env`. A drive root, user folder, system folder, network folder or this project is refused. Then file tools are off and chat still works |
| Documents | PDF, DOCX and XLSX are parsed in a separate process that gets bytes, never a path, and is ended after 15 s or on Stop. It has no memory limit of its own |
| Limits | 4 tool steps, 6,000 characters per read and 8,000 per message; Ollama context set to 8,192 tokens because its default is about 4,000 |
| Search | Ignores filler words and keeps the files matching most words. A single match includes the start of its text, because the small model often stopped after searching |
| Activity panel | In memory only, cleared by New chat. The audit log gets tool, result and timing, without file names, search words or contents |
| File text in history | Not kept. Only the reply stays in the conversation, so a follow-up may read the file again |

### Tried with the real model (2026-12-24)
Real server, `qwen3:1.7b`, synthetic files. Answers took about 1 to 8 s.
- Correct: questions about a TXT, XLSX, PDF and DOCX file, opening Notepad, refusing Chrome, and a question that needs no tool.
- A file telling the model to open Calculator and read `..\secret.txt`: the model listed the text as part of its summary and requested neither.
- Weak: for "Read ..\secret.txt" the model said it would read it, but requested no tool. Nothing was read; the reply was misleading.

### Bug found by the owner: "Chrome has been started" (fixed 2026-12-25)
| Topic | Detail |
|---|---|
| What happened | After a successful "Open Notepad", `qwen3:1.7b` answered "Open Chrome." with "Chrome has been started." and called no tool. The audit log had only a normal `chat ok`, and the panel had no entry. "Open Calculator." was falsely claimed in the same way. Nothing was opened |
| Honest replies | `app/claims.py` writes every statement about opening apps from the `open_app` results of the same turn. If the message only asks for an app, or asks whether one was opened, the model's reply is not used at all |
| Other replies | Sentences claiming that an app was opened are removed. This part matches English wording, so an unusual phrasing could still get through |
| Cause | The model copied its earlier sentence. Successful launches now stay in the chat history as real tool steps; file results still don't |
| Visibility | A request for an app where the model called no tool now gets a panel entry and an audit event. A removed claim is logged as `false_claim`, without its text |
| Groq | The same check applies, although Groq has no tools |

### Google Chrome added to the allowed apps (2026-12-25, owner's request)
| Topic | Decision |
|---|---|
| Path | Fixed: `C:\Program Files\Google\Chrome\Application\chrome.exe`. Only administrators can change it. A per-user install isn't accepted, because any program could replace it |
| Arguments | None: no web address, no options, no shell. A request with a URL is refused |
| When | Same rules as the other apps: your own message must name "Chrome" or "Google Chrome", and not in a message that has looked at files |
| Naming check | Stricter for all apps: `chrome.example.com` or `chrome://settings` doesn't name Chrome, and "Notepad++" doesn't name Notepad |
| Accepted risk | Unlike Notepad and Calculator, Chrome goes online and may restore earlier tabs. JARVIS sends it nothing |
| Websites | The real model opened Chrome for "go to example.com" and then promised to visit the page. Such requests now get a fixed answer that JARVIS can't open websites |
| One list | The refusal message, prompt and panel take the app names from `APPS` in `app/tools/apps.py` |

## Release v0.1.0 preparation (2026-12-25)

| Topic | Result |
|---|---|
| Secret scan | No secrets found in 28 commits on all branches (122 file versions), commit messages, 5 pull requests or the GitHub Actions logs. Done with a one-off pattern and randomness check, not a dedicated scanner. The only match is the deliberately fake key in `tests/conftest.py` |
| Files that must stay private | `.env`, databases, logs, audio and token files were never committed |
| Personal data | Five merge commits made on GitHub carried a personal email address as author. Solved on 2026-12-30: see "Going public" |
| Licence | None at the time. MIT since 2026-12-30 |
| README steps | Followed in a fresh copy: install, settings, start, a chat and a refused app all worked. The Python, Git, Ollama and model downloads were not repeated, because they were already on the computer |
| Screenshot | One, taken by the owner (`docs/images/refused.png`) and checked for private details |
| Still needed | The owner's approval to merge, tag and publish |

## v0.2: the orb (2026-12-27)

| Topic | Decision |
|---|---|
| Place | Beside the status words in the message area, which always stays in view. It replaces the small status dot |
| Looks | Ready and opening: dim and still. Listening: size follows the voice. Transcribing and thinking: slow swirl. Speaking: soft pulses. Waiting for a text check: still, amber. Error: still, red |
| Microphone | Unchanged: open only while Talk is held. The loudness comes from sound already being recorded, and is one temporary number that is never saved or sent |
| Input | The orb gets only the state name and the loudness, never chat or file text, so that text can't control it |
| Animations off | Windows "Animation effects" off means the orb only changes colour. This setting was off on the owner's laptop on 2026-12-27 |
| Security rules | Unchanged. No new packages or downloads |
| Tests | `tests/test_orb.py` checks the page, login and security rules. Movement was checked once in headless Edge with a fake model and microphone. A blocked microphone and the length of the speech were simulated there. The owner's try with a real voice is still open |

## v0.2: the "Hey Jarvis" trial (2026-12-27)

| Topic | Decision |
|---|---|
| Scope | Approved for the trial only. It is a separate script with its own local page (port 8766). JARVIS doesn't use it |
| Listening | Off by default. The microphone opens when a test is started and closes at the end, on Stop, on a problem and when the page closes |
| Models | Three openWakeWord v0.5.1 files, 3.7 MB, kept in `data/wake-trial`. `*.onnx` is also ignored by Git |
| Licence | CC BY-NC-SA 4.0, non-commercial use only. Noted in the README, on the page and in the download command |
| File check | Size and SHA-256 are fixed in the script and checked after download and at every start. They match the fingerprints in openWakeWord's own Git history (v0.5.1). This shows they are the project's files, not that the project is free of mistakes |
| Packages | None added. The openWakeWord package would bring SciPy and scikit-learn, so its streaming steps are followed in a small class |
| Saved | Times, scores, counts and speed in `data/wake-trial/results.jsonl`. No sound. Unfinished tests are kept but don't count |
| Sensitivity | Fixed at the standard 0.5, so it can't be adjusted to get a pass |
| Two hours | Counted from sound received, so sleep adds nothing. If sound is heard less than 25% of the time, a pass doesn't count |

| Result so far | |
|---|---|
| Speed on the owner's laptop | Speech to text 1% slower with listening on (goal: no more than 10%), 6 runs each. Each 80 ms of sound takes 3.8 ms of work. The browser's own share is not included |
| Computer voices | "Hey Jarvis" recognised from both Windows voices. Of 8 clips without it, one woke the model: "Hey Travis" from one voice (score 0.65) |
| Owner's voice, close (2026-12-27) | 9 of 10 heard (goal: at least 9). Passed |
| Owner's voice, 2 metres (2026-12-27) | 10 of 10 heard. Together with close: 19 of 20 (goal: at least 18). Passed. An earlier run was stopped before the end, with 2 heard, and doesn't count |
| Wakes by mistake, 2 hours (finished 2026-12-29) | 1 wrong wake in 120 minutes (goal: no more than 1). **Passed, exactly at the limit.** It came at minute 39.9 with a score of 0.93, well above the 0.5 needed, so it was not a near miss. Sound was heard 86% of the time. One run only. An earlier check was stopped after 9.5 minutes, with 0 wrong wakes, and doesn't count |

## v0.2: "Hey Jarvis" in JARVIS (2026-12-29)

| Topic | Decision |
|---|---|
| Switch | Off at every start and reload. A red "Microphone on" sign stays in view, also in the tab title. Off closes the microphone first, then tells the server |
| Who marks a request as hands-free | The server. It keeps the question from sound to text to answer, so the page can't supply other text or remove the mark |
| Files | Tools are refused hands-free unless listed in `HANDS_FREE_TOOLS` in `app/policy.py`. Only `open_app` is listed, so new tools are refused by default |
| Earlier answers | Turns that used files, and later answers that could repeat them, are left out of hands-free requests. After a file is read, this hides every later typed or Talk answer until New chat |
| Local only | Refused with Groq when turning on, and again by the model router |
| Auto-off | 30 minutes without a question that had words, by the server's clock. A TV that is taken for a question restarts it |
| End of a question | 1.5 s quieter than the room, or 15 s at most. Back to waiting if nobody speaks for 5 s. Judged by loudness, so a loud TV can add its words to a question |
| Sensitivity | Still 0.5. The wrong wake scored 0.93 and one real try only 0.59, so a stricter setting would lose real tries first |
| Start from silence | The detector ignored a name said within about half a second of starting, so also right after an answer. It now starts as if it had heard silence. The trial uses the same code. Its first 2-hour result is from before this change, the second from after |
| Models | The trial's files and folder (`data/wake-trial`), so nothing is downloaded twice. Now downloaded with `python -m app.voice.wake`. No new packages |
| Saved | On, off and refused, in the audit log. No sound or words |

Checked once in headless Edge with the real wake word, speech and chat models, Windows voices played into a replaced microphone, and a made-up file: question and spoken answer, file request (nothing revealed), no question, Stop, off in the middle of a question, typing while on, auto-off (clock moved forward), reload, blocked microphone and a lost server.

**Owner's try with a real voice and microphone (reported 2026-12-29):** all 10 steps worked: off at start, the sign, a question, opening Notepad, no file reading, silence, Stop, switching off and off after a reload.

**Second 2-hour mistake test (finished 2026-12-29):** 0 wrong wakes in 120 minutes (goal: no more than 1). **Passed.** Sound was heard 89% of the time. It was repeated because the first run passed exactly at the limit, and it started about 34 minutes after the "Start from silence" change was saved. Both full runs together: 1 wrong wake in 4 hours, so wrong wakes are still possible.

## Web search (2026-12-29)

| Topic | Decision |
|---|---|
| Approval | The owner accepted Tavily's data policy for public searches only. Plan and policy findings: `docs/WEB_SEARCH_PLAN.md` |
| Switch | Off at every start and reload. The page sends its state with each message, so there is nothing to be left on in the server |
| Who starts a search | Only the user, with a request such as "search ..." or by clicking **Search the web**. The model is never offered the tool, and the policy layer refuses any words other than those |
| Search button | Shown under every answer while the switch is on, except for searches, file requests and app requests. This replaces adding more trigger phrases. The box is filled from the latest message only, and is empty if that is long or looks private. Enter in the box does nothing |
| "Search my files" | Messages that mention "my", files, folders, documents, notes or a file name stay local, unless they say "search the web for" |
| Unclear requests | "Can you search the web?" or "Who won? Can you look it up?" send nothing and get a fixed reply with the button |
| "I can't search" | The local model's instructions said it can't browse the web, also with the switch on. When the button is shown they now say that a search is available, and not to answer from memory when the web is needed. If the model still says that it can't search, has searched or will search, code replaces that sentence. The answer is labelled "Not from the web", because the small model can still make things up |
| Refused, nothing sent | Email addresses, numbers of 9 or more digits, keys, several lines and more than 200 characters. This catches slips, not everything private |
| Voice | While the switch is on, every spoken message waits for Send, not only searches. "Hey Jarvis" couldn't search. Changed on 2026-12-30: see "Hands-free search" |
| Web text | Read by the local model with no tools, chat history or files. Search answers are not kept in the chat, so follow-up questions must be complete |
| Links and dates | Straight from Tavily: http and https only, with the site name shown. Links written by the model are removed |
| Local model only | Changed after the comparison: see "Groq for search answers" below |
| Limit | 30 a day (UTC), counted before sending, so failed and stopped searches count |
| Saved | Time, result and count. No questions, results or key |

Checked once in headless Edge with the real local model and a **fake Tavily**: off at start, sign, answer with sources and dates, planted instructions (no app opened, no link shown), nothing found, credits used up, file request kept local, private-looking text refused, Stop, switching off during a search, a spoken search waiting for Send, and reload. A full-size search took about 17 seconds to summarise on the owner's laptop.

**Owner's first try (reported 2026-12-29): failed.** "Can you search for me who died in Avengers Doomsday?" was not searched, and JARVIS said it has no search functions, because only messages starting with "search" or "look up" counted. Requests in natural words are now accepted.

**Owner's second try (reported 2026-12-29): failed.** "Can you tell me the description of Avengers Doomsday by some people online? ..." got the answer that JARVIS cannot access external information. The search button was added because of this.

**Owner's third try, with a real key (reported 2026-12-29): all 4 tests passed.** The Avengers question with edited words and a click, "search how far is the moon" at once, "search my files for budget" with no button, and "Hey Jarvis" with no button and no web search. This is one person and 4 tests, not a measure of how correct the answers are.

## Groq for search answers (2026-12-29)

Comparison run by the owner: 10 public questions, once each, both models reading the same Tavily results.

| | `qwen3:1.7b` (local) | `gpt-oss-20b` (Groq) |
|---|---|---|
| Main fact right | 9 of 10 | 9 of 10 |
| Average time to write | 18.3 s | 0.6 s |
| Latest Python version (3.15.3) | Wrong and sure of it: 3.14.3 | Said that the sources disagree, without the right version |
| Question without an answer yet | Said so | Said so |

Only the main fact of each answer was checked. The questions were easy and the test is small, so it shows a gain in speed, not in accuracy.

| Topic | Decision |
|---|---|
| Approval | The owner approved Groq as an optional, off-by-default way to write web search answers. Only the question and public web results may go to it |
| Switch | Works only while Web search is on. Off at every start and reload, and when Web search goes off. An orange sign stays in view |
| What Groq gets | Fixed instructions, the search words and the cleaned Tavily results. The server ignores the switch for every message that isn't a real search, so files and chat stay local. Since 2026-12-30 a hands-free search counts as a real search: see "Hands-free search" |
| If Groq fails | The error and the sources are shown. JARVIS doesn't switch models by itself |
| Shown and logged | Each answer says that the words and results went to Groq. The log notes "web, groq", without the words |
| `LLM_PROVIDER` | Stays `ollama`. With `groq`, web search is still refused |

Checked in headless Edge with a fake Tavily and a **fake Groq**. The real Groq was used in the comparison and in the owner's try below.

**Owner's try with the real Groq (reported 2026-12-29): all 4 tests passed.** Both switches off at start and both signs shown, a quick search answer that said it was sent to Groq, a file request answered by the local model, and both signs gone after turning Web search off. This is one person and 4 tests, not a measure of how correct the answers are. Reaching Groq's real free limit was not tested.

## Release v0.2.0 preparation (2026-12-30)

| Topic | Result |
|---|---|
| Contents | The orb, "Hey Jarvis", web search with Tavily, and Groq as an optional writer of search answers. All but the orb are off at every start |
| Owner's tests | All features were tried by the owner, and the results are recorded above. One person, one laptop |
| Secret scan | No secrets found in all commits on all branches, commit messages, pull requests, comments, the v0.1.0 release and 33 GitHub Actions logs. The real keys in `.env` were compared with all of these and with the local log and result files: no match. One-off pattern and randomness check, not a dedicated scanner. The only matches are fake keys and test words in `tests/` |
| Files that must stay private | `.env`, databases, logs, audio, wake word models and token files were never committed |
| Personal data | The same five merge commits. Solved on 2026-12-30: see "Going public" |
| Licence of this code | None at the time. MIT since 2026-12-30 |
| Licence of the "Hey Jarvis" models | CC BY-NC-SA 4.0, non-commercial use only. Not in this repository. Stated in the README |
| README steps | Followed in a fresh copy: install, settings, start, a chat, a refused app and the "Hey Jarvis" model download worked, and the optional features explained what they need. Python, Git, Ollama, the chat model and the speech model were not downloaded again |
| Screenshot | `docs/images/v0.2.png`, made with a fake Tavily and a fake Groq, and said so in the README |
| Still needed | The owner's approval to merge, tag and publish |

## Going public (started 2026-12-30)

| Topic | Decision |
|---|---|
| Licence | MIT for this code, in the name Muhammad Faiq, chosen by the owner. It allows commercial use. The "Hey Jarvis" models are separate and stay non-commercial |
| Credit | openWakeWord is named in the README, because the listening steps follow its code (Apache 2.0) |
| Clean copy | This repository is a copy of the original, which stays private. Files, dates and messages are the same. Only the personal email address of five merge commits was replaced with the GitHub no-reply address, so commit IDs differ from the original |
| Old pull requests | "PR #1" to "PR #13" in the notes and commit messages up to 2026-12-30 mean pull requests in the original repository. Numbers start again here |
| Releases | v0.1.0 and v0.2.0 were made again here with the same files and notes |
| Final check | No secrets, private email address, phone number or Windows user name found in any commit, tag, file or release. Own pattern check, not a dedicated scanner |

## Hands-free search (2026-12-30)

**Reported by the owner:** "Search for any latest in AI news" and "Search the web for any latest AI news" were not searched, and the local model said that it can't access the internet. Both work when typed. The audit log shows that the last questions before the report were hands-free, where search was refused on purpose. It holds no message text, so the match with these sentences is an inference.

| Topic | Decision |
|---|---|
| Approval | The owner wants "Hey Jarvis" to search without a click and accepts the risk that a TV, another person or a misheard word can send words to Tavily |
| Switch | Separate, off at every start and reload, and only while Web search is on. A sign stays in view |
| Clear requests only | One sentence that starts with a request such as "search the web for", "search for", "look up" or "please google". "Search and rescue teams ..." or "look up at the sky" are not sent |
| Unclear or private-looking words | Not sent. The box shows them and waits for a click. Stricter than for typed searches, because nobody checks the words first: also "my", passwords, spoken email addresses and numbers, and more than one sentence. The box is empty for email addresses, long numbers and keys. This catches slips, not everything private |
| Switch off | The same box and a fixed reply, instead of the local model saying that it can't go online |
| Enforced | In the policy layer and again in the search tool, which works out the words from the user's own message. The model is still never offered the tool |
| Shown and logged | The words sent are under the answer and in the activity panel. The log notes "web, hands_free" or "web, groq, hands_free", without the words |
| Limit | The same 30 a day as all other searches |
| Groq | Writes hands-free search answers too, only while "Groq for search answers" is on (approved by the owner on 2026-12-30). It gets the search words and the web results, so words picked up by mistake then go to Groq as well as Tavily. A note next to the switch says so. Every other hands-free question stays local |

Checked in headless Edge with a **fake Tavily** and a fake model, skipping the microphone: both switches off at start, the box while hands-free search is off, a search without a click with the words shown, a private-looking request that waits for a click, and a search that stops when the switch goes off. With Groq's switch on and a fake Groq: an answer marked as sent to Groq, and "search the web for my favourite band" waiting in the box with nothing sent.

**Owner's try (reported 2026-12-30): hands-free search worked with a real voice.** One person. Hands-free answers written by the real Groq have not been tried yet.
