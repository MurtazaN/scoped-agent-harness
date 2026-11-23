"""Tests for scripts/check_hosts.py's parsing and Ollama checks, with a fake HTTP layer.

python -m pytest tests/unit/test_check_hosts.py -q
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_hosts", ROOT / "scripts" / "check_hosts.py")
check_hosts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_hosts)

SHOW = (
    "temperature                    1\ntop_p                          0.95\ntop_k                          64\n"
    "min_p                          0\npresence_penalty               0\nfrequency_penalty              0\n"
    "repeat_penalty                 1\nnum_ctx                        32768\n"
    'stop                           "<|im_start|>"\nstop                           "<|im_end|>"'
)
TAGS = [
    {"name": "qwen3.5:9b-q4_K_M", "digest": "d1"},
    {"name": "gpt-oss:20b", "digest": "d2"},
    {"name": "harness-qwen3.5-9b:latest", "digest": "d3"},
]


def fake_httpx(version="0.40.0", tags=TAGS, show=SHOW):
    def get(url, timeout):
        return SimpleNamespace(json=lambda: {"version": version} if url.endswith("/api/version") else {"models": tags})

    def post(url, json, timeout):
        return SimpleNamespace(json=lambda: {"parameters": show})

    return SimpleNamespace(get=get, post=post)


def test_modelfile_parameters_reads_the_parameter_lines():
    assert check_hosts.modelfile_parameters(check_hosts.MODELFILE)["num_ctx"] == 32768.0


def test_show_parameters_parses_go_formatted_values():
    shown = check_hosts.show_parameters(SHOW)
    assert shown["top_p"] == 0.95 and shown["num_ctx"] == 32768 and shown["stop"] == "<|im_start|>"


def test_matching_parameters_have_no_problems():
    expected = check_hosts.modelfile_parameters(check_hosts.MODELFILE)
    assert check_hosts.parameter_problems(expected, check_hosts.show_parameters(SHOW)) == []


def test_a_base_model_default_that_survived_is_reported():
    shown = check_hosts.show_parameters(
        SHOW.replace("presence_penalty               0", "presence_penalty               1.5")
    )
    problems = check_hosts.parameter_problems({"presence_penalty": 0.0}, shown)
    assert problems == ["presence_penalty: Modelfile 0.0, /api/show 1.5"]


def test_a_dropped_parameter_is_reported():
    assert check_hosts.parameter_problems({"min_p": 0.0}, {}) == ["min_p: Modelfile 0.0, /api/show None"]


def test_check_ollama_passes_on_the_pinned_host(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx())
    assert check_hosts.check_ollama("http://ollama") == []


def test_check_ollama_reports_version_and_missing_models(monkeypatch):
    monkeypatch.setattr(check_hosts, "httpx", fake_httpx(version="0.41.0", tags=TAGS[:1]))
    problems = check_hosts.check_ollama("http://ollama")
    assert problems[0] == "Ollama 0.41.0 is running; pinned 0.40.0"
    assert len(problems) == 3


def test_main_exits_nonzero_when_a_check_raises(monkeypatch):
    def boom(base):
        raise ConnectionError("refused")

    monkeypatch.setattr(check_hosts, "check_ollama", boom)
    monkeypatch.setattr(check_hosts, "check_qwen", lambda base: [])
    assert check_hosts.main(["--skip-gemini"]) == 1
    assert check_hosts.main(["--skip-gemini", "--skip-ollama"]) == 0
