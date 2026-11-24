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
    {"name": "qwen3.5:9b-q4_K_M", "digest": "d1"},
    {"name": "gpt-oss:20b", "digest": "d2"},
    {"name": "harness-qwen3.5-9b:latest", "digest": "d3"},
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
    assert len(check_hosts.check_ollama("http://ollama")) == 2


def test_main_exits_nonzero_when_a_check_raises(monkeypatch):
    def boom(base):
        raise ConnectionError("refused")

    monkeypatch.setattr(check_hosts, "check_ollama", boom)
    monkeypatch.setattr(check_hosts, "check_qwen", lambda base: [])
    assert check_hosts.main(["--skip-gemini"]) == 1
    assert check_hosts.main(["--skip-gemini", "--skip-ollama"]) == 0
