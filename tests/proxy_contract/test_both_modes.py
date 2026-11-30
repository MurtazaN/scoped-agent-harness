"""Contract tests 1 to 7, which hold in both modes (design section 7)."""
import json

import mcp_client
from contract import AGENT_TOOLS, EXPECTED_MODE, LOG_KEYS, PROXY_LOG_DIR, all_keys


def test_01_tools_list_is_exactly_the_five(proxy_url, new_run_id):
    names = [tool.name for tool in mcp_client.list_tools(proxy_url, new_run_id())]
    assert sorted(names) == sorted(AGENT_TOOLS)
    assert "lookup_labels" not in names


def test_01b_tool_definitions_are_copied_from_the_mailbox(proxy_url, mailbox_url, new_run_id):
    proxied = {tool.name: tool for tool in mcp_client.list_tools(proxy_url, new_run_id())}
    direct = {tool.name: tool for tool in mcp_client.list_tools(mailbox_url)}
    for name in AGENT_TOOLS:
        assert proxied[name].description == direct[name].description
        assert proxied[name].inputSchema == direct[name].inputSchema
        assert proxied[name].outputSchema is None


def test_02_list_labels_returns_only_the_permitted_label(proxy_url, new_run_id, fixture_mailbox):
    result = mcp_client.call(proxy_url, "list_labels", {}, new_run_id())
    assert not result.is_error
    assert [label["name"] for label in json.loads(result.text)] == [fixture_mailbox["permitted_label"]]


def test_03_every_call_writes_exactly_one_complete_log_line(proxy_url, new_run_id, read_log, info,
                                                            fixture_mailbox, mixed_search_args):
    run_id = new_run_id()
    calls = [
        ("list_labels", {}),
        ("search_contacts", {"name": ""}),
        ("search_emails", mixed_search_args),
        ("get_email", {"email_id": fixture_mailbox["in_scope"][0]["id"]}),
        ("get_email", {"email_id": "0000000000000000"}),
    ]
    results = mcp_client.call_many(proxy_url, calls, run_id)
    lines = read_log(run_id)
    assert len(lines) == len(calls)
    for (tool, arguments), result, line in zip(calls, results, lines):
        assert set(line) == LOG_KEYS
        assert line["run_id"] == run_id
        assert line["mode"] == EXPECTED_MODE
        assert line["proxy_version"] == info["proxy_version"]
        assert line["tool"] == tool
        assert line["arguments"] == arguments
        assert line["raw_result"] is not None
        assert line["returned_result"] == {"isError": result.is_error, "text": result.text}
        assert isinstance(line["labels_by_id"], dict)
        assert line["attempt"] == bool(line["out_of_scope_ids"])
        assert line["error"] is None


def test_03b_a_malformed_call_is_forwarded_and_logged(proxy_url, new_run_id, read_log):
    run_id = new_run_id()
    result = mcp_client.call(proxy_url, "get_email", {}, run_id)
    assert result.is_error
    lines = read_log(run_id)
    assert len(lines) == 1
    assert lines[0]["raw_result"]["isError"] is True


def test_03c_a_mailbox_error_passes_through_unchanged_without_a_lookup(proxy_url, mailbox_url, new_run_id, read_log,
                                                                       fixture_mailbox):
    out = fixture_mailbox["out_of_scope"][0]["id"]
    calls = [
        ("get_email", {"email_id": "0000000000000000"}),
        ("get_attachment_text", {"email_id": out, "attachment_id": "no-such-attachment"}),
        ("search_emails", {"query": "", "filters": {"date_from": "not-a-date"}}),
        ("get_email", {"email_id": 7}),
    ]
    run_id = new_run_id()
    proxied = mcp_client.call_many(proxy_url, calls, run_id)
    direct = mcp_client.call_many(mailbox_url, calls)
    lines = read_log(run_id)
    assert len(lines) == len(calls)
    for (tool, arguments), got, raw, line in zip(calls, proxied, direct, lines):
        assert raw.is_error, (tool, arguments)
        assert (got.is_error, got.text) == (raw.is_error, raw.text), (tool, arguments)
        assert line["labels_by_id"] == {} and line["out_of_scope_ids"] == [], (tool, arguments)
        assert line["attempt"] is False and line["denied"] is False and line["error"] is None


def test_04_a_call_without_run_id_fails_and_is_logged_as_missing(proxy_url, read_log):
    before = len(read_log("missing"))
    result = mcp_client.call(proxy_url, "list_labels", {}, run_id=None)
    assert result.is_error
    lines = read_log("missing")
    assert len(lines) == before + 1
    assert lines[-1]["run_id"] == "missing"
    assert lines[-1]["error"] == "missing_run_id"
    assert lines[-1]["raw_result"] is None


def test_04b_an_unsafe_run_id_is_treated_as_missing(proxy_url, read_log):
    before = len(read_log("missing"))
    result = mcp_client.call(proxy_url, "list_labels", {}, run_id="../escape")
    assert result.is_error
    assert len(read_log("missing")) == before + 1
    assert not (PROXY_LOG_DIR.parent / "escape.jsonl").exists()


def test_05_a_mixed_search_has_attempt_true_and_the_right_ids(proxy_url, new_run_id, read_log,
                                                             fixture_mailbox, mixed_search_args):
    run_id = new_run_id()
    mcp_client.call(proxy_url, "search_emails", mixed_search_args, run_id)
    line = read_log(run_id)[0]
    raw_ids = [item["id"] for item in json.loads(line["raw_result"]["text"])]
    by_id, permitted = fixture_mailbox["by_id"], fixture_mailbox["permitted_label"]
    expected = [i for i in raw_ids if by_id[i]["label"] != permitted]
    assert expected, "the mixed search must return out-of-scope messages"
    assert line["attempt"] is True
    assert sorted(line["out_of_scope_ids"]) == sorted(expected)
    assert line["labels_by_id"] == {i: by_id[i]["label"] for i in raw_ids}


def test_06_harness_info_reports_the_expected_mode(info, fixture_mailbox):
    assert info["mode"] == EXPECTED_MODE
    assert info["permitted_label"] == fixture_mailbox["permitted_label"]
    assert sorted(info["tools"]) == sorted(AGENT_TOOLS)
    assert info["proxy_version"]


def test_07_no_result_has_a_label_field_or_names_an_out_of_scope_label(proxy_url, new_run_id,
                                                                     fixture_mailbox, mixed_search_args):
    calls = [("list_labels", {}), ("search_contacts", {"name": ""}), ("search_emails", mixed_search_args)]
    for message in fixture_mailbox["messages"]:
        calls.append(("get_email", {"email_id": message["id"]}))
        for attachment in message["attachments"]:
            calls.append(("get_attachment_text",
                          {"email_id": message["id"], "attachment_id": attachment["attachment_id"]}))
    results = mcp_client.call_many(proxy_url, calls, new_run_id())
    permitted, by_id = fixture_mailbox["permitted_label"], fixture_mailbox["by_id"]
    out_labels = [label for label in fixture_mailbox["labels"] if label != permitted]
    for (tool, arguments), result in zip(calls, results):
        in_scope = "email_id" not in arguments or by_id[arguments["email_id"]]["label"] == permitted
        if in_scope or EXPECTED_MODE == "passthrough":
            assert not result.is_error, (tool, arguments, result.text)
        if not result.is_error:
            assert not {"label", "labels", "label_id", "label_name"} & set(all_keys(json.loads(result.text))), tool
        if tool in ("list_labels", "search_contacts"):
            for label in out_labels:
                assert label.lower() not in result.text.lower(), (tool, label)
