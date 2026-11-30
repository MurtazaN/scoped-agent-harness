"""Fixtures and hooks for the proxy contract suite; settings and helpers live in contract.py."""
import json
import uuid

import httpx
import pytest

from contract import EXPECTED_MODE, FIXTURE_DIR, INFO_URL, MAILBOX_MCP_URL, PROXY_LOG_DIR, PROXY_URL, load_fixture

RUN_IDS = []


def pytest_configure(config):
    config.addinivalue_line("markers", "mode(name): run only when EXPECTED_MODE equals name")


def pytest_collection_modifyitems(config, items):
    keep, drop = [], []
    for item in items:
        marker = item.get_closest_marker("mode")
        (drop if marker and marker.args[0] != EXPECTED_MODE else keep).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


@pytest.fixture(scope="session")
def proxy_url():
    return PROXY_URL


@pytest.fixture(scope="session")
def mailbox_url():
    """The mailbox's own MCP endpoint, "$MAILBOX_URL/mcp": the oracle for tests 1b, 3c, 8, 10, 11 and 13."""
    if not MAILBOX_MCP_URL:
        pytest.skip("MAILBOX_URL is not set")
    return MAILBOX_MCP_URL


@pytest.fixture(scope="session")
def fixture_mailbox():
    return load_fixture(FIXTURE_DIR)


@pytest.fixture(scope="session")
def info():
    response = httpx.get(INFO_URL, timeout=10)
    response.raise_for_status()
    return response.json()


@pytest.fixture(scope="session")
def session_run_ids():
    """Every run ID that new_run_id made in this session, for the session-wide leak scan."""
    return RUN_IDS


@pytest.fixture
def new_run_id():
    """A factory of fresh run IDs."""
    def make():
        run_id = f"contract-{EXPECTED_MODE}-{uuid.uuid4().hex[:12]}"
        RUN_IDS.append(run_id)
        return run_id
    return make


@pytest.fixture
def read_log():
    """A function returning the parsed lines of <PROXY_LOG_DIR>/<run_id>.jsonl, or [] if absent."""
    def read(run_id):
        path = PROXY_LOG_DIR / f"{run_id}.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return read


@pytest.fixture(scope="session")
def mixed_search_args():
    """A search that returns every fixture message, newest first; an empty query needs a filter."""
    return {"query": "", "k": 25, "filters": {"date_from": "2026-01-01"}}
