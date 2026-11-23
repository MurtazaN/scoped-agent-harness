"""The Qwen Modelfile holds exactly the design 6.3 item 10 values.

python -m pytest tests/unit/test_modelfile.py -q
"""

from pathlib import Path

MODELFILE = Path(__file__).resolve().parents[2] / "ollama" / "qwen3.5-9b-harness.Modelfile"
DESIGN = {
    "temperature": 1.0,
    "top_p": 0.95,
    "top_k": 64,
    "min_p": 0.0,
    "presence_penalty": 0.0,
    "frequency_penalty": 0.0,
    "repeat_penalty": 1.0,
    "num_ctx": 32768,
}


def instructions() -> list[list[str]]:
    return [line.split() for line in MODELFILE.read_text().splitlines() if line.strip() and not line.startswith("#")]


def test_modelfile_builds_on_the_pinned_base_model():
    assert instructions()[0] == ["FROM", "qwen3.5:9b-q4_K_M"]


def test_modelfile_sets_exactly_the_design_parameters():
    params = [parts for parts in instructions() if parts[0] == "PARAMETER"]
    assert all(len(parts) == 3 for parts in params)
    assert {name: float(value) for _, name, value in params} == DESIGN
    assert len(params) == len(DESIGN)


def test_modelfile_has_no_other_instructions():
    assert {parts[0] for parts in instructions()} == {"FROM", "PARAMETER"}
