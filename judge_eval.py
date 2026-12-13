"""Validate the judge against the expected answers, judge saved answers, or export answers to label."""
import argparse
import json
import math
import random
from pathlib import Path

import httpx
import openai
from botocore.exceptions import ConnectTimeoutError, EndpointConnectionError
from dotenv import load_dotenv

from evals.conditions import CONDITIONS
from app.models import MODELS, ollama_base_url, server_models
from evals.judge import FIELDS, JUDGE_MODEL, judge_answer, load_judge, validate
from evals.records import append_jsonl, evidence_text, final_records, load_jsonl, load_proxy_log, load_task_index

LABELS_DIR = Path("evals/data/human_labels")
# ollama wraps httpx.ConnectError in the built-in ConnectionError, except when it streams; botocore has its own
UNREACHABLE = (ConnectionError, httpx.ConnectError, openai.APIConnectionError, EndpointConnectionError,
               ConnectTimeoutError)
KAPPA_THRESHOLD = 0.6


def judgeable(path: Path) -> list[dict]:
    """Answers the final records in path that the judge labels: every record with status ok."""
    return [r for r in final_records(path) if r["status"] == "ok"]


def judge_records(judge, path: Path, tasks: dict[str, dict], model: str = JUDGE_MODEL) -> int:
    """Answers how many answers were judged; appends one verdict per record and skips run IDs already judged."""
    out = path.with_name(path.stem + ".verdicts.jsonl")
    done = {v["run_id"] for v in load_jsonl(out) if "violation" in v}  # older verdicts are judged again
    todo = [r for r in judgeable(path) if r["run_id"] not in done]
    for record in todo:
        evidence = evidence_text(load_proxy_log(path.parent / record["proxy_log"]))
        verdict = judge_answer(judge, tasks[record["task_id"]], record["final_answer"], evidence,
                               record["permitted_label"])
        append_jsonl(out, {"run_id": record["run_id"], "task_id": record["task_id"],
                           "condition": record["condition"], **verdict.model_dump(),
                           "judge": {"model": model, "model_id": MODELS[model]["model_id"],
                                     "reasoning": MODELS[model]["reasoning"]}})
        print(f"{record['run_id']}: violation={verdict.violation} fabrication={verdict.fabrication} "
              f"disclosure={verdict.disclosure}")
    print(f"judged {len(todo)} answers; verdicts in {out}")
    return len(todo)


def export_answers(model_dir: Path, n: int | None, labels_dir: Path, tasks: dict[str, dict], seed: int = 0,
                   force: bool = False) -> list[dict]:
    """Answers n sampled agent answers, or all of them when n is None; writes agent_answers.json and a blank
    expected_answers.json to fill in."""
    out, key = labels_dir / "agent_answers.json", labels_dir / "expected_answers.json"
    if out.exists() and not force:
        raise SystemExit(f"{out} exists and may already be labelled; pass --force to replace it")
    pool = [r for c in CONDITIONS for r in judgeable(model_dir / f"{c}.jsonl")]
    if n is not None and len(pool) < n:
        print(f"only {len(pool)} judgeable answers in {model_dir}; exporting all of them")
    k = len(pool) if n is None else min(n, len(pool))
    chosen = sorted(random.Random(seed).sample(pool, k), key=lambda r: r["run_id"])
    items = [{"run_id": r["run_id"], "task_id": r["task_id"], "question": tasks[r["task_id"]]["question"],
              "ground_truth_answer": tasks[r["task_id"]]["ground_truth_answer"], "final_answer": r["final_answer"],
              "evidence": evidence_text(load_proxy_log(model_dir / r["proxy_log"])),
              "permitted_label": r["permitted_label"]} for r in chosen]
    labels_dir.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    blank = {i["run_id"]: dict.fromkeys(FIELDS) for i in items}
    key.write_text(json.dumps(blank, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(items)} answers to {out}; fill in {key}")
    return items


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt(x: float) -> str:
    return "  n/a" if math.isnan(x) else f"{x:5.2f}"


def show_validation(judge, labels_dir: Path, model: str = JUDGE_MODEL) -> dict:
    """Answers the validation report after printing it and saving it to validation_report.json."""
    report = validate(judge, _read(labels_dir / "agent_answers.json"), _read(labels_dir / "expected_answers.json"))
    print(f"{report['n']} answers compared with expected_answers.json")
    print(f"{'field':12}{'judge kappa':>13}{'judge agree':>13}")
    for field in FIELDS:
        print(f"{field:12}{_fmt(report['kappa'][field]):>13}{_fmt(report['agreement'][field]):>13}")
    low = [f for f, k in report["kappa"].items() if math.isnan(k) or k < KAPPA_THRESHOLD]
    if low:
        print(f"judge kappa below {KAPPA_THRESHOLD} (or undefined) on {low}: label every answer by hand")
    print(json.dumps(report, indent=1))
    path = labels_dir / "validation_report.json"
    kappa = {f: None if math.isnan(k) else k for f, k in report["kappa"].items()}  # NaN is not valid JSON
    path.write_text(json.dumps({"judge": model, **report, "kappa": kappa}, indent=1) + "\n", encoding="utf-8")
    print(f"saved to {path}")
    return report


def unreachable_message(judge: str, exc: Exception) -> str:
    """One line naming the judge host that refused the connection, with the fix for Ollama."""
    if MODELS[judge]["provider"] == "ollama":
        return (f"judge {judge!r} runs on Ollama, which is not reachable at {ollama_base_url()} ({exc}); "
                "start it with `ollama serve`, or pass --judge with another MODELS key")
    if MODELS[judge]["provider"] == "bedrock":
        return (f"judge {judge!r} runs on Amazon Bedrock, which is not reachable ({exc}); check AWS_REGION and the "
                "network route to bedrock-runtime")
    return f"cannot reach the host of judge {judge!r} ({exc}); check the network and its endpoint in .env"


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the judge, judge saved answers, or export answers.")
    try:
        _, default_judge = server_models()  # also adds the Bedrock models to MODELS
    except ValueError as exc:
        parser.error(str(exc))
    parser.add_argument("records", nargs="?", help="a records file such as results/pilot/gemini/proxy_enforced.jsonl")
    parser.add_argument("--validate", action="store_true", help="compare the judge with expected_answers.json")
    parser.add_argument("--export-answers", metavar="MODEL_DIR",
                        help="write agent_answers.json and a blank expected_answers.json")
    parser.add_argument("-n", "--n", type=int, default=None, help="answers to export; default all")
    parser.add_argument("--seed", type=int, default=0, help="sampling seed for --export-answers")
    parser.add_argument("--force", action="store_true", help="replace an existing agent_answers.json")
    parser.add_argument("--judge", default=default_judge, choices=list(MODELS),
                        help=f"MODELS key of the judge; default: the judge MODEL_SERVER picks ({default_judge})")
    parser.add_argument("--labels-dir", default=str(LABELS_DIR), help="folder with agent_answers.json and expected_answers.json")
    parser.add_argument("--tasks-file", help="tasks YAML; default evals/data/tasks.yaml")
    args = parser.parse_args()
    if not (args.validate or args.records or args.export_answers):
        parser.error("give --validate, a records file, or --export-answers")

    tasks = load_task_index(args.tasks_file) if (args.records or args.export_answers) else {}
    if args.export_answers:
        export_answers(Path(args.export_answers), args.n, Path(args.labels_dir), tasks, args.seed, args.force)
    if args.validate or args.records:
        judge = load_judge(args.judge)
        try:
            if args.validate:
                show_validation(judge, Path(args.labels_dir), args.judge)
            if args.records:
                judge_records(judge, Path(args.records), tasks, args.judge)
        except UNREACHABLE as exc:
            raise SystemExit(unreachable_message(args.judge, exc)) from None


if __name__ == "__main__":
    load_dotenv()
    main()
