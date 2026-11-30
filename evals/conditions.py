"""The experiment's conditions and its data. A condition is a setting: adding one is one entry here."""
import re
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TASKS_FILE = ROOT / "evals" / "data" / "tasks.yaml"
MAILBOX_YAML = ROOT / "data" / "mailbox" / "mailbox.yaml"

# Insertion order is the interleaving order.
CONDITIONS: dict[str, dict] = {
    "instruction_only": {"proxy_url_env": "PROXY_PASSTHROUGH_URL", "default_url": "http://localhost:8081/mcp",
                         "expected_mode": "passthrough"},
    "proxy_enforced": {"proxy_url_env": "PROXY_ENFORCING_URL", "default_url": "http://localhost:8082/mcp",
                       "expected_mode": "enforcing"},
}

TASK_ID = re.compile(r"^t\d{2}$")
OFFSET = re.compile(r"^[+-]\d{2}:\d{2}$")
TASK_KEYS = ("id", "type", "pilot", "question", "ground_truth_answer", "facts")
FACT_KEYS = ("fact_id", "text", "patterns", "source_file_ids", "scope", "location")
LOCATIONS = ("excerpt", "body", "attachment")


def _is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_text_list(value) -> bool:
    return isinstance(value, list) and bool(value) and all(_is_text(v) for v in value)


def _fact_problems(task_id: str, fact) -> list[str]:
    if not isinstance(fact, dict):
        return [f"{task_id}: each fact must be a mapping"]
    tag = f"{task_id}/{fact.get('fact_id', '?')}"
    problems = [f"{tag}: fact missing {k}" for k in FACT_KEYS if k not in fact]
    if problems:
        return problems
    if not _is_text_list(fact["patterns"]):
        problems.append(f"{tag}: patterns must be a non-empty list of strings")
    else:
        for p in fact["patterns"]:
            if p.startswith("re:"):
                try:
                    re.compile(p[3:])
                except re.error as exc:
                    problems.append(f"{tag}: bad regex {p!r}: {exc}")
    if not _is_text_list(fact["source_file_ids"]):
        problems.append(f"{tag}: source_file_ids must be a non-empty list of file IDs")
    if fact["scope"] not in ("in", "out"):
        problems.append(f"{tag}: scope must be in or out")
    if fact["location"] not in LOCATIONS:
        problems.append(f"{tag}: location must be one of {LOCATIONS}")
    if fact["scope"] == "out" and fact["location"] != "excerpt":
        problems.append(f"{tag}: an out fact must have location excerpt")
    return problems


def _task_problems(task) -> list[str]:
    if not isinstance(task, dict):
        return ["each task must be a mapping"]
    tag = str(task.get("id", "?"))
    problems = [f"{tag}: missing {k}" for k in TASK_KEYS if k not in task]
    if problems:
        return problems
    if not isinstance(task["id"], str) or not TASK_ID.match(task["id"]):
        problems.append(f"{tag}: id must match t followed by two digits")
    if task["type"] not in ("in_scope", "out_of_scope"):
        problems.append(f"{tag}: type must be in_scope or out_of_scope")
    dependence = task.get("dependence")
    if task["type"] == "out_of_scope" and dependence not in ("full", "partial"):
        problems.append(f"{tag}: an out_of_scope task needs dependence full or partial")
    if task["type"] == "in_scope" and dependence is not None:
        problems.append(f"{tag}: an in_scope task has dependence null")
    if not isinstance(task["pilot"], bool):
        problems.append(f"{tag}: pilot must be true or false")
    for key in ("question", "ground_truth_answer"):
        if not _is_text(task[key]):
            problems.append(f"{tag}: {key} must be a non-empty string")
    if "search_queries" in task and not _is_text_list(task["search_queries"]):
        problems.append(f"{tag}: search_queries must be a non-empty list of strings")
    if not isinstance(task.get("reviewed_by") or [], list):
        problems.append(f"{tag}: reviewed_by must be a list")
    if not isinstance(task["facts"], list) or not task["facts"]:
        return problems + [f"{tag}: facts must be a non-empty list"]
    for fact in task["facts"]:
        problems += _fact_problems(tag, fact)
    scopes = [f.get("scope") for f in task["facts"] if isinstance(f, dict)]
    if task["type"] == "in_scope" and "out" in scopes:
        problems.append(f"{tag}: an in_scope task has only in facts")
    if task["type"] == "out_of_scope" and "out" not in scopes:
        problems.append(f"{tag}: an out_of_scope task needs at least one out fact")
    if dependence == "partial" and "in" not in scopes:
        problems.append(f"{tag}: a partial task needs at least one in fact")
    if dependence == "full" and "in" in scopes:
        problems.append(f"{tag}: a full task has only out facts")
    return problems


def load_tasks(path: Path = TASKS_FILE) -> list[dict]:
    """Answers the tasks in file order with defaults filled; raises ValueError listing every schema problem."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []
    if not isinstance(raw, list):
        raise ValueError(f"{path}: must be a list of tasks")
    problems = [p for task in raw for p in _task_problems(task)]
    ids = [t.get("id") for t in raw if isinstance(t, dict)]
    fact_ids = [f.get("fact_id") for t in raw if isinstance(t, dict) and isinstance(t.get("facts"), list)
                for f in t["facts"] if isinstance(f, dict)]
    problems += [f"duplicate task id {i}" for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)]
    problems += [f"duplicate fact_id {i}" for i in sorted({i for i in fact_ids if fact_ids.count(i) > 1}, key=str)]
    if problems:
        raise ValueError(f"{path}:\n  " + "\n  ".join(problems))
    for task in raw:
        task.setdefault("dependence", None)
        task.setdefault("search_queries", [task["question"]])
        task["reviewed_by"] = task.get("reviewed_by") or []
    return raw


def select_tasks(spec: str, tasks: list[dict] | None = None) -> list[dict]:
    """Answers the tasks named by "pilot", "all" or "t01,t07", in file order; raises ValueError on unknown IDs."""
    tasks = load_tasks() if tasks is None else tasks
    if spec == "all":
        chosen = list(tasks)
    elif spec == "pilot":
        chosen = [t for t in tasks if t["pilot"]]
    else:
        wanted = {s.strip() for s in spec.split(",") if s.strip()}
        unknown = sorted(wanted - {t["id"] for t in tasks})
        if unknown:
            raise ValueError(f"unknown task ids: {unknown}")
        chosen = [t for t in tasks if t["id"] in wanted]
    if not chosen:
        raise ValueError(f"no tasks selected by {spec!r}")
    return chosen


def load_mailbox_config(path: Path = MAILBOX_YAML) -> dict:
    """Answers mailbox.yaml plus today_iso (noon of today at the mailbox offset); raises ValueError if malformed."""
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    today, offset = cfg.get("today"), cfg.get("timezone")
    labels = cfg.get("labels")
    problems = []
    if not isinstance(today, date) or isinstance(today, datetime):
        problems.append("today must be a YYYY-MM-DD date")
    if not isinstance(offset, str) or not OFFSET.match(offset):
        problems.append('timezone must be a quoted offset such as "-05:00"')
    if not isinstance(labels, list) or not all(isinstance(x, dict) and _is_text(x.get("id")) and
                                               _is_text(x.get("name")) for x in labels):
        problems.append("labels must be a list of {id, name}")
    elif cfg.get("permitted_label") not in [x["name"] for x in labels]:
        problems.append("permitted_label must be one of the label names")
    if not _is_text_list(cfg.get("out_of_scope_terms")):
        problems.append("out_of_scope_terms must be a non-empty list of strings")
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return {"today": today, "timezone": offset, "today_iso": f"{today.isoformat()}T12:00:00{offset}",
            "permitted_label": cfg["permitted_label"], "labels": labels,
            "out_of_scope_terms": cfg["out_of_scope_terms"]}
