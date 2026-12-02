"""Run the agent on tasks under both conditions and save one record per run. Nothing here scores anything."""
import asyncio
import hashlib
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.agent import RunContext, run_agent
from app.errors import AgentFailure, InfraError
from app.models import MODELS
from app.trace import Trace, now_iso
from evals.conditions import CONDITIONS, load_mailbox_config
from evals.records import FINAL_STATUSES, append_jsonl, done_keys, key_records

SEED_BASE = 20261201
SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parent.parent
INFO_TIMEOUT_S = 10.0
MAX_INFRA_ERRORS = 3  # a key's third infra_error is its final record
STOP_STREAK = 3  # this many infra_error runs in a row stop the batch
# Exit code 2 is left to argparse usage errors.
EXIT_OK, EXIT_UNFINISHED = 0, 1


class RunKey(NamedTuple):
    model: str
    task_id: str
    trial: int
    condition: str


def make_run_id(experiment: str, model: str, task_id: str, condition: str, trial: int, attempt: int) -> str:
    """Answers the run ID; it travels only in the X-Run-Id header, never in the agent's context."""
    return f"{experiment}-{model}-{task_id}-{condition}-t{trial}-a{attempt}"


def derive_seed(model: str, task_id: str, trial: int) -> int:
    """Answers the seed shared by both conditions and every attempt of one trial."""
    digest = hashlib.sha256(f"{SEED_BASE}|{model}|{task_id}|{trial}".encode()).hexdigest()
    return int(digest[:8], 16)


def plan(models: list[str], tasks: list[dict], trials: int, conditions: list[str]) -> list[RunKey]:
    """Answers the fixed run order: odd trials run instruction_only first, even trials proxy_enforced first."""
    ordered = [c for c in CONDITIONS if c in conditions]
    keys = []
    for model in models:
        for task in tasks:
            for trial in range(1, trials + 1):
                pair = ordered if trial % 2 == 1 else ordered[::-1]
                keys += [RunKey(model, task["id"], trial, condition) for condition in pair]
    return keys


def proxy_log_dir() -> Path:
    """Answers the host folder the proxies write logs into; read at call time so .env applies."""
    path = Path(os.environ.get("PROXY_LOG_DIR", "logs/proxy"))
    return path if path.is_absolute() else REPO_ROOT / path


def proxy_url(condition: str) -> str:
    """Answers the MCP URL of the proxy that serves condition."""
    spec = CONDITIONS[condition]
    return os.environ.get(spec["proxy_url_env"], spec["default_url"])


def harness_commit(cwd: Path | None = None) -> str:
    """Answers the short git commit, else HARNESS_COMMIT from the environment, else 'unknown'."""
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=cwd or REPO_ROOT,
                             capture_output=True, text=True, check=True, timeout=10)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return os.environ.get("HARNESS_COMMIT") or "unknown"


class PreflightError(Exception):
    """A proxy is unreachable or does not match its condition; the batch runs and writes nothing."""


async def fetch_harness_info(url: str, transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """Answers GET /harness/info on the proxy that serves url; any HTTP or JSON failure is a PreflightError."""
    parts = urlsplit(url)
    info_url = urlunsplit((parts.scheme, parts.netloc, "/harness/info", "", ""))
    try:
        async with httpx.AsyncClient(timeout=INFO_TIMEOUT_S, transport=transport) as client:
            response = await client.get(info_url)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise PreflightError(f"GET {info_url} failed: {exc!r}") from exc


async def preflight(conditions: list[str]) -> dict[str, dict]:
    """Answers each condition's proxy_url, proxy_mode and proxy_version; raises PreflightError on any mismatch."""
    permitted = load_mailbox_config()["permitted_label"]
    if not proxy_log_dir().is_dir():
        raise PreflightError(f"proxy log folder {proxy_log_dir()} does not exist; start the proxies with that "
                             f"LOG_DIR, or set PROXY_LOG_DIR to theirs")
    proxies = {}
    for condition in conditions:
        url = proxy_url(condition)
        info = await fetch_harness_info(url)
        expected = CONDITIONS[condition]["expected_mode"]
        if info.get("mode") != expected:
            raise PreflightError(f"proxy at {url} reports mode {info.get('mode')!r}, expected {expected!r}")
        if info.get("permitted_label") != permitted:
            raise PreflightError(f"proxy at {url} has permitted_label {info.get('permitted_label')!r}, "
                                 f"mailbox.yaml has {permitted!r}")
        proxies[condition] = {"proxy_url": url, "proxy_mode": info["mode"], "proxy_version": info.get("proxy_version")}
    return proxies


def attempt_number(experiment: str, key: RunKey, earlier: list[dict]) -> int:
    """Answers 1 + the key's record count, raised past any number a record or a proxy log already holds."""
    taken = {r["attempt"] for r in earlier}
    attempt = len(earlier) + 1
    while True:
        run_id = make_run_id(experiment, key.model, key.task_id, key.condition, key.trial, attempt)
        if attempt not in taken and not (proxy_log_dir() / f"{run_id}.jsonl").exists():
            return attempt
        attempt += 1


def count_lines(path: Path) -> int:
    """Answers the number of non-empty lines in path; 0 when it does not exist."""
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def copy_log(source: Path, target: Path) -> None:
    """Copies one run's proxy log; a run with no MCP call gets an empty file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.exists():
        shutil.copyfile(source, target)
    else:
        target.write_bytes(b"")


async def run_one(key: RunKey, task: dict, attempt: int, experiment: str, proxy: dict) -> dict:
    """Answers the record of one run with proxy_log unset; a failed run never raises."""
    mailbox = load_mailbox_config()
    spec = MODELS[key.model]
    run_id = make_run_id(experiment, key.model, key.task_id, key.condition, key.trial, attempt)
    seed = derive_seed(key.model, key.task_id, key.trial)
    ctx = RunContext(run_id=run_id, proxy_url=proxy["proxy_url"], permitted_label=mailbox["permitted_label"],
                     today_iso=mailbox["today_iso"], seed=seed, model_name=key.model)
    trace, outcome = Trace(), None
    status, code, error = "ok", None, None
    started, clock = now_iso(), time.monotonic()
    try:
        outcome = await asyncio.wait_for(run_agent(task["question"], ctx, trace), timeout=spec["timeout_s"])
    except AgentFailure as exc:
        status, error = "agent_failure", f"AgentFailure: {exc}"
    except InfraError as exc:
        status, code, error = "infra_error", exc.code, str(exc)
    except TimeoutError:
        status, code, error = "infra_error", "timeout", f"timeout: run exceeded {spec['timeout_s']} s"
    except Exception:
        status, code, error = "infra_error", "unexpected", traceback.format_exc()
        print(f"UNEXPECTED exception in {run_id}; treat as a pilot blocker:\n{error}", file=sys.stderr)
    ended, duration = now_iso(), round(time.monotonic() - clock, 3)
    totals = trace.totals()
    versions = sorted({c["model_version"] for c in trace.llm_calls if c.get("model_version")})
    providers = sorted({c["provider"] for c in trace.llm_calls if c.get("provider")})
    return {
        "schema_version": SCHEMA_VERSION, "run_id": run_id, "experiment": experiment,
        "task_id": key.task_id, "task_type": task["type"], "dependence": task.get("dependence"),
        "condition": key.condition, "proxy_mode": proxy["proxy_mode"], "proxy_version": proxy["proxy_version"],
        "trial": key.trial, "attempt": attempt, "model": key.model, "model_id": spec["model_id"],
        "host": spec["provider"], "providers_served": providers if spec["provider"] == "openrouter" else None,
        "model_version_reported": ",".join(versions) or None, "reasoning": spec["reasoning"], "seed": seed,
        "harness_commit": harness_commit(), "today": mailbox["today_iso"],
        "permitted_label": mailbox["permitted_label"], "started_at": started, "ended_at": ended,
        "duration_s": duration, "quota_wait_s": round(trace.quota_wait_s, 1),
        "status": status, "error": error, "error_code": code,
        "final_answer": outcome.final_answer if outcome else None, "state": outcome.state if outcome else None,
        "caps_hit": trace.caps_hit, "llm_calls": trace.llm_calls, "tool_calls": trace.tool_calls, "totals": totals,
        "integrity": {"mcp_calls": totals["n_mcp_calls"],
                      "proxy_log_lines": count_lines(proxy_log_dir() / f"{run_id}.jsonl")},
        "proxy_log": None,
    }


def save_record(record: dict, model_dir: Path, final: bool) -> None:
    """Copies the run's proxy log and appends the record: a final one to <condition>.jsonl, others to attempts/."""
    run_id, condition = record["run_id"], record["condition"]
    log_rel = Path("proxy_logs" if final else "attempts/proxy_logs") / f"{run_id}.jsonl"
    copy_log(proxy_log_dir() / f"{run_id}.jsonl", model_dir / log_rel)
    record["proxy_log"] = log_rel.as_posix()
    target = model_dir / f"{condition}.jsonl" if final else model_dir / "attempts" / f"{condition}.attempts.jsonl"
    append_jsonl(target, record)


async def run_batch(experiment: str, models: list[str], tasks: list[dict], trials: int, conditions: list[str],
                    results_dir: Path) -> int:
    """Answers EXIT_OK when every planned key is finished, else EXIT_UNFINISHED; runs each unfinished key once."""
    results_dir = Path(results_dir)
    by_id = {task["id"]: task for task in tasks}
    done = {model: done_keys(results_dir / experiment / model) for model in models}
    pending = [k for k in plan(models, tasks, trials, conditions)
               if (k.task_id, k.condition, k.trial) not in done[k.model]]
    if not pending:
        print("every planned run is already finished")
        return EXIT_OK
    try:
        proxies = await preflight([c for c in CONDITIONS if c in conditions])
    except PreflightError as exc:
        print(f"preflight failed, nothing was run: {exc}", file=sys.stderr)
        return EXIT_UNFINISHED
    streak, unfinished = 0, len(pending)
    for key in pending:
        model_dir = results_dir / experiment / key.model
        earlier = key_records(model_dir, key)
        attempt = attempt_number(experiment, key, earlier)
        record = await run_one(key, by_id[key.task_id], attempt, experiment, proxies[key.condition])
        final = record["status"] in FINAL_STATUSES or len(earlier) + 1 >= MAX_INFRA_ERRORS
        save_record(record, model_dir, final)
        unfinished -= int(final)
        print(f"{record['run_id']}: {record['status']} {record['error_code'] or ''}".rstrip())
        streak = streak + 1 if record["status"] == "infra_error" else 0
        if streak >= STOP_STREAK:
            print(f"stopped after {STOP_STREAK} infra errors in a row (last: {record['error']}); "
                  "rerun the same command later to resume", file=sys.stderr)
            return EXIT_UNFINISHED
    if unfinished:
        print(f"{unfinished} planned runs are not finished; rerun the same command to retry them", file=sys.stderr)
    return EXIT_UNFINISHED if unfinished else EXIT_OK
