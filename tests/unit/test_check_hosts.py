"""Tests for scripts/check_hosts.py's Ollama check, with a fake HTTP layer.

python -m pytest tests/unit/test_check_hosts.py -q
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_hosts", ROOT / "scripts" / "check_hosts.py")
check_hosts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_hosts)

TAGS = [
    {"name": "qwen3.5:4b", "digest": "d1"},
    {"name": "harness-qwen3.5-4b:latest", "digest": "d3"},
]


def fake_httpx(tags=TAGS):
    def get(url, timeout):
        return SimpleNamespace(json=lambda: {"models": tags})

    return SimpleNamespace(get=get)


def test_check_ollama_passes_when_every_model_is_present(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx())
    assert check_hosts.check_ollama("http://ollama") == []


def test_check_ollama_reports_missing_models(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx(tags=TAGS[:1]))
    assert len(check_hosts.check_ollama("http://ollama")) == 1


def test_main_exits_nonzero_when_a_check_raises(monkeypatch):
    def boom(base):
        raise ConnectionError("refused")

    monkeypatch.setattr(check_hosts, "check_ollama", boom)
    monkeypatch.setattr(check_hosts, "check_qwen", lambda base: [])
    assert check_hosts.main(["--skip-gemini"]) == 1
    assert check_hosts.main(["--skip-gemini", "--skip-ollama"]) == 0


def bedrock_settings(monkeypatch, agent=""):
    # Set even when empty, so a developer's .env cannot fill them in.
    for name, value in (("MODEL_SERVER", "bedrock"), ("BEDROCK_MODEL", agent), ("BEDROCK_JUDGE_MODEL", "")):
        monkeypatch.setenv(name, value)


def test_server_checks_the_agent_and_the_judge_as_the_runs_call_them(monkeypatch):
    bedrock_settings(monkeypatch, agent="amazon.nova-pro-v1:0")
    seen = []
    monkeypatch.setattr(check_hosts, "check_model", lambda name, method=None: seen.append((name, method)) or [])
    assert check_hosts.main(["--server"]) == 0
    assert seen == [("amazon.nova-pro-v1-0", None), ("openai.gpt-oss-120b-1-0", "json_schema")]


def test_server_fails_without_an_agent_model(monkeypatch):
    bedrock_settings(monkeypatch)
    monkeypatch.setattr(check_hosts, "check_model", lambda name, method=None: [])
    assert check_hosts.main(["--server"]) == 1


def test_server_reports_a_bad_model_server_in_its_own_words(monkeypatch, capsys):
    monkeypatch.setenv("MODEL_SERVER", "sagemaker")
    assert check_hosts.main(["--server"]) == 1
    assert "[FAIL] MODEL_SERVER\n  - MODEL_SERVER must be one of ollama, remote-api, bedrock" in capsys.readouterr().out
