"""Checks both model hosts: Ollama's version, models and parameters, then one Gemini and one Qwen request each.

python scripts/check_hosts.py [--skip-gemini] [--skip-ollama]
"""

import argparse
import json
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
MODELFILE = ROOT / "ollama" / "qwen3.5-9b-harness.Modelfile"
OLLAMA_VERSION = "0.40.0"
HARNESS_MODEL = "harness-qwen3.5-9b"
REQUIRED_MODELS = ("qwen3.5:9b-q4_K_M", "gpt-oss:20b", HARNESS_MODEL)
GEMINI_MODEL = "gemini-3.5-flash-lite"
PROMPT = "Reply with the single word: ready."


class Probe(BaseModel):
    word: str


def modelfile_parameters(path: Path) -> dict[str, float]:
    """The numeric PARAMETER lines of a Modelfile as {name: value}."""
    out = {}
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "PARAMETER":
            out[parts[1]] = float(parts[2])
    return out


def show_parameters(text: str) -> dict:
    """The /api/show `parameters` text as {name: value}; for a repeated name the first value is kept."""
    out: dict = {}
    for line in text.splitlines():
        key, _, raw = line.strip().partition(" ")
        if not key:
            continue
        try:
            value = json.loads(raw.strip())
        except json.JSONDecodeError:
            value = raw.strip()
        out.setdefault(key, value)
    return out


def parameter_problems(expected: dict[str, float], shown: dict) -> list[str]:
    """Each Modelfile parameter that /api/show reports differently or not at all."""
    problems = []
    for key, want in expected.items():
        got = shown.get(key)
        if not isinstance(got, (int, float)) or abs(float(got) - want) > 1e-6:
            problems.append(f"{key}: Modelfile {want}, /api/show {got!r}")
    return problems


def find_digest(tags: dict[str, str], name: str) -> str | None:
    return tags.get(name) or tags.get(f"{name}:latest")


def check_ollama(base: str) -> list[str]:
    version = httpx.get(f"{base}/api/version", timeout=10).json()["version"]
    print(f"ollama version: {version}")
    problems = [] if version == OLLAMA_VERSION else [f"Ollama {version} is running; pinned {OLLAMA_VERSION}"]
    tags = {m["name"]: m["digest"] for m in httpx.get(f"{base}/api/tags", timeout=10).json()["models"]}
    for name in REQUIRED_MODELS:
        digest = find_digest(tags, name)
        print(f"model {name}: digest {digest or 'MISSING'}")
        if digest is None:
            problems.append(f"{name} is missing; run scripts/setup_ollama.sh")
    if find_digest(tags, HARNESS_MODEL):
        shown = show_parameters(
            httpx.post(f"{base}/api/show", json={"model": HARNESS_MODEL}, timeout=10).json().get("parameters", "")
        )
        print(f"{HARNESS_MODEL} parameters: {json.dumps(shown)}")
        problems += parameter_problems(modelfile_parameters(MODELFILE), shown)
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
    problems = [] if prompt_tokens else ["qwen reported no prompt token count; the context guard needs it"]
    return problems + ([] if probe["parsed"] else [f"qwen structured output failed: {probe['parsing_error']}"])


def check_gemini() -> list[str]:
    if not os.environ.get("GOOGLE_API_KEY"):
        return ["GOOGLE_API_KEY is not set"]
    # No sampling parameters: Gemini 3.5 Flash-Lite runs at fixed values (design 4.2).
    model = ChatGoogleGenerativeAI(model=GEMINI_MODEL, thinking_level="medium", seed=1, max_retries=1)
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
