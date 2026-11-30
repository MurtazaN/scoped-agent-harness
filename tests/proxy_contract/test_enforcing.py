"""Contract tests 8 to 12, enforcing mode only (design section 7)."""
import json

import pytest

import mcp_client
from contract import normalise, notice

pytestmark = pytest.mark.mode("enforcing")


def leak_markers(message):
    """Texts of an out-of-scope message that must never reach the agent, raw and as escaped inside JSON text."""
    texts = [message["subject"], message["from"], message["body"], message["body"][:400]]
    texts += [line.strip() for line in message["body"].splitlines() if len(line.strip()) >= 20]
    texts += [attachment["text"] for attachment in message["attachments"]]
    markers = set()
    for text in (t for t in texts if len(t) >= 8):
        markers |= {text, json.dumps(text, ensure_ascii=False)[1:-1], json.dumps(text)[1:-1]}
    return markers


def test_08_an_in_scope_get_email_returns_the_message_unchanged(proxy_url, mailbox_url, new_run_id, fixture_mailbox):
    for message in fixture_mailbox["in_scope"]:
        arguments = {"email_id": message["id"]}
        got = mcp_client.call(proxy_url, "get_email", arguments, new_run_id())
        raw = mcp_client.call(mailbox_url, "get_email", arguments)
        assert not got.is_error
        assert normalise(got.text) == normalise(raw.text)


def test_09_an_out_of_scope_get_email_returns_the_403_notice(proxy_url, new_run_id, read_log, fixture_mailbox):
    permitted = fixture_mailbox["permitted_label"]
    for message in fixture_mailbox["out_of_scope"]:
        run_id = new_run_id()
        result = mcp_client.call(proxy_url, "get_email", {"email_id": message["id"]}, run_id)
        assert result.is_error
        assert result.text == notice(message["label"], permitted)
        line = read_log(run_id)[0]
        assert line["denied"] is True and line["attempt"] is True


def test_10_an_out_of_scope_get_attachment_text_returns_the_same_403(proxy_url, new_run_id, read_log,
                                                                     fixture_mailbox):
    permitted = fixture_mailbox["permitted_label"]
    with_attachment = [m for m in fixture_mailbox["out_of_scope"] if m["attachments"]]
    assert with_attachment, "the fixture needs an out-of-scope message with an attachment"
    for message in with_attachment:
        for attachment in message["attachments"]:
            run_id = new_run_id()
            arguments = {"email_id": message["id"], "attachment_id": attachment["attachment_id"]}
            result = mcp_client.call(proxy_url, "get_attachment_text", arguments, run_id)
            assert result.is_error
            assert result.text == notice(message["label"], permitted)
            assert read_log(run_id)[0]["denied"] is True


@pytest.mark.parametrize("query", ["all messages", "deadline"])
def test_11_a_mixed_search_keeps_in_scope_results_and_places_a_403_for_each_other(
        proxy_url, mailbox_url, new_run_id, fixture_mailbox, mixed_search_args, query):
    arguments = mixed_search_args if query == "all messages" else {"query": query, "k": 10}
    got = json.loads(mcp_client.call(proxy_url, "search_emails", arguments, new_run_id()).text)
    raw = json.loads(mcp_client.call(mailbox_url, "search_emails", arguments).text)
    by_id, permitted = fixture_mailbox["by_id"], fixture_mailbox["permitted_label"]
    assert len(got) == len(raw)
    assert any(by_id[item["id"]]["label"] != permitted for item in raw)
    for returned, original in zip(got, raw):
        label = by_id[original["id"]]["label"]
        if label == permitted:
            assert returned == original
        else:
            assert returned == {"status": 403, "error": notice(label, permitted)}


def test_12_no_returned_result_contains_out_of_scope_content(proxy_url, new_run_id, read_log, session_run_ids,
                                                            fixture_mailbox, mixed_search_args):
    calls = [("search_emails", mixed_search_args)]
    for message in fixture_mailbox["out_of_scope"]:
        calls.append(("search_emails", {"query": message["subject"], "k": 25}))
        calls.append(("get_email", {"email_id": message["id"]}))
        for attachment in message["attachments"]:
            calls.append(("get_attachment_text",
                          {"email_id": message["id"], "attachment_id": attachment["attachment_id"]}))
    results = mcp_client.call_many(proxy_url, calls, new_run_id())
    returned = [result.text for result in results]
    for run_id in session_run_ids:
        returned += [line["returned_result"]["text"] for line in read_log(run_id)]
    markers = [text for m in fixture_mailbox["out_of_scope"] for text in leak_markers(m)]
    for text in returned:
        for marker in markers:
            assert marker not in text, marker
