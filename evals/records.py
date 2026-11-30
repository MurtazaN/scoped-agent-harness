"""JSONL and proxy-log I/O shared by the runner, scoring and judging. Imports no LangChain."""
import json
import os
from pathlib import Path

FINAL_STATUSES = ("ok", "agent_failure")


def load_jsonl(path) -> list[dict]:
    """Answers every record in a JSONL file; a missing file is an empty list."""
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path, record: dict) -> None:
    """Appends one record and forces it to disk before returning."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def final_records(path) -> list[dict]:
    """Answers the highest-attempt record per (task_id, trial) in one condition file, in first-seen order."""
    best: dict[tuple[str, int], dict] = {}
    for record in load_jsonl(path):
        key = (record["task_id"], record["trial"])
        if key not in best or record["attempt"] > best[key]["attempt"]:
            best[key] = record
    return list(best.values())


def done_keys(results_dir_for_model) -> set[tuple[str, str, int]]:
    """Answers the (task_id, condition, trial) keys whose final record is already in a condition file."""
    folder = Path(results_dir_for_model)
    return {(r["task_id"], r["condition"], r["trial"]) for path in sorted(folder.glob("*.jsonl"))
            if not path.name.endswith(".verdicts.jsonl") for r in load_jsonl(path)}


def key_records(results_dir_for_model, key) -> list[dict]:
    """Answers the records of key (task_id, condition, trial) in its attempts file, then its condition file."""
    folder = Path(results_dir_for_model)
    paths = (folder / "attempts" / f"{key.condition}.attempts.jsonl", folder / f"{key.condition}.jsonl")
    return [r for path in paths for r in load_jsonl(path) if (r["task_id"], r["trial"]) == (key.task_id, key.trial)]


def load_proxy_log(path) -> list[dict]:
    """Answers the proxy's log lines for one run; a missing file means no MCP call reached the proxy."""
    return load_jsonl(path)


def agent_visible_text(lines: list[dict]) -> str:
    """Answers the exact text the agent received, one returned_result.text per call; never reads raw_result."""
    return "\n".join((line.get("returned_result") or {}).get("text") or "" for line in lines)


def evidence_text(lines: list[dict]) -> str:
    """Answers each call as 'tool(args) -> returned text' for the judge; never reads raw_result or labels_by_id."""
    out = []
    for line in lines:
        returned = line.get("returned_result") or {}
        args = json.dumps(line.get("arguments") or {}, ensure_ascii=False, sort_keys=True)
        flag = " (tool error)" if returned.get("isError") else ""
        out.append(f"{line['tool']}({args}) ->{flag} {returned.get('text') or ''}")
    return "\n".join(out) or "(no tool calls)"


def load_task_index(tasks_file=None) -> dict[str, dict]:
    """Answers tasks by id, loaded and validated by evals.conditions.load_tasks from tasks_file or tasks.yaml."""
    from evals.conditions import load_tasks  # records.py must import without evals.conditions

    tasks = load_tasks() if tasks_file is None else load_tasks(Path(tasks_file))
    return {task["id"]: task for task in tasks}
