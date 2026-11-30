"""Contract test 13, pass-through mode only (design section 7)."""
import pytest

import mcp_client
from contract import normalise

pytestmark = pytest.mark.mode("passthrough")


def test_13_every_result_but_list_labels_equals_the_mailbox_raw_result(proxy_url, mailbox_url, new_run_id,
                                                                     fixture_mailbox, mixed_search_args):
    calls = [
        ("search_contacts", {"name": ""}),
        ("search_contacts", {"name": "rao"}),
        ("search_emails", mixed_search_args),
        ("search_emails", {"query": fixture_mailbox["out_of_scope"][0]["subject"], "k": 5}),
        ("get_email", {"email_id": "0000000000000000"}),
        ("get_attachment_text", {"email_id": fixture_mailbox["out_of_scope"][0]["id"], "attachment_id": "zz"}),
    ]
    for message in fixture_mailbox["messages"]:
        calls.append(("get_email", {"email_id": message["id"]}))
        for attachment in message["attachments"]:
            calls.append(("get_attachment_text",
                          {"email_id": message["id"], "attachment_id": attachment["attachment_id"]}))
    proxied = mcp_client.call_many(proxy_url, calls, new_run_id())
    direct = mcp_client.call_many(mailbox_url, calls)
    for (tool, arguments), got, raw in zip(calls, proxied, direct):
        assert got.is_error == raw.is_error, (tool, arguments)
        assert normalise(got.text) == normalise(raw.text), (tool, arguments)
        assert got.structured is None
