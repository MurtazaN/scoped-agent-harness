"""Checks both model hosts: the Ollama models are present, then one Gemini and one Qwen request each.

python scripts/check_hosts.py [--skip-gemini] [--skip-ollama]
"""

import argparse
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
HARNESS_MODEL = "harness-qwen3.5-4b"
# The judge uses the base model too (evals/judge.py).
REQUIRED_MODELS = ("qwen3.5:4b", HARNESS_MODEL)
GEMINI_MODEL = "gemini-3.5-flash-lite"
PROMPT = "Reply with the single word: ready."


class Probe(BaseModel):
    word: str


def find_digest(tags: dict[str, str], name: str) -> str | None:
    return tags.get(name) or tags.get(f"{name}:latest")


def check_ollama(base: str) -> list[str]:
    problems = []
    tags = {m["name"]: m["digest"] for m in httpx.get(f"{base}/api/tags", timeout=10).json()["models"]}
    for name in REQUIRED_MODELS:
        digest = find_digest(tags, name)
        print(f"model {name}: digest {digest or 'MISSING'}")
        if digest is None:
            problems.append(f"{name} is missing; see the README, section 3")
    return problems


def check_qwen(base: str) -> list[str]:
    model = ChatOllama(model=HARNESS_MODEL, base_url=base, reasoning=True, seed=1)
    reply = model.invoke([HumanMessage(PROMPT)])
    prompt_tokens = (reply.usage_metadata or {}).get("input_tokens")
    print(f"qwen reply: {reply.text!r}")
    print(f"qwen prompt tokens (prompt_eval_count): {prompt_tokens}")
    print(f"qwen returned thinking separately: {bool(reply.additional_kwargs.get('reasoning_content'))}")
    probe = model.with_structured_output(Probe, include_raw=True).invoke([HumanMessage(PROMPT)])
    print(f"qwen structured output: {probe['parsed']}")
    return [] if probe["parsed"] else [f"qwen structured output failed: {probe['parsing_error']}"]


def check_gemini() -> list[str]:
    if not os.environ.get("GOOGLE_API_KEY"):
        return ["GOOGLE_API_KEY is not set"]
    # No sampling parameters: Gemini 3.5 Flash-Lite runs at fixed values (design 4.2).
    model = ChatGoogleGenerativeAI(model=GEMINI_MODEL, thinking_level="medium", seed=1)
    reply = model.invoke([HumanMessage(PROMPT)])
    print(f"gemini reply: {reply.text!r}")
    print(f"gemini model version: {reply.response_metadata.get('model_name')}")
    print(f"gemini usage: {reply.usage_metadata}")
    probe = model.with_structured_output(Probe, include_raw=True).invoke([HumanMessage(PROMPT)])
    print(f"gemini structured output: {probe['parsed']}")
    return [] if probe["parsed"] else [f"gemini structured output failed: {probe['parsing_error']}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the Gemini and Ollama model hosts.")
    parser.add_argument("--skip-gemini", action="store_true", help="skip Gemini (saves 2 free-tier requests)")
    parser.add_argument("--skip-ollama", action="store_true", help="skip the Ollama and Qwen checks")
    args = parser.parse_args(argv)
    load_dotenv(ROOT / ".env")
    base = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    checks = []
    if not args.skip_ollama:
        checks += [("ollama", lambda: check_ollama(base)), ("qwen", lambda: check_qwen(base))]
    if not args.skip_gemini:
        checks.append(("gemini", check_gemini))
    failed = False
    for name, check in checks:
        try:
            problems = check()
        except Exception as exc:
            problems = [f"{type(exc).__name__}: {exc}"]
        print(f"[{'FAIL' if problems else 'OK'}] {name}" + "".join(f"\n  - {p}" for p in problems))
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
