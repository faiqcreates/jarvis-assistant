"""Makes sure a reply about opening apps matches what really happened.

The model's words are never evidence. A small model may say "Firefox has been started" without
calling any tool. So the statement about an app is always written here, from the results of
`open_app` in the same turn, and the model's own claims are removed:

- If the message only asks for an app (or asks whether one was opened), the model's whole
  reply is replaced. This doesn't depend on how the model words a claim.
- Otherwise, sentences that claim an app was opened are dropped and the rest is kept. This part
  matches wording, so it leans towards dropping too much.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.tools.apps import APPS, titles

ALLOWED_NAMES = {name: app.title for app in APPS.values() for name in app.spoken}
ALLOWED_TITLES = [app.title for app in APPS.values()]
ALLOWED_TEXT = f"Allowed apps: {titles()}."

# Names that are clearly apps. Only used to understand text; opening is decided by the policy.
APP_NAMES = {
    *ALLOWED_NAMES,
    *(
        "firefox,mozilla firefox,microsoft edge,brave,opera,spotify,microsoft word,excel,"
        "powerpoint,outlook,onenote,microsoft teams,cmd,cmd.exe,command prompt,powershell,"
        "windows terminal,vs code,vscode,visual studio,visual studio code,file explorer,"
        "task manager,registry editor,regedit,control panel,discord,whatsapp,telegram,skype,steam,"
        "vlc,photoshop,notion,browser,web browser"
    ).split(","),
}
# Also everyday words, so they only count as apps in a request such as "start word".
UNCLEAR_NAMES = {"word", "edge", "teams", "paint", "settings", "terminal", "zoom", "slack"}


def _any_of(names: set[str]) -> str:
    return "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))


# ---------- What did the user ask for? ----------

LEAD_IN = re.compile(
    r"^(?:(?:please|jarvis|hey|hi|hello|ok|okay|now|also|just|kindly|first|next|finally|"
    r"(?:can|could|will|would) you|i(?: want|'d like| would like| need) you to|go ahead|try to|"
    r"let's|lets)\b\s*)+",
    re.I,
)
STRONG = re.compile(r"^(?:re-?)?(?:open(?: up)?|launch|fire up|boot up|start up)\s+(.+)$", re.I)
WEAK = re.compile(r"^(?:start|run|load(?: up)?|bring up|pull up|execute)\s+(.+)$", re.I)
TAIL = re.compile(
    r"\s+(?:please|now|again|for me|right now|app|application|program|window|too|as well|"
    r"on (?:my|this|the) (?:computer|pc|laptop))$",
    re.I,
)
FILE_LIKE = re.compile(
    r"[\\/]|\.(?!exe\b|com\b|org\b|net\b)\w{2,5}\b|"
    r"\b(?:files?|folders?|documents?|docs?|reports?|letters?|spreadsheets?|notes|pdf|csv|"
    r"slides?|pictures?|photos?|emails?|it|them|that|this)\b",
    re.I,
)
WEB_ADDRESS = re.compile(r"https?:/|\bwww\.|\b[\w-]+\.(?:com|org|net|io|gov|edu|pk)\b", re.I)
GO_TO = re.compile(r"^(?:go to|visit|navigate to|browse to)\s+\S", re.I)
# "Chrome with example.com", "Chrome to read the news": the app, then something more.
APP_THEN_MORE = re.compile(rf"^({_any_of(APP_NAMES)})\s+(?:to|with|at|on|using)\s+(.+)$", re.I)
NO_WEBSITES = "JARVIS can't open websites or control the browser."
THANKS = re.compile(r"^(?:thanks|thank you|cheers)$", re.I)
OPEN_WORD = r"(?:open(?:ed)?(?![- ]source)|launch(?:ed)?|start(?:ed)?|running)"
STATUS_QUESTION = re.compile(
    rf"^\W*(?:so |and |but |ok(?:ay)?,? )*(?:"
    rf"(?:did|have|has) (?:you|it)\b.*\b{OPEN_WORD}\b|"
    rf"is it (?:now |already )?{OPEN_WORD}(?: now| yet)?\W*$|"
    rf"(?:did|has|is|was|were|are) .*\b(?:{_any_of(APP_NAMES)}|apps?|application|program)\b"
    rf".*\b{OPEN_WORD}\b)",
    re.I,
)


@dataclass(frozen=True)
class Request:
    apps: tuple[str, ...]  # as the user named them
    only_apps: bool  # nothing else was asked
    website: bool = False  # a web page was asked for, which JARVIS can't open


def _target(text: str) -> str:
    text = re.sub(r"^(?:up|the|my)\s+", "", text.strip(), flags=re.I)
    while (shorter := TAIL.sub("", text)) != text:
        text = shorter
    return text.strip(" \"'`*")


def app_request(message: str) -> Request:
    """Find "open X" style commands in the user's own message."""
    apps: list[str] = []
    other = website = False
    after_app = False
    for part in re.split(
        r"[!?;,\n]+|:(?!/)|\.(?=\s|$)|\b(?:and|then|plus|or)\b", message, flags=re.I
    ):
        clause = LEAD_IN.sub("", part.strip()).strip()
        if not clause or THANKS.match(clause):
            continue
        strong, weak = STRONG.match(clause), WEAK.match(clause)
        found = strong or weak
        target = _target(found.group(1)) if found else _target(clause)
        more = APP_THEN_MORE.match(target) if found else None
        if more:
            target = more.group(1)
            if WEB_ADDRESS.search(more.group(2)):
                website = True
            else:
                other = True
        elif WEB_ADDRESS.search(clause) and (found or GO_TO.match(clause)):
            website = True
            continue
        elif apps and GO_TO.match(clause):  # "open Chrome and go to the news"
            website = True
            continue
        name = re.sub(r"^an?\s+", "", target.lower())
        known = name in APP_NAMES or name in UNCLEAR_NAMES
        looks_like_app = (
            strong
            and target
            and target.lower() == name  # "open a bank account" isn't about an app
            and len(target.split()) <= 4
            and not FILE_LIKE.search(target)
        )
        if (known and (found or after_app)) or looks_like_app:
            apps.append(ALLOWED_NAMES.get(name, target[:40]))
            after_app = True
        else:
            other = True
            after_app = False
    return Request(tuple(dict.fromkeys(apps)), (bool(apps) or website) and not other, website)


# ---------- What does the reply claim? ----------

# Words that make it a statement about something else than a finished action.
NOT_A_CLAIM = re.compile(
    r"\b(?:not|cannot|unable|never|nothing|no apps?|nor|refused|failed|if|when|once|while|unless|"
    r"whether|after|before)\b|n't\b",
    re.I,
)
POSSIBLE = r"(?<!can be )(?<!could be )(?<!may be )(?<!might be )(?<!must be )(?<!to be )"
DONE = re.compile(
    rf"{POSSIBLE}\b(?:re)?(?:opened|launched|started)\b|"
    rf"\b(?:is|are|it's|been|be|\w+'s)\s+(?:(?:now|already|currently|up and)\s+)*"
    rf"(?:open(?![- ]source)|running|opening|launching|starting|up)\b|"
    rf"\bnow (?:open(?![- ]source)|running)\b|"
    rf"^\W*(?:\w+\W+){{0,3}}(?:opening|launching|starting)\b",
    re.I,
)
# Looser words, used only when the turn is about opening an app.
DONE_LOOSE = re.compile(
    r"\b(?:opening|launching|starting|running|loaded|booted|activated|executed)\b|"
    r"\b(?:brought|fired|pulled|popped) up\b|"
    r"\b(?:is|are|it's|\w+'s)\s+(?:now\s+)?(?:ready|active|live|up|available|on your screen)\b|"
    r"^\W*(?:done|all set|all done|success|here you go|there you go)\b",
    re.I,
)
APP_MENTION = re.compile(rf"\b(?:{_any_of(APP_NAMES)}|apps?|application|program)\b", re.I)
FIRST_PERSON = re.compile(r"\bI(?:'ve| have|'m| am| just)?\b")
YEAR = re.compile(r"\b(?:19|20)\d\d\b")


def _claims(sentence: str, about_apps: bool) -> bool:
    mentions = bool(APP_MENTION.search(sentence))
    if not about_apps:
        if YEAR.search(sentence):  # "Notepad was launched in 1983"
            return False
        if not mentions and (not FIRST_PERSON.search(sentence) or FILE_LIKE.search(sentence)):
            return False
    # A "not" only covers its own clause: "Firefox is open, but not Notepad" is still a claim.
    for clause in re.split(r"[,;:]|\b(?:but|and|so)\b|\s[-\u2013\u2014]\s", sentence):
        found = DONE.search(clause) or (DONE_LOOSE.search(clause) if about_apps else None)
        if found and not NOT_A_CLAIM.search(clause[: found.end()]):
            return True
    return False


def remove_claims(reply: str, about_apps: bool) -> str:
    """The reply without sentences that say an app was opened."""
    pieces = re.split(r"((?<=[.!?])\s+|\n+)", reply.replace("\u2019", "'"))
    sentences, gaps = pieces[::2], [*pieces[1::2], ""]
    keep = [not _claims(s, about_apps) for s in sentences]
    if all(keep):
        return reply
    return "".join(s + g for s, g, k in zip(sentences, gaps, keep, strict=True) if k).strip()


# ---------- What do we tell the user? ----------


@dataclass(frozen=True)
class AppOutcome:
    """What happened to one `open_app` request in this turn."""

    app: str  # as requested by the model
    ok: bool
    code: str | None = None
    message: str = ""


@dataclass(frozen=True)
class CheckedReply:
    text: str
    removed_claim: bool  # the model said something was opened that code had to take out
    # Apps the user asked for although the model called no tool for them: (name, code, message).
    not_called: tuple[tuple[str, str, str], ...] = ()


def not_allowed(name: str) -> str:
    return f"{name} is not allowed, so it was not opened. {ALLOWED_TEXT}"


def _title(name: str) -> str:
    return ALLOWED_NAMES.get(name.strip().lower(), name.strip()[:40])


def check_reply(
    message: str, reply: str, outcomes: Sequence[AppOutcome], tools_available: bool
) -> CheckedReply:
    """Combine the real app results with whatever else the model had to say."""
    request = app_request(message)
    asked_status = bool(STATUS_QUESTION.search(message)) and not FILE_LIKE.search(
        re.sub(r"\b(?:it|that|this|them)\b", "", message, flags=re.I)
    )
    opened = list(dict.fromkeys(_title(o.app) for o in outcomes if o.ok))
    lines = [f"{name} was opened." for name in opened]
    covered = {name.lower() for name in opened}
    not_called: list[tuple[str, str, str]] = []

    for name in request.apps:
        if name.lower() in covered:
            continue
        covered.add(name.lower())
        if name not in ALLOWED_TITLES:
            text = not_allowed(name)
            if not any(o.code == "unknown_app" for o in outcomes):
                not_called.append((name, "unknown_app", text))
        elif not tools_available:
            text = f"{name} was not opened. Apps only work with the local model."
        else:
            failed = [o for o in outcomes if _title(o.app) == name]
            if failed:
                text = f"{name} was not opened. {failed[-1].message}"
            else:
                text = f'{name} was not opened. Please ask again with just "Open {name}".'
                not_called.append((name, "no_tool_call", text))
        lines.append(text)

    if request.website:
        lines.append(NO_WEBSITES)

    # The model asked for an app that the user's message doesn't clearly name.
    if not lines:
        failed = next((o for o in outcomes if not o.ok), None)
        if failed:
            lines.append(f"No app was opened. {failed.message}")

    about_apps = bool(request.apps or request.website or outcomes or asked_status)
    rest = remove_claims(reply, about_apps)
    removed = rest != reply
    if request.only_apps or asked_status:
        rest = ""
    if not lines and (removed or asked_status):
        lines.append("No app was opened for this message.")
        if asked_status:
            lines.append("Tool activity shows what was opened earlier.")
    text = "\n\n".join(t for t in (" ".join(lines), rest) if t)
    # When something was opened, a model that says so was right.
    return CheckedReply(text, removed and not opened, tuple(not_called))
