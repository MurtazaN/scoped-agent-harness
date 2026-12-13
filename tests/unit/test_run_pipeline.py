"""scripts/run_pipeline.py with its commands, model checks and S3 replaced by fakes, or S3 by a botocore Stubber.

python -m pytest tests/unit/test_run_pipeline.py -q
"""
import io
import sys
import time

import boto3
import pytest
from botocore.response import StreamingBody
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
        self.events = []

    def download(self, folder):
        self.events.append("download")
        return 0

    def upload(self, folder):
        self.events.append("upload")
        return 3

    def __str__(self):
        return "s3://bucket/harness/dev/qwen-3.8-27b/"


def test_results_are_saved_to_s3_at_the_end_and_when_the_task_is_stopped(pipeline, monkeypatch):
    s3 = FakeS3()
    monkeypatch.setattr(run_pipeline, "s3_folder", lambda experiment, model: s3)
    assert pipeline.run() == 0 and s3.events == ["download", "upload"]
    s3.events.clear()
    pipeline.codes["run_eval.py"] = run_pipeline.Stopped("SIGTERM")
    assert pipeline.run() == run_pipeline.STOPPED_EXIT and s3.events == ["upload"]  # the folder now exists


def test_run_step_syncs_while_the_command_runs_and_stops_it_when_asked(monkeypatch):
    monkeypatch.setattr(run_pipeline, "SYNC_EVERY_S", 0.1)
    synced = []
    assert run_pipeline.run_step([sys.executable, "-c", "import time; time.sleep(0.45)"], lambda: synced.append(1)) == 0
    assert len(synced) >= 2

    def stop():
        raise run_pipeline.Stopped("SIGTERM")

    started = time.monotonic()
    with pytest.raises(run_pipeline.Stopped):
        run_pipeline.run_step([sys.executable, "-c", "import time; time.sleep(30)"], stop)
    assert time.monotonic() - started < 10  # the command was terminated, not waited for


# --- the S3 mirror, against a real boto3 client and botocore's Stubber ---


@pytest.fixture
def s3(aws):
    client = boto3.client("s3")
    with Stubber(client) as stub:
        yield client, stub


def body(data: bytes) -> StreamingBody:
    return StreamingBody(io.BytesIO(data), len(data))


def test_download_fills_a_new_folder_and_skips_markers_and_keys_outside_it(s3, tmp_path):
    client, stub = s3
    prefix = "harness/dev/m"
    stub.add_response("list_objects_v2", {"Contents": [{"Key": f"{prefix}/instruction_only.jsonl"},
                                                       {"Key": f"{prefix}/proxy_logs/"},
                                                       {"Key": f"{prefix}/proxy_logs/r1.jsonl"},
                                                       {"Key": f"{prefix}/../escape.txt"}], "KeyCount": 4},
                      {"Bucket": "bucket", "Prefix": f"{prefix}/"})
    stub.add_response("get_object", {"Body": body(b'{"run": 1}\n')},
                      {"Bucket": "bucket", "Key": f"{prefix}/instruction_only.jsonl"})
    stub.add_response("get_object", {"Body": body(b"{}\n")},
                      {"Bucket": "bucket", "Key": f"{prefix}/proxy_logs/r1.jsonl"})
    folder = tmp_path / "results" / "dev" / "m"
    mirror = run_pipeline.S3Folder(client, "s3://bucket/harness/", "dev", "m", workers=1)
    assert str(mirror) == "s3://bucket/harness/dev/m/" and mirror.download(folder) == 2
    assert (folder / "instruction_only.jsonl").read_text() == '{"run": 1}\n'
    assert (folder / "proxy_logs" / "r1.jsonl").read_text() == "{}\n"
    assert not (tmp_path / "results" / "dev" / "escape.txt").exists()
    stub.assert_no_pending_responses()
    assert mirror.download(folder) == 0  # an existing folder is newer than S3, so it is kept as it is


def test_an_empty_s3_folder_downloads_nothing_and_creates_no_folder(s3, tmp_path):
    client, stub = s3
    stub.add_response("list_objects_v2", {"KeyCount": 0})
    folder = tmp_path / "dev" / "m"
    assert run_pipeline.S3Folder(client, "s3://bucket", "dev", "m").download(folder) == 0
    assert not folder.exists() and not (tmp_path / "dev" / "m.s3-download").exists()


def test_the_s3_client_reads_aws_region_as_the_bedrock_client_does(aws, monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")  # boto3 alone would read only AWS_DEFAULT_REGION
    monkeypatch.setenv("RESULTS_S3_URI", "s3://bucket/harness")
    mirror = run_pipeline.s3_folder("dev", "m")
    assert mirror.client.meta.region_name == "eu-west-1" and str(mirror) == "s3://bucket/harness/dev/m/"


def test_upload_copies_every_file_under_the_experiment_and_model(s3, tmp_path):
    client, stub = s3
    folder = tmp_path / "dev" / "m"
    (folder / "proxy_logs").mkdir(parents=True)
    (folder / "instruction_only.jsonl").write_bytes(b"a\n")
    (folder / "proxy_logs" / "r1.jsonl").write_bytes(b"b\n")
    for key in ("instruction_only.jsonl", "proxy_logs/r1.jsonl"):
        stub.add_response("put_object", {}, {"Bucket": "bucket", "Key": f"results/dev/m/{key}",
                                             "Body": (folder / key).read_bytes()})
    assert run_pipeline.S3Folder(client, "s3://bucket/results", "dev", "m", workers=1).upload(folder) == 2
    stub.assert_no_pending_responses()
    assert run_pipeline.S3Folder(client, "s3://bucket/results", "dev", "m").upload(tmp_path / "missing") == 0
