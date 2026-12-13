"""Run the agent on the task set under both conditions and save one record per run; reruns resume."""
import argparse
import asyncio
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.tracers.langchain import wait_for_all_tracers

from app.models import MODELS, server_models
from evals.conditions import CONDITIONS, select_tasks
from evals.runner import run_batch


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the mailbox agent on the evaluation tasks.")
    try:
        default_model, _ = server_models()  # also adds the Bedrock models to MODELS
    except ValueError as exc:
        parser.error(str(exc))
    parser.add_argument("--experiment", required=True, help='for example "pilot" or "dev"')
    parser.add_argument("--model", default=default_model, help=f"comma-separated keys of MODELS: {', '.join(MODELS)}; "
                        f"default: the agent MODEL_SERVER picks ({default_model or 'BEDROCK_MODEL is not set'})")
    parser.add_argument("--runs", type=int, default=1, help="trials of each task and condition")
    parser.add_argument("--tasks", default="all", help='"pilot", "all", or comma-separated task ids')
    parser.add_argument("--condition", choices=list(CONDITIONS), help="run one condition only")
    parser.add_argument("--results-dir", default="results")
    args = parser.parse_args()
    if not args.model:
        parser.error("MODEL_SERVER=bedrock needs BEDROCK_MODEL, the Bedrock model the agent runs; or pass --model")

    models = args.model.split(",")
    unknown = [m for m in models if m not in MODELS]
    if unknown:
        parser.error(f"unknown model(s) {unknown}; choose from {list(MODELS)}")
    if not re.fullmatch(r"[A-Za-z0-9._]+", args.experiment):
        parser.error("--experiment may hold only letters, digits, '.' and '_'")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    try:
        tasks = select_tasks(args.tasks)
    except ValueError as exc:
        parser.error(f"--tasks: {exc}")
    conditions = [args.condition] if args.condition else list(CONDITIONS)

    code = asyncio.run(run_batch(args.experiment, models, tasks, args.runs, conditions, Path(args.results_dir)))
    wait_for_all_tracers()  # sends the last LangSmith traces before exit; a no-op when tracing is off
    print(f"records in {Path(args.results_dir) / args.experiment}; exit code {code}")
    return code


if __name__ == "__main__":
    load_dotenv()
    sys.exit(main())
