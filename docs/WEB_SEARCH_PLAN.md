# Plan: web search

**Status (2026-12-29): approved and built, off by default.** What was built is in `docs/DECISIONS.md`.
- [x] PR #9 ("Hey Jarvis") is tested, passed its second 2-hour mistake test and is merged by the owner
- [x] The owner has accepted Tavily's data policy, **for public searches only**
- [x] The owner has approved this plan
- [x] The owner has tried it with a real key: two tries failed and were fixed, then all 4 tests passed
- [x] The local model and Groq are compared (`scripts/compare_web.py`). The owner chose Groq as an option, off by default

The owner has confirmed being over 18, which Tavily requires. This moves web search ahead of email.

## Tavily, checked on 2026-12-29
Check again before building, because the terms can change without notice.

| Topic | Finding |
|---|---|
| Cost | [1,000 credits a month, no card](https://www.tavily.com/pricing). A basic search costs 1. At zero, searches stop and nothing is charged |
| Sent and collected | The question. The [privacy policy](https://www.tavily.com/privacy) (24 November 2025) also lists account name and email, IP address and usage times |
| Stored | Yes, with no fixed deletion time |
| Used | To improve its service. The [terms](https://www.tavily.com/terms) (4 May 2026) take a permanent licence to questions. They name AI training for its "AI Functionality"; whether plain search counts is unclear |
| Shared | With suppliers, and some questions with search companies such as Google |
| Deletion | By email to support@tavily.com. Clear rights only for the EU, UK and some US states. Nothing says that data already used or shared can be taken back |
| Rules | 18 or older. No passwords, health or payment data. "Internal business purposes"; student projects aren't mentioned |

## How it works
1. A "Web search" switch, off at every start and reload. A "Web search on" sign stays in view while it is on.
2. Even then, only messages that ask for it are searched, such as "search ...", "can you search for ..." or "please look up ...". For other questions a button offers a search, and nothing is sent until it is clicked.
3. The exact words sent are shown. Spoken searches wait for the user to check them and press Send.
4. A short answer with sources and dates.

## Safety rules
- Only the question is sent: no chat history, files or model-written text. JARVIS can't tell if the question itself is private.
- Web results are untrusted. The model gets no tools while reading them, and search answers are hidden from later requests.
- After "Hey Jarvis" nothing is sent without a click, because a TV could otherwise send words to the internet. Since 2026-12-30 the owner can allow it with the "Hands-free search" switch, off by default (see `docs/DECISIONS.md`).
- Code adds links and dates, not the model. A missing date is shown as "no date given".
- Nothing found: a fixed message, without asking the model.
- At most 30 searches a day. The key stays in `.env`. Questions are never logged.
- Request settings: basic search, `include_published_date` and `safe_search` on; `include_answer`, `include_raw_content` and `auto_parameters` off. JARVIS never opens the result pages itself.

## Local model or Groq
Start with the local model. Then run `qwen3:1.7b` and Groq's `gpt-oss-20b` on the same 10 public questions and compare correct facts, made-up claims and time. The owner decides if Groq is worth adding: it would also see the question. [Groq](https://console.groq.com/docs/your-data) doesn't keep it by default, but may log it for up to 30 days for faults or abuse. Its current free limits were not confirmed.

## Files and tests
- New: `backend/app/web/tavily.py`, `backend/app/api/web.py`, `frontend/web.js`, `scripts/compare_web.py`, `tests/test_web.py`
- Changed: settings, chat, session and page files, `.env.example`, `README.md`, `docs/DECISIONS.md`, `docs/PLAN.md`
- No new packages
- Tests: success, nothing found, missing dates, bad key, used-up credits, no internet, Stop, switch off, planted instructions, and proof that no file or chat text is sent
