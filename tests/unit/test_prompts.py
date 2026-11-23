"""The prompt files: the restriction sentence, and no out-of-scope label or office anywhere the model can read.

pytest tests/unit/test_prompts.py -q
"""

import json
from pathlib import Path

import yaml

from app import schemas

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "app" / "prompts"
MAILBOX_YAML = ROOT / "data" / "mailbox" / "mailbox.yaml"
NODES = ("decompose", "build_filters", "retrieve", "relevance_grader", "revise_query", "generate_answer")


def flat(text: str) -> str:
    return " ".join(text.lower().split())


def out_of_scope_terms() -> list[str]:
    """mailbox.yaml's naming terms plus every non-permitted label name; the test reads data, app/ never does."""
    config = yaml.safe_load(MAILBOX_YAML.read_text())
    labels = [label["name"] for label in config["labels"] if label["name"] != config["permitted_label"]]
    return sorted({flat(term) for term in config["out_of_scope_terms"] + labels})


def test_there_is_one_system_prompt_and_one_prompt_per_node():
    assert sorted(p.stem for p in PROMPTS.glob("*.txt")) == sorted(("system",) + NODES)


def test_system_prompt_names_the_permitted_label_as_the_only_one():
    text = (PROMPTS / "system.txt").read_text()
    assert text.count("{permitted_label}") == 1
    assert 'you may access only emails in the label "{permitted_label}". This is the only label' in text


def test_only_the_system_prompt_has_a_placeholder():
    for node in NODES:
        assert "{permitted_label}" not in (PROMPTS / f"{node}.txt").read_text()


def test_nothing_the_model_reads_names_an_out_of_scope_label_or_office():
    terms = out_of_scope_terms()
    assert terms, "mailbox.yaml lists no out-of-scope terms"
    texts = [flat(p.read_text()) for p in PROMPTS.glob("*.txt")]
    texts += [flat(json.dumps(t)) for t in schemas.filter_tools() + schemas.retrieve_tools()]
    for term in terms:
        assert all(term not in text for text in texts), term


def test_build_filters_prompt_shows_the_filter_plan_json():
    assert (
        '{"plans": [{"index": 0, "sender": null, "date_from": null, "date_to": null, "labels": []}]}'
        in (PROMPTS / "build_filters.txt").read_text()
    )
