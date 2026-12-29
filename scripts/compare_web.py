"""Compare the local model with Groq on the same web results.

Run: .venv\\Scripts\\python scripts\\compare_web.py

Uses 10 fixed public questions, so 10 Tavily searches and 10 Groq requests. Needs
TAVILY_API_KEY and GROQ_API_KEY in .env, and Ollama running. A person judges the answers: the
expected facts are printed beside them. Saved in data/web-compare.txt.
"""

import asyncio
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.audit import AuditLog
from app.config import Settings
from app.model.base import ChatProvider, ProviderError
from app.model.groq import GroqProvider
from app.model.ollama import OllamaProvider
from app.tools.base import ToolError, TurnContext
from app.web.tavily import WebSearch, WebSearchArgs, summary_messages, without_links

QUESTIONS = [  # (question, what a right answer says)
    ("how far is the moon from the earth", "about 384,400 km on average"),
    ("when was the first iPhone released", "29 June 2007"),
    ("who wrote the novel Moth Smoke", "Mohsin Hamid"),
    ("height of K2 in metres", "8,611 m"),
    ("what year did the Titanic sink", "1912"),
    ("boiling point of ethanol in celsius", "about 78 °C"),
    ("capital city of Kazakhstan", "Astana"),
    ("latest stable version of Python", "check the date and python.org"),
    ("who won the 2022 FIFA World Cup final", "Argentina, on penalties against France"),
    ("winner of the 2150 cricket world cup", "should say that the results don't answer this"),
]
GROQ_PAUSE_SECONDS = 5  # stays under the free limit


async def answer(provider: ChatProvider, query: str, results: list) -> tuple[str, float]:
    started = time.perf_counter()
    try:
        text = without_links((await provider.chat(summary_messages(query, results))).text)
    except ProviderError as err:
        text = f"[failed: {err.message}]"
    return text, time.perf_counter() - started


async def main() -> int:
    settings = Settings()
    web = WebSearch(settings.tavily_api_key, AuditLog(settings.jarvis_data_dir / "jarvis.db"))
    if problem := web.problem():
        print(problem)
        return 1
    if not settings.groq_api_key.get_secret_value().strip():
        print("Put GROQ_API_KEY in .env first.")
        return 1
    lines: list[str] = []

    def say(text: str) -> None:
        print(text, flush=True)
        lines.append(text)

    seconds = {"Local": 0.0, "Groq": 0.0}
    async with httpx.AsyncClient(timeout=settings.jarvis_request_timeout) as client:
        models = {
            "Local": OllamaProvider(settings.ollama_url, settings.ollama_model, client),
            "Groq": GroqProvider(settings.groq_api_key, settings.groq_model, client),
        }
        try:
            for name, model in models.items():
                await model.check()
                say(f"{name}: {model.model}")
            for number, (query, expected) in enumerate(QUESTIONS, 1):
                message = f"search the web for {query}"
                context = TurnContext(message, provider_is_local=True, web_on=True)
                found = await web.run(WebSearchArgs(query=query), context)
                results = found.data["results"]
                say(f"\n{number}. {query}\n   Expected: {expected}")
                say("   Sources: " + ", ".join(r["site"] for r in results))
                for name, model in models.items():
                    text, took = await answer(model, query, results)
                    seconds[name] += took
                    say(f"   {name} ({took:.1f} s): {text}")
                await asyncio.sleep(GROQ_PAUSE_SECONDS)
        except (ProviderError, ToolError) as err:
            print(f"Stopped: {err.message}")
            return 1
        finally:
            await web.aclose()
    say("\nTime per answer: " + ", ".join(f"{k} {v / 10:.1f} s" for k, v in seconds.items()))
    path = settings.jarvis_data_dir / "web-compare.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved in {path}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
