"""scripts/run_pipeline.py with its commands, model checks and S3 replaced by fakes, or S3 by a botocore Stubber.

python -m pytest tests/unit/test_run_pipeline.py -q
"""
import signal
import sys
import time
from datetime import datetime, timezone

import boto3
import pytest
from botocore.stub import Stubber

from scripts import run_pipeline

CLAUDE = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"


@pytest.fixture
def pipeline(monkeypatch, tmp_path):
    """Runs main() with fake steps: run_eval writes both condition files unless told otherwise; answers the calls."""
    # Set even when empty, so a developer's .env cannot fill them in.
    for name in ("MODEL_SERVER", "BEDROCK_MODEL", "BEDROCK_JUDGE_MODEL", "EXPERIMENT", "TASKS", "RUNS",
                 "RESULTS_S3_URI"):
        monkeypatch.setenv(name, "")
    calls, codes, checked = [], {}, []
    monkeypatch.setattr(run_pipeline, "check_models", lambda model, judge: checked.append((model, judge)) or [])

    def fake_step(command, sync=None):
        script, args = command[1], command[2:]
        calls.append([script, *args])
        if script == "run_eval.py" and codes.get("writes", True):
            folder = tmp_path / args[args.index("--experiment") + 1] / args[args.index("--model") + 1]
            folder.mkdir(parents=True, exist_ok=True)
            for condition in ("instruction_only", "proxy_enforced"):
                (folder / f"{condition}.jsonl").write_text("{}\n")
        if isinstance(codes.get(script), BaseException):
            raise codes[script]
        return codes.get(script, 0)

    monkeypatch.setattr(run_pipeline, "run_step", fake_step)

    def run(*argv):
        return run_pipeline.main([*argv, "--results-dir", str(tmp_path)])

    return type("Pipeline", (), {"run": staticmethod(run), "calls": calls, "codes": codes, "checked": checked,
                                 "dir": tmp_path})


def test_the_pipeline_checks_runs_judges_both_conditions_and_scores(pipeline):
    assert pipeline.run("--experiment", "dev", "--tasks", "t01", "--runs", "2") == 0
    folder = pipeline.dir / "dev" / "qwen-3.8-27b"
    assert pipeline.checked == [("qwen-3.8-27b", "gpt-oss-120b")]
    assert pipeline.calls == [
        ["run_eval.py", "--experiment", "dev", "--model", "qwen-3.8-27b", "--tasks", "t01", "--runs", "2",
         "--results-dir", str(pipeline.dir)],
        ["judge_eval.py", "--judge", "gpt-oss-120b", str(folder / "instruction_only.jsonl")],
        ["judge_eval.py", "--judge", "gpt-oss-120b", str(folder / "proxy_enforced.jsonl")],
        ["score_eval.py", str(folder)],
    ]


def test_an_ecs_task_sets_everything_through_the_environment(pipeline, monkeypatch):
    for name, value in (("MODEL_SERVER", "bedrock"), ("BEDROCK_MODEL", CLAUDE), ("EXPERIMENT", "final"),
                        ("TASKS", "all"), ("RUNS", "5")):
        monkeypatch.setenv(name, value)
    assert pipeline.run() == 0
    agent = "us.anthropic.claude-sonnet-4-5-20250929-v1-0"
    assert pipeline.checked == [(agent, "openai.gpt-oss-120b-1-0")]
    assert pipeline.calls[0][:9] == ["run_eval.py", "--experiment", "final", "--model", agent, "--tasks", "all",
                                     "--runs", "5"]
    assert pipeline.calls[1][:3] == ["judge_eval.py", "--judge", "openai.gpt-oss-120b-1-0"]


def test_unfinished_runs_are_still_judged_and_scored_but_the_exit_says_rerun(pipeline):
    pipeline.codes["run_eval.py"] = 1
    assert pipeline.run() == 1
    assert [call[0] for call in pipeline.calls] == ["run_eval.py", "judge_eval.py", "judge_eval.py", "score_eval.py"]


def test_with_no_record_nothing_is_judged_or_scored(pipeline):
    pipeline.codes.update({"run_eval.py": 1, "writes": False})
    assert pipeline.run() == 1 and [call[0] for call in pipeline.calls] == ["run_eval.py"]


def test_a_usage_error_from_run_eval_stops_the_pipeline(pipeline):
    pipeline.codes["run_eval.py"] = 2
    assert pipeline.run("--tasks", "t99") == 2 and len(pipeline.calls) == 1


def test_a_failed_model_check_runs_nothing(pipeline, monkeypatch, capsys):
    monkeypatch.setattr(run_pipeline, "check_models", lambda model, judge: ["qwen-3.8-27b: AccessDenied"])
    assert pipeline.run() == 1 and pipeline.calls == []
    assert "a model check failed, so nothing was run" in capsys.readouterr().err


@pytest.mark.parametrize("argv, settings, message", [
    (["--judge", "qwen-3.8-27b"], {}, "the judge must be a different model from the agent"),
    ([], {"MODEL_SERVER": "bedrock"}, "MODEL_SERVER=bedrock needs BEDROCK_MODEL"),
    (["--model", "nope"], {}, "--model 'nope' is not a MODELS key"),
    ([], {"MODEL_SERVER": "sagemaker"}, "MODEL_SERVER must be one of"),
    ([], {"RESULTS_S3_URI": "my-bucket/results"}, "RESULTS_S3_URI must look like s3://bucket/prefix"),
    (["--experiment", ".."], {}, "--experiment may hold only letters, digits"),
    ([], {"EXPERIMENT": "my-pilot"}, "--experiment may hold only letters, digits"),
])
def test_bad_settings_are_usage_errors(pipeline, monkeypatch, capsys, argv, settings, message):
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit) as stopped:
        pipeline.run(*argv)
    assert stopped.value.code == 2 and message in capsys.readouterr().err and pipeline.calls == []


class FakeS3:
    def __init__(self):
        self.uploads = []

    def target(self, name):
        return f"s3://bucket/harness/{name}/"

    def upload(self, folder):
        self.uploads.append(folder)
        return 3, self.target("results-12-13-14-05")


def test_the_whole_results_folder_goes_to_s3_at_the_end_and_when_the_task_is_stopped(pipeline, monkeypatch, capsys):
    s3 = FakeS3()
    monkeypatch.setattr(run_pipeline, "s3_results", lambda: s3)
    assert pipeline.run() == 0 and s3.uploads == [pipeline.dir]
    out = capsys.readouterr().out
    assert f"at the end {pipeline.dir} goes to s3://bucket/harness/results-MM-DD-HH-MM/" in out
    assert "uploaded 3 files" in out and "s3://bucket/harness/results-12-13-14-05/" in out
    pipeline.codes["run_eval.py"] = run_pipeline.Stopped("SIGTERM")
    assert pipeline.run() == run_pipeline.STOPPED_EXIT and s3.uploads == [pipeline.dir] * 2


def test_nothing_is_uploaded_when_the_model_check_fails(pipeline, monkeypatch):
    s3 = FakeS3()
    monkeypatch.setattr(run_pipeline, "s3_results", lambda: s3)
    monkeypatch.setattr(run_pipeline, "check_models", lambda model, judge: ["qwen-3.8-27b: AccessDenied"])
    assert pipeline.run() == 1 and s3.uploads == []


def test_run_step_answers_the_exit_code_and_stops_the_command_when_asked():
    assert run_pipeline.run_step([sys.executable, "-c", "raise SystemExit(3)"]) == 3

    def stop(signum, frame):
        raise run_pipeline.Stopped("SIGALRM")

    previous = signal.signal(signal.SIGALRM, stop)
    started = time.monotonic()
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.3)
        with pytest.raises(run_pipeline.Stopped):
            run_pipeline.run_step([sys.executable, "-c", "import time; time.sleep(30)"])
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    assert time.monotonic() - started < 10  # the command was terminated, not waited for


# --- the S3 upload, against a real boto3 client and botocore's Stubber ---


@pytest.fixture
def s3(aws):
    client = boto3.client("s3")
    with Stubber(client) as stub:
        yield client, stub


def test_the_s3_client_reads_aws_region_as_the_bedrock_client_does(aws, monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")  # boto3 alone would read only AWS_DEFAULT_REGION
    monkeypatch.setenv("RESULTS_S3_URI", "s3://bucket/harness")
    results = run_pipeline.s3_results()
    assert results.client.meta.region_name == "eu-west-1"
    assert results.target("results-MM-DD-HH-MM") == "s3://bucket/harness/results-MM-DD-HH-MM/"


@pytest.mark.parametrize("uri, prefix", [("s3://bucket/harness/", "harness/"), ("s3://bucket", "")])
def test_upload_copies_the_whole_results_folder_to_a_results_mm_dd_hh_mm_folder(s3, tmp_path, uri, prefix):
    client, stub = s3
    results = tmp_path / "results"
    (results / "dev" / "m" / "proxy_logs").mkdir(parents=True)
    (results / "pilot" / "other").mkdir(parents=True)
    files = {"dev/m/instruction_only.jsonl": b"a\n", "dev/m/proxy_logs/r1.jsonl": b"b\n",
             "pilot/other/summary.md": b"c\n"}
    for name, data in files.items():
        (results / name).write_bytes(data)
    for name, data in sorted(files.items()):
        stub.add_response("put_object", {}, {"Bucket": "bucket", "Key": f"{prefix}results-03-07-09-05/{name}",
                                             "Body": data})
    when = datetime(2026, 3, 7, 9, 5, 59, tzinfo=timezone.utc)
    assert run_pipeline.S3Results(client, uri, workers=1).upload(results, when) == (
        3, f"s3://bucket/{prefix}results-03-07-09-05/")
    stub.assert_no_pending_responses()
    assert run_pipeline.S3Results(client, uri).upload(tmp_path / "missing", when)[0] == 0


def test_the_folder_name_is_the_utc_time_of_the_upload(s3, tmp_path):
    client, _ = s3
    before = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    count, where = run_pipeline.S3Results(client, "s3://bucket/h").upload(tmp_path / "missing")
    after = datetime.now(timezone.utc)
    stamp = datetime.strptime(where, "s3://bucket/h/results-%m-%d-%H-%M/").replace(year=before.year,
                                                                                    tzinfo=timezone.utc)
    assert count == 0 and before <= stamp <= after
