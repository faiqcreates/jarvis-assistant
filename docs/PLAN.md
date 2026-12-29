# Execution plan

Target: Windows 11, 16 GB RAM. No dedicated GPU needed, because the language model runs in the cloud.

## 1. What this plan adds to the original brief
| Gap | Decision |
|---|---|
| Scope is too large for one release | Ship v0.1 (chat, voice, one read-only folder) before anything else |
| Tauri or Electron from day one adds setup work | Start as a FastAPI app with a local web page; wrap it later |
| Gmail test apps expire authorization after 7 days | Accept weekly sign-in during development; review publishing before daily use |
| No money for API calls | Free cloud plan for test data, local model for private data |
| Malware alerts not covered | Optional phase: read Microsoft Defender detections; do not build an antivirus |
| A local web server can be called by other programs or websites | Bind to 127.0.0.1, require a session token, check the Origin header |
| Public repo could leak data | Start private, use synthetic data only |

## 2. Setup (PowerShell)
```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id OpenJS.NodeJS.LTS -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id GitHub.cli -e
irm https://claude.ai/install.ps1 | iex
```
Close and reopen PowerShell, then check:
```powershell
git --version; py -3.12 --version; node --version; gh --version; claude --version
```
Claude Code needs a paid Claude plan or an API Console account.
Node.js is only needed once the UI moves to React or a desktop wrapper.
Rust and the C++ Build Tools are only needed if you choose Tauri.

## 3. Phases
Estimates assume 10 to 15 hours a week. Adjust after Phase 1.

| Phase | Build | Done when | Estimate |
|---|---|---|---|
| 0. Discovery | Answer the questions in section 5; approve scope | Decisions recorded in `docs/` | 1 week |
| 1. Chat | FastAPI, chat page, model interface, audit log | A typed conversation works and is logged | 1 to 2 weeks |
| 2. Voice | Push-to-talk, speech to text, spoken replies, stop | You can talk and interrupt it | 2 weeks |
| 3. Files | Policy layer, allow-listed folder search, open approved apps | Tests show paths outside the list are refused | 2 weeks |
| **v0.1 release** | README demo, tag, release notes | A clean machine can run it from the README | |
| Web search | Tavily, off by default, sources and dates (moved ahead of email) | Only the question is sent, and web text can't start actions | |
| **v0.2 release** | Orb, "Hey Jarvis", web search, Groq for search answers | Same as v0.1, plus the owner's tests of each feature | |
| 4. Email | Gmail OAuth, read and summarize, then drafts | Nothing can be sent without approval | 2 to 3 weeks |
| 5. Clients | Local client records and timeline | Every fact links to a source | 2 weeks |
| 6. Calendar | Events, daily briefing, quiet hours | Briefing is accurate and not noisy | 2 weeks |
| 7. Automation | Approved multi-step workflows | Permission and recovery tests pass | 2 to 3 weeks |
| 8. Hardening | Installer, backup, security review | Install, uninstall and revoke work | 2 weeks |
| Optional | Defender alerts (`Get-MpThreatDetection`, read-only) | A past or test detection is reported correctly | 1 week |

The wake word came in v0.2. Barge-in by voice is not built; the stop button covers interruption.

## 4. Model cost: zero
| Use | Provider |
|---|---|
| Development with synthetic data | Groq free plan (rate limited) |
| Private files, email and client data | Ollama on this laptop |

Do not add billing details. Check current free limits in the provider console.

## 5. Decisions needed before Phase 1
1. Gmail or Outlook?
2. Which calendar and CRM, if any?
3. Which local model runs acceptably on this laptop?
4. English only, or Urdu too?
5. Which folder is the test folder, and what is off limits?

## 6. Working with Claude Code
1. Open PowerShell in the repo and run `claude`.
2. First prompt: `Read CLAUDE.md and docs/. Do not write code. Ask me the open questions for Phase 1, then propose a file-level plan.`
3. Approve the plan, then build one phase per branch.
4. Review every diff, run the tests, and open a pull request.

## 7. GitHub workflow
- `main` stays working. One branch per feature: `feat/voice-input`.
- Commit messages: `feat:`, `fix:`, `docs:`, `test:`, `chore:`.
- One issue per task, one milestone per phase.
- Turn on secret scanning and push protection where your plan allows it.
- Tag releases: `v0.1.0`.
