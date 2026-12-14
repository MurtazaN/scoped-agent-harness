"""Runs the tasks, judges both conditions, exports answers to label and scores, in one command; rerun it to resume.
Needs the mailbox and both proxies up: the Docker entrypoint starts them, natively scripts/start_stack.sh does.
"""
import argparse
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/ is not a package, so put the repo root on the path

from dotenv import load_dotenv  # noqa: E402

from app.models import MODELS, load_model  # noqa: E402
from evals.conditions import CONDITIONS  # noqa: E402
from evals.judge import JUDGE_MODEL  # noqa: E402
from evals.records import answer_key_path  # noqa: E402

AGENT_MODEL = "qwen-3.8-27b"  # run_eval.py's default
STOPPED_EXIT = 143  # 128 + SIGTERM, as a shell reports a stopped command


class Stopped(BaseException):
    """SIGTERM or SIGINT arrived; a BaseException, so check_model's `except Exception` cannot swallow it."""


def _stop(signum, frame) -> None:
    raise Stopped(signal.Signals(signum).name)


def run_step(command: list[str]) -> int:
    """Runs one harness command from the repository root and answers its exit code; a stop terminates it first."""
    print(f"pipeline: {' '.join(command[1:])}", flush=True)
    process = subprocess.Popen(command, cwd=ROOT)
    try:
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def check_model(name: str) -> str | None:
    """One short request to MODELS[name]: answers why it failed, or None when the model replied."""
    try:
        load_model(name, seed=None).invoke("Reply with the word OK.")
    except Exception as exc:  # a wrong key or host fails every run the same way
        return f"{name}: {type(exc).__name__}: {exc}"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the tasks, judge both conditions, export answers and score.")
    parser.add_argument("--experiment", default="full_run",
                        help="results go to <results-dir>/<experiment>/<model>/; default full_run")
    parser.add_argument("--tasks", default="all", help='"pilot", "all", or comma-separated task ids; default all')
    parser.add_argument("--runs", type=int, default=1, help="trials of each task and condition; default 1")
    parser.add_argument("--model", default=AGENT_MODEL, help=f"the agent's MODELS key; default {AGENT_MODEL}")
    parser.add_argument("--judge", default=JUDGE_MODEL, help=f"the judge's MODELS key; default {JUDGE_MODEL}")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--skip-check", action="store_true", help="skip the one request to each model before the runs")
    args = parser.parse_args(argv)
    for flag, key in (("--model", args.model), ("--judge", args.judge)):
        if key not in MODELS:
            parser.error(f"{flag} {key!r} is not a MODELS key; choose from {list(MODELS)}")

    results = (ROOT / args.results_dir).resolve()
    folder = results / args.experiment / args.model
    python = sys.executable
    handlers = {sig: signal.signal(sig, _stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        if not args.skip_check:
            problems = [problem for problem in map(check_model, (args.model, args.judge)) if problem]
            if problems:
                print("pipeline: a model did not answer, so nothing ran:\n  " + "\n  ".join(problems),
                      file=sys.stderr)
                return 1

        status = {"run_eval": run_step([python, "run_eval.py", "--experiment", args.experiment, "--model", args.model,
                                        "--tasks", args.tasks, "--runs", str(args.runs),
                                        "--results-dir", str(results)])}
        if status["run_eval"] == 2:  # a usage error, so there is nothing to judge
            return 2
        records = [folder / f"{condition}.jsonl" for condition in CONDITIONS]
        for path in (p for p in records if p.exists()):
            status[f"judge_eval {path.stem}"] = run_step([python, "judge_eval.py", "--judge", args.judge, str(path)])
        # Only a finished experiment is sampled, and an existing answer key is never touched.
        if status["run_eval"] == 0 and not (folder / "agent_answers.json").exists() \
                and not answer_key_path(folder).exists():
            status["export"] = run_step([python, "judge_eval.py", "--export-answers", str(folder)])
        if any(path.exists() for path in records):
            status["score_eval"] = run_step([python, "score_eval.py", str(folder)])
        print("pipeline: " + ", ".join(f"{name} exit {code}" for name, code in status.items()), flush=True)
        if not any(status.values()):
            print(f"pipeline: done; the summary is {folder / 'summary.md'}", flush=True)
        return 0 if not any(status.values()) else 1
    except Stopped as stop:
        print(f"pipeline: stopped by {stop}", file=sys.stderr)
        return STOPPED_EXIT
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    sys.exit(main())
