"""Tests for the mailbox server: store, search, tool results, and one real streamable-HTTP session.

    python -m pytest tests/unit/test_mailbox_server.py -q
"""
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mailbox_server.store import ContentError, Message, Store, body_excerpt, load_store, message_id, parse_message

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "mailbox"
EST = timezone(timedelta(hours=-5))


@pytest.fixture(scope="module")
def store():
    return load_store(FIXTURE)


def file_ids(messages):
    return [m.file_id for m in messages]


def make(file_id, body, day=10, label="Course-Material"):
    return Message(file_id=file_id, label=label, folder=label, sender="X <x@northeastern.example>",
                   to=("Student <student@northeastern.example>",), date=datetime(2026, 11, day, 9, 0, tzinfo=EST),
                   subject="note", body=body)


def tiny(*messages):
    return Store(config={"labels": []}, messages=list(messages), contacts=[])


def write_message(tmp_path, front_matter: str, body: str = "body") -> Path:
    path = tmp_path / "Course-Material" / "cm-009.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"---\n{front_matter}---\n{body}\n")
    return path


HEAD = 'file_id: cm-009\nfrom: "A <a@x.example>"\nto: ["S <s@x.example>"]\nsubject: "s"\n'


# --- Task 1: store -------------------------------------------------------------

def test_fixture_loads_eight_messages_with_aware_dates(store):
    assert len(store.messages) == 8
    assert sorted({m.label for m in store.messages}) == ["Course-Material", "Housing", "Registrar"]
    assert all(m.date.tzinfo is not None for m in store.messages)
    assert store.by_id[message_id("cm-001")].attachments[0].filename == "week7-notes.pdf"
    assert [c["name"] for c in store.contacts] == ["Ada Rao", "Ben Ortiz"]


def test_message_id_is_sha256_prefix_and_unique(store):
    assert message_id("cm-001") == hashlib.sha256(b"cm-001").hexdigest()[:16]
    ids = [m.id for m in store.messages]
    assert len(set(ids)) == len(ids) and all(len(i) == 16 for i in ids)


def test_parse_rejects_missing_front_matter(tmp_path):
    path = tmp_path / "cm-009.md"
    path.write_text("no header\n")
    with pytest.raises(ContentError, match="front matter"):
        parse_message(path)


def test_parse_rejects_two_labels(tmp_path):
    path = write_message(tmp_path, HEAD + "label: [Course-Material, Registrar]\ndate: 2026-11-10T09:00:00-05:00\n")
    with pytest.raises(ContentError, match="label"):
        parse_message(path)


def test_parse_rejects_a_date_without_offset(tmp_path):
    path = write_message(tmp_path, HEAD + "label: Course-Material\ndate: 2026-11-10 09:00:00\n")
    with pytest.raises(ContentError, match="UTC offset"):
        parse_message(path)


def test_parse_accepts_a_quoted_iso_date_and_strips_the_body(tmp_path):
    path = write_message(tmp_path, HEAD + 'label: Course-Material\ndate: "2026-11-10T09:00:00-05:00"\n', "  body  ")
    m = parse_message(path)
    assert m.date.isoformat() == "2026-11-10T09:00:00-05:00" and m.body == "body" and m.folder == "Course-Material"


def test_body_excerpt_is_the_first_400_characters():
    assert body_excerpt("x" * 500) == "x" * 400


def test_load_rejects_a_contact_that_is_not_a_mapping(tmp_path):
    (tmp_path / "mailbox.yaml").write_text((FIXTURE / "mailbox.yaml").read_text())
    (tmp_path / "contacts.yaml").write_text("- just a string\n")
    with pytest.raises(ContentError, match="contacts.yaml"):
        load_store(tmp_path)


def test_load_without_a_messages_folder_gives_an_empty_mailbox(tmp_path):
    (tmp_path / "mailbox.yaml").write_text((FIXTURE / "mailbox.yaml").read_text())
    assert load_store(tmp_path).messages == [] and load_store(tmp_path).contacts == []


# --- Task 2: search ------------------------------------------------------------
import os  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

from mailbox_server.search import STOPWORDS, search, tokenize  # noqa: E402


def test_mixed_search_returns_every_label_that_matches(store):
    assert set(file_ids(search(store, "deadline", 10, None))) == {"cm-002", "rg-001", "hs-001"}


def test_label_filter_keeps_only_that_label_case_insensitively(store):
    assert file_ids(search(store, "deadline", 10, {"labels": ["course-material"]})) == ["cm-002"]


def test_unknown_label_matches_nothing(store):
    assert search(store, "deadline", 10, {"labels": ["Secret"]}) == []


def test_empty_filter_values_impose_no_constraint(store):
    assert len(search(store, "deadline", 10, {"labels": [], "sender": ""})) == 3


def test_sender_filter_is_a_case_insensitive_substring(store):
    assert set(file_ids(search(store, "", 10, {"sender": "ADA RAO"}))) == {"cm-001", "cm-003"}
    assert set(file_ids(search(store, "", 10, {"sender": "b.ortiz@"}))) == {"cm-002", "cm-004"}


def test_date_bounds_are_inclusive_and_accept_a_timestamp_prefix(store):
    assert file_ids(search(store, "", 10, {"date_from": "2026-11-12", "date_to": "2026-11-12"})) == ["cm-002"]
    assert file_ids(search(store, "", 10, {"date_from": "2026-11-19T00:00:00-05:00"})) == ["hs-002"]


def test_bad_date_raises_value_error(store):
    with pytest.raises(ValueError, match="date_from"):
        search(store, "deadline", 10, {"date_from": "next week"})


def test_empty_query_returns_filtered_messages_newest_first(store):
    got = file_ids(search(store, "", 10, {"labels": ["Course-Material"]}))
    assert got == ["cm-004", "cm-003", "cm-002", "cm-001"]


def test_empty_query_without_filters_returns_nothing(store):
    assert search(store, "", 10, None) == []
    assert search(store, "", 10, {"labels": [], "sender": ""}) == []


def test_tokenize_drops_function_words_but_keeps_may():
    assert tokenize("What do the Week 7 lecture notes say?") == ["week", "7", "lecture", "notes"]
    assert tokenize("Due in May, please tell me") == ["due", "may"]
    assert {"the", "what", "when", "do", "say", "tell", "about", "please"} <= STOPWORDS


def test_function_words_do_not_pull_in_out_of_scope_mail(store):
    got = search(store, "What do the Week 7 lecture notes say?", 10, None)
    assert file_ids(got)[:1] == ["cm-001"]
    assert not {m.label for m in got} & {"Registrar", "Housing"}


def test_all_stopword_query_behaves_like_an_empty_query(store):
    assert search(store, "What is it about?", 10, None) == []
    got = file_ids(search(store, "What is it about?", 10, {"labels": ["Course-Material"]}))
    assert got == ["cm-004", "cm-003", "cm-002", "cm-001"]


def test_higher_term_frequency_ranks_first():
    s = tiny(make("a-1", "zebra once and filler words here"), make("a-2", "zebra zebra and filler words here"))
    assert file_ids(search(s, "zebra", 10, None)) == ["a-2", "a-1"]


def test_ties_break_by_newest_date_then_id():
    s = tiny(make("b-1", "same text", day=9), make("b-2", "same text", day=11), make("b-3", "same text", day=11))
    newest = sorted(["b-2", "b-3"], key=message_id)
    assert file_ids(search(s, "same", 10, None)) == newest + ["b-1"]


def test_non_matching_messages_are_excluded_and_attachments_not_indexed(store):
    assert search(store, "zzzz", 10, None) == []
    assert search(store, "ReAct", 10, None) == []


def test_sender_text_is_searchable(store):
    assert set(file_ids(search(store, "ortiz", 10, None))) == {"cm-002", "cm-004"}


def test_ranking_is_identical_under_different_hash_seeds():
    code = ("from pathlib import Path; from mailbox_server.store import load_store; "
            "from mailbox_server.search import search; "
            f"s = load_store(Path({str(FIXTURE)!r})); "
            "print([m.file_id for m in search(s, 'deadline room week fee december', 10, None)])")
    outputs = {subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True,
                              env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2", "3")}
    assert len(outputs) == 1


# --- Task 3: tool results and the FastMCP layer ---------------------------------
import asyncio  # noqa: E402
import json  # noqa: E402

from mcp.types import CallToolResult  # noqa: E402

from mailbox_server.server import (ToolFailure, build_server, get_attachment_text_result,  # noqa: E402
                                   get_email_result, list_labels_result, lookup_labels_result,
                                   search_contacts_result, search_emails_result)
from mailbox_server.store import EXCERPT_CHARS  # noqa: E402


def test_list_labels_returns_every_label(store):
    names = [label["name"] for label in list_labels_result(store)]
    assert names == ["Course-Material", "Registrar", "Financial-Aid", "Housing"]


def test_search_contacts_matches_name_or_email(store):
    assert [c["name"] for c in search_contacts_result(store, "rao")] == ["Ada Rao"]
    assert len(search_contacts_result(store, "NORTHEASTERN")) == 2
    assert search_contacts_result(store, "nobody") == []


def test_search_result_shape_truncation_and_no_label(store):
    rows = search_emails_result(store, "proposal", 10, None)
    row = next(r for r in rows if r["id"] == message_id("cm-003"))
    assert list(row) == ["id", "sender", "subject", "date", "body", "truncated", "attachments"]
    assert len(row["body"]) == EXCERPT_CHARS and row["truncated"] is True
    assert "label" not in json.dumps(rows)
    notes = next(r for r in search_emails_result(store, "", 25, {"sender": "a.rao"}) if r["id"] == message_id("cm-001"))
    assert notes["truncated"] is False and notes["date"] == "2026-11-10T14:30:00-05:00"
    assert notes["attachments"] == [{"attachment_id": "a1", "filename": "week7-notes.pdf",
                                     "mime_type": "application/pdf"}]


EVERYTHING = {"date_from": "2026-01-01"}


def test_k_is_clamped_to_1_and_25(store):
    assert len(search_emails_result(store, "", 0, EVERYTHING)) == 1
    assert len(search_emails_result(store, "", 99, EVERYTHING)) == 8


def test_result_ids_never_reveal_file_ids(store):
    text = json.dumps(search_emails_result(store, "", 25, EVERYTHING))
    assert len(json.loads(text)) == 8 and not any(m.file_id in text for m in store.messages)


def test_get_email_returns_full_body_and_single_message_thread(store):
    email = get_email_result(store, message_id("cm-003"))
    assert email["body"] == store.by_id[message_id("cm-003")].body
    assert email["thread"] == {"thread_id": message_id("cm-003"), "message_count": 1}
    assert email["to"] == ["Student <student@northeastern.example>"]


def test_unknown_ids_raise_404(store):
    with pytest.raises(ToolFailure, match="^404 Not found"):
        get_email_result(store, "0000000000000000")
    with pytest.raises(ToolFailure, match="^404 Not found"):
        get_attachment_text_result(store, message_id("cm-001"), "a9")


def test_attachment_text_has_no_message_id(store):
    got = get_attachment_text_result(store, message_id("cm-001"), "a1")
    assert set(got) == {"filename", "mime_type", "text"} and "ReAct" in got["text"]


def test_lookup_labels_omits_unknown_ids(store):
    got = lookup_labels_result(store, [message_id("rg-001"), message_id("cm-002"), "ffffffffffffffff"])
    assert got == {message_id("rg-001"): "Registrar", message_id("cm-002"): "Course-Material"}


def test_in_process_404_is_an_error_result_with_exact_text(store):
    result = asyncio.run(build_server(store).call_tool("get_email", {"email_id": "nope"}))
    assert isinstance(result, CallToolResult) and result.isError
    assert result.content[0].text.startswith("404 Not found")


def test_in_process_bad_date_is_a_400_error_result(store):
    args = {"query": "deadline", "filters": {"date_from": "soon"}}
    result = asyncio.run(build_server(store).call_tool("search_emails", args))
    assert isinstance(result, CallToolResult) and result.content[0].text.startswith("400 Bad request")


def test_non_ascii_is_not_escaped_and_the_excerpt_counts_characters():
    args = {"query": "", "filters": {"sender": "x@"}}
    content = asyncio.run(build_server(tiny(make("u-1", "é" * 500))).call_tool("search_emails", args))
    assert len(content) == 1 and "é" in content[0].text and "\\u00e9" not in content[0].text
    assert len(json.loads(content[0].text)[0]["body"]) == EXCERPT_CHARS


# --- Task 4: end to end over streamable HTTP -------------------------------------
import socket  # noqa: E402
import time  # noqa: E402

import httpx  # noqa: E402
from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402

TOOLS = {"list_labels", "search_contacts", "search_emails", "get_email", "get_attachment_text", "lookup_labels"}


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def server_url():
    port = free_port()
    env = {**os.environ, "MAILBOX_DATA_DIR": str(FIXTURE), "MAILBOX_PORT": str(port), "MAILBOX_HOST": "127.0.0.1"}
    proc = subprocess.Popen([sys.executable, "-m", "mailbox_server"], cwd=ROOT, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 20
        while True:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if proc.poll() is not None or time.monotonic() > deadline:
                proc.kill()
                raise RuntimeError(f"mailbox server did not start: {proc.stdout.read().decode()}")
            time.sleep(0.2)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


async def session_calls(url):
    async with streamable_http_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            calls = [("search_emails", {"query": "deadline", "k": 10}),
                     ("get_email", {"email_id": "0000000000000000"}),
                     ("get_attachment_text", {"email_id": message_id("rg-001"), "attachment_id": "a1"}),
                     ("search_emails", {"query": "deadline", "k": "ten"})]
            return tools, [await session.call_tool(name, args) for name, args in calls]


def test_end_to_end_one_json_text_and_no_structured_content(server_url):
    tools, (mixed, missing, attachment, invalid) = asyncio.run(session_calls(server_url))
    assert {t.name for t in tools.tools} == TOOLS
    assert all(t.outputSchema is None for t in tools.tools)
    for result in (mixed, missing, attachment, invalid):
        assert len(result.content) == 1 and result.content[0].type == "text"
        assert result.structuredContent is None
    rows = json.loads(mixed.content[0].text)
    assert not mixed.isError and {r["id"] for r in rows} == {message_id(f) for f in ("cm-002", "rg-001", "hs-001")}
    assert missing.isError and missing.content[0].text.startswith("404 Not found")
    assert json.loads(attachment.content[0].text)["filename"] == "tuition-statement.pdf"
    assert invalid.isError and invalid.content[0].text.startswith("Error executing tool search_emails")
