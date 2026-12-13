"""Runs the whole experiment in one command: checks both models, runs the tasks, judges and scores the answers, and
mirrors the results folder to S3. It is the Docker image's default command.

    python scripts/run_pipeline.py --experiment pilot --tasks pilot --runs 1
    EXPERIMENT=final TASKS=all RUNS=5 RESULTS_S3_URI=s3://my-bucket/harness python scripts/run_pipeline.py

Each flag falls back to the environment (EXPERIMENT, TASKS, RUNS), so an ECS task needs only environment variables.
The mailbox and both proxies must be running: the image's entrypoint starts them, and natively scripts/start_stack.sh.
Exit code 0 means every run is finished, judged and scored; 1 means rerun the same command to resume; 2 is a usage
error; 143 means the pipeline was stopped, after saving what it had.
"""
import argparse
import re
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # scripts/ is not a package, so put the repo root on the path

from dotenv import load_dotenv  # noqa: E402

from app.models import MODELS, server_models, setting  # noqa: E402
from evals.conditions import CONDITIONS  # noqa: E402
from evals.judge import JUDGE_METHOD  # noqa: E402
from scripts.check_hosts import check_model  # noqa: E402

SYNC_EVERY_S = 300  # how often a running batch's results go to S3
STOPPED_EXIT = 143  # 128 + SIGTERM, as a shell reports a stopped command


class Stopped(Exception):
    """SIGTERM or SIGINT arrived, for example ECS stopping the task; the results are saved before the exit."""


def _stop(signum, frame) -> None:
    raise Stopped(signal.Signals(signum).name)


def parse_s3_uri(uri: str) -> tuple[str, str]:
    """The bucket and the key prefix of s3://bucket/prefix; raises ValueError for anything else."""
    parts = urlsplit(uri)
    if parts.scheme != "s3" or not parts.netloc:
        raise ValueError(f"RESULTS_S3_URI must look like s3://bucket/prefix, not {uri!r}")
    return parts.netloc, parts.path.strip("/")


class S3Folder:
    """One results folder, mirrored at s3://<bucket>/<prefix>/<experiment>/<model>/."""

    def __init__(self, client, uri: str, experiment: str, model: str, workers: int = 16) -> None:
        self.bucket, base = parse_s3_uri(uri)
        self.client, self.workers = client, workers
        self.prefix = "/".join(part for part in (base, experiment, model) if part)

    def __str__(self) -> str:
        return f"s3://{self.bucket}/{self.prefix}/"

    def download(self, folder: Path) -> int:
        """Copies the S3 folder into folder when folder does not exist yet, so a new container resumes the runs an
        earlier one finished; answers the number of files. An existing folder is newer than S3, so it is kept."""
        if folder.exists():
            return 0
        staging = folder.with_name(folder.name + ".s3-download")
        count = 0
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=self.prefix + "/"):
            for item in page.get("Contents", []):
                relative = item["Key"][len(self.prefix) + 1:]
                target = (staging / relative).resolve()
                # Folder markers are skipped, and so is a key that would land outside the folder.
                if not relative or relative.endswith("/") or not target.is_relative_to(staging.resolve()):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(self.client.get_object(Bucket=self.bucket, Key=item["Key"])["Body"].read())
                count += 1
        if count:
            staging.rename(folder)  # all or nothing: a failed download leaves no partial folder to resume from
        return count

    def upload(self, folder: Path) -> int:
        """Copies every file in folder to the S3 folder, replacing what is there; answers the number of files."""
        files = sorted(path for path in folder.rglob("*") if path.is_file()) if folder.exists() else []

        def put(path: Path) -> None:
            key = f"{self.prefix}/{path.relative_to(folder).as_posix()}"
            self.client.put_object(Bucket=self.bucket, Key=key, Body=path.read_bytes())

        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            list(pool.map(put, files))
        return len(files)


def run_step(command: list[str], sync=None) -> int:
    """Runs one harness command from the repository root and answers its exit code; while it runs, sync() is called
    every SYNC_EVERY_S seconds. A Stopped signal stops the command first."""
    print(f"pipeline: {' '.join(command[1:])}", flush=True)
    process = subprocess.Popen(command, cwd=ROOT)
    try:
        while True:
            try:
                return process.wait(timeout=SYNC_EVERY_S if sync else None)
            except subprocess.TimeoutExpired:
                sync()
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def check_models(model: str, judge: str) -> list[str]:
    """One request to the agent and the judge, made as the runs make them, so a wrong model ID, region or key stops
    the pipeline before any run is recorded as an infra_error."""
    problems = []
    for name, method in ((model, None), (judge, JUDGE_METHOD)):
        try:
            problems += check_model(name, method)
        except Exception as exc:  # report every failure the same way, as check_hosts.py does
            problems.append(f"{name}: {type(exc).__name__}: {exc}")
    return problems


def s3_folder(experiment: str, model: str) -> S3Folder | None:
    """The S3 mirror RESULTS_S3_URI names, or None when it is not set."""
    uri = setting("RESULTS_S3_URI")
    if not uri:
        return None
    parse_s3_uri(uri)  # a bad URI is a usage error before any AWS client exists
    import boto3  # only a run that saves to S3 needs it
    from botocore.config import Config

    # boto3 itself reads only AWS_DEFAULT_REGION, so AWS_REGION, which the Bedrock client reads, is passed on here.
    client = boto3.client("s3", region_name=setting("AWS_REGION") or None,
                          config=Config(retries={"mode": "standard", "total_max_attempts": 5}))
    return S3Folder(client, uri, experiment, model)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")  # a native run; the image has no .env and reads the real environment
    parser = argparse.ArgumentParser(description="Check the models, run the tasks, judge, score, and save to S3.")
    parser.add_argument("--experiment", default=setting("EXPERIMENT") or "pilot",
                        help="results go to results/<experiment>/<model>/ (env EXPERIMENT; default pilot)")
    parser.add_argument("--tasks", default=setting("TASKS") or "pilot",
                        help='"pilot", "all", or comma-separated task ids (env TASKS; default pilot)')
    parser.add_argument("--runs", type=int, default=setting("RUNS") or "1",
                        help="trials of each task and condition (env RUNS; default 1)")
    parser.add_argument("--model", help="the agent's MODELS key; default: the agent MODEL_SERVER picks")
    parser.add_argument("--judge", help="the judge's MODELS key; default: the judge MODEL_SERVER picks")
    parser.add_argument("--results-dir", default="results", help="default results")
    parser.add_argument("--skip-check", action="store_true", help="skip the request to each model before the runs")
    args = parser.parse_args(argv)
    # run_eval.py's rule, checked first because the experiment names a folder the S3 download writes into
    if not re.fullmatch(r"[A-Za-z0-9._]+", args.experiment) or not args.experiment.strip("."):
        parser.error("--experiment may hold only letters, digits, '.' and '_', and not only dots")
    try:
        default_model, default_judge = server_models()  # also adds the Bedrock models to MODELS
    except ValueError as exc:
        parser.error(str(exc))
    model, judge = args.model or default_model, args.judge or default_judge
    if not model:
        parser.error("MODEL_SERVER=bedrock needs BEDROCK_MODEL, the Bedrock model the agent runs; or pass --model")
    for flag, key in (("--model", model), ("--judge", judge)):
        if key not in MODELS:
            parser.error(f"{flag} {key!r} is not a MODELS key; choose from {list(MODELS)}")
    if model == judge:
        parser.error(f"the judge must be a different model from the agent, {model!r}: a model judging itself is biased")
    folder = (ROOT / args.results_dir / args.experiment / model).resolve()
    try:
        s3 = s3_folder(args.experiment, model)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"pipeline: agent {model} ({MODELS[model]['model_id']}), judge {judge} ({MODELS[judge]['model_id']}); "
          f"experiment {args.experiment}, tasks {args.tasks}, {args.runs} run(s); results in {folder}"
          + (f", saved to {s3}" if s3 else ""), flush=True)
    handlers = {sig: signal.signal(sig, _stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    python = sys.executable
    try:
        if s3 and folder.exists():
            print(f"pipeline: {folder} exists, so it is resumed as it is, not downloaded", flush=True)
        elif s3:
            print(f"pipeline: downloaded {s3.download(folder)} files from {s3}", flush=True)
        if not args.skip_check:
            problems = check_models(model, judge)
            if problems:
                print("pipeline: a model check failed, so nothing was run:\n  " + "\n  ".join(problems),
                      file=sys.stderr)
                return 1

        def sync() -> None:
            try:
                s3.upload(folder)
            except Exception as exc:  # a failed mirror must not stop the batch; the final upload retries it
                print(f"pipeline: could not save to {s3}: {exc!r}", file=sys.stderr)

        status = {"run_eval": run_step([python, "run_eval.py", "--experiment", args.experiment, "--model", model,
                                        "--tasks", args.tasks, "--runs", str(args.runs), "--results-dir",
                                        str(folder.parent.parent)], sync if s3 else None)}
        if status["run_eval"] == 2:
            return 2
        records = [folder / f"{condition}.jsonl" for condition in CONDITIONS]
        for path in (p for p in records if p.exists()):
            status[f"judge_eval {path.stem}"] = run_step([python, "judge_eval.py", "--judge", judge, str(path)])
        if any(path.exists() for path in records):
            status["score_eval"] = run_step([python, "score_eval.py", str(folder)])
        print("pipeline: " + ", ".join(f"{name} exit {code}" for name, code in status.items()), flush=True)
        return 0 if not any(status.values()) else 1
    except Stopped as stop:
        print(f"pipeline: stopped by {stop}; saving the results", file=sys.stderr)
        return STOPPED_EXIT
    finally:
        for sig in handlers:
            signal.signal(sig, signal.SIG_IGN)  # the final upload must not be interrupted
        try:
            if s3:
                print(f"pipeline: uploaded {s3.upload(folder)} files to {s3}", flush=True)
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())
