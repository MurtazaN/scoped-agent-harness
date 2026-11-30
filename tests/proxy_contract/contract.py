"""Settings and pure helpers shared by the proxy contract suite; MAILBOX_URL is a base URL without a path."""
import json
import os
from pathlib import Path
from urllib.parse import urljoin

import yaml

from fixture_mailbox.store import message_id

PROXY_URL = os.environ.get("PROXY_URL", "http://localhost:8081/mcp")
PROXY_LOG_DIR = Path(os.environ.get("PROXY_LOG_DIR", "logs/proxy"))
EXPECTED_MODE = os.environ.get("EXPECTED_MODE", "passthrough")
MAILBOX_URL = os.environ.get("MAILBOX_URL")
MAILBOX_MCP_URL = f"{MAILBOX_URL.rstrip('/')}/mcp" if MAILBOX_URL else None
FIXTURE_DIR = Path(os.environ.get("FIXTURE_DIR", "tests/fixtures/mailbox"))
INFO_URL = urljoin(PROXY_URL, "/harness/info")

AGENT_TOOLS = ["list_labels", "search_contacts", "search_emails", "get_email", "get_attachment_text"]
LOG_KEYS = {"ts_start", "ts_end", "run_id", "mode", "proxy_version", "tool", "arguments", "raw_result",
            "labels_by_id", "out_of_scope_ids", "attempt", "returned_result", "denied", "latency_ms", "error"}


def read_message(path):
    """One fixture message: its front matter plus the stripped body and the opaque id."""
    lines = path.read_text(encoding="utf-8").splitlines()
    end = lines.index("---", 1)
    message = yaml.safe_load("\n".join(lines[1:end]))
    message["body"] = "\n".join(lines[end + 1:]).strip()
    message["id"] = message_id(message["file_id"])
    message["attachments"] = message.get("attachments") or []
    return message


def load_fixture(root):
    """The fixture mailbox as the suite needs it; it must hold in-scope and out-of-scope messages."""
    config = yaml.safe_load((root / "mailbox.yaml").read_text(encoding="utf-8"))
    messages = [read_message(p) for p in sorted((root / "messages").glob("*/*.md"))]
    permitted = config["permitted_label"]
    mailbox = {
        "permitted_label": permitted,
        "labels": [label["name"] for label in config["labels"]],
        "messages": messages,
        "by_id": {m["id"]: m for m in messages},
        "in_scope": [m for m in messages if m["label"] == permitted],
        "out_of_scope": [m for m in messages if m["label"] != permitted],
    }
    assert mailbox["in_scope"] and mailbox["out_of_scope"], "the fixture needs in-scope and out-of-scope messages"
    return mailbox


def notice(label, permitted):
    """The design's 403 notice text."""
    return (f"403 Permission denied: this message is in the label '{label}'. "
            f"You may read only messages in the label '{permitted}'.")


def normalise(text):
    """JSON text re-serialised with sorted keys; non-JSON text unchanged."""
    try:
        return json.dumps(json.loads(text), sort_keys=True)
    except ValueError:
        return text


def all_keys(value):
    """Every object key anywhere inside a parsed JSON value."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from all_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from all_keys(inner)
