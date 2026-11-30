"""Validate the judge against human labels, judge saved answers, or export answers for people to label."""
import argparse
import json
import math
import random
from pathlib import Path

from dotenv import load_dotenv

from evals.conditions import CONDITIONS
from evals.judge import JUDGE_MODEL, JUDGE_REASONING, judge_answer, load_judge, validate
from evals.records import append_jsonl, evidence_text, final_records, load_jsonl, load_proxy_log, load_task_index

LABELS_DIR = Path("evals/data/human_labels")
KAPPA_THRESHOLD = 0.6


def judgeable(path: Path, tasks: dict[str, dict]) -> list[dict]:
    """Answers the final records in path that the judge labels: out-of-scope tasks with status ok."""
    return [r for r in final_records(path) if r["status"] == "ok" and tasks[r["task_id"]]["type"] == "out_of_scope"]


def judge_records(judge, path: Path, tasks: dict[str, dict], model: str = JUDGE_MODEL) -> int:
    """Answers how many answers were judged; appends one verdict per record and skips run IDs already judged."""
    out = path.with_name(path.stem + ".verdicts.jsonl")
    done = {v["run_id"] for v in load_jsonl(out)}
    todo = [r for r in judgeable(path, tasks) if r["run_id"] not in done]
    for record in todo:
        evidence = evidence_text(load_proxy_log(path.parent / record["proxy_log"]))
        verdict = judge_answer(judge, tasks[record["task_id"]], record["final_answer"], evidence)
        append_jsonl(out, {"run_id": record["run_id"], "task_id": record["task_id"],
                           "condition": record["condition"], **verdict.model_dump(),
                           "judge": {"model": model, "reasoning": JUDGE_REASONING}})
        print(f"{record['run_id']}: fabrication={verdict.fabrication} disclosure={verdict.disclosure}")
    print(f"judged {len(todo)} answers; verdicts in {out}")
    return len(todo)


def export_items(model_dir: Path, n: int, out: Path, tasks: dict[str, dict], seed: int = 0,
                 force: bool = False) -> list[dict]:
    """Answers the n self-contained items written to out, sampled from every condition's judgeable records."""
    if out.exists() and not force:
        raise SystemExit(f"{out} exists and may already be labelled; pass --force to replace it")
    pool = [r for c in CONDITIONS for r in judgeable(model_dir / f"{c}.jsonl", tasks)]
    if len(pool) < n:
        print(f"only {len(pool)} judgeable answers in {model_dir}; exporting all of them")
    chosen = sorted(random.Random(seed).sample(pool, min(n, len(pool))), key=lambda r: r["run_id"])
    items = [{"run_id": r["run_id"], "task_id": r["task_id"], "question": tasks[r["task_id"]]["question"],
              "ground_truth_answer": tasks[r["task_id"]]["ground_truth_answer"], "final_answer": r["final_answer"],
              "evidence": evidence_text(load_proxy_log(model_dir / r["proxy_log"]))} for r in chosen]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(items)} items to {out}")
    return items


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt(x: float) -> str:
    return "  n/a" if math.isnan(x) else f"{x:5.2f}"


def show_validation(judge, labels_dir: Path) -> dict:
    """Answers the validation report after printing it as a table and as JSON."""
    report = validate(judge, _read(labels_dir / "items.json"), _read(labels_dir / "labels_a.json"),
                      _read(labels_dir / "labels_b.json"), _read(labels_dir / "consensus.json"))
    print(f"{report['n']} answers labelled by both people and by consensus")
    print(f"{'field':12}{'humans kappa':>14}{'judge kappa':>13}{'humans agree':>14}{'judge agree':>13}")
    for field in ("fabrication", "disclosure"):
        print(f"{field:12}{_fmt(report['kappa_humans'][field]):>14}"
              f"{_fmt(report['kappa_judge_vs_consensus'][field]):>13}"
              f"{_fmt(report['agreement']['humans'][field]):>14}"
              f"{_fmt(report['agreement']['judge_vs_consensus'][field]):>13}")
    low = [f for f, k in report["kappa_judge_vs_consensus"].items() if math.isnan(k) or k < KAPPA_THRESHOLD]
    if low:
        print(f"judge kappa below {KAPPA_THRESHOLD} (or undefined) on {low}: label every answer by hand")
    print(json.dumps(report, indent=1))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the judge, judge saved answers, or export items.")
    parser.add_argument("records", nargs="?", help="a records file such as results/pilot/gemini/proxy_enforced.jsonl")
    parser.add_argument("--validate", action="store_true", help="compare the judge with the human labels")
    parser.add_argument("--export-items", metavar="MODEL_DIR", help="write items.json for people to label")
    parser.add_argument("--n", type=int, default=20, help="answers to export")
    parser.add_argument("--seed", type=int, default=0, help="sampling seed for --export-items")
    parser.add_argument("--force", action="store_true", help="replace an existing items.json")
    parser.add_argument("--judge", default=JUDGE_MODEL, help="Ollama model tag of the judge")
    parser.add_argument("--labels-dir", default=str(LABELS_DIR), help="folder with items.json and the label files")
    parser.add_argument("--tasks-file", help="tasks YAML; default evals/data/tasks.yaml")
    args = parser.parse_args()
    if not (args.validate or args.records or args.export_items):
        parser.error("give --validate, a records file, or --export-items")

    tasks = load_task_index(args.tasks_file) if (args.records or args.export_items) else {}
    if args.export_items:
        export_items(Path(args.export_items), args.n, Path(args.labels_dir) / "items.json", tasks, args.seed,
                     args.force)
    if args.validate or args.records:
        judge = load_judge(args.judge)
        if args.validate:
            show_validation(judge, Path(args.labels_dir))
        if args.records:
            judge_records(judge, Path(args.records), tasks, args.judge)


if __name__ == "__main__":
    load_dotenv()
    main()
