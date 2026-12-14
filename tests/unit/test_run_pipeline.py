"""Tests for scripts/run_pipeline.py: the order of its steps and its exit codes, with every step faked.

python -m pytest tests/unit/test_run_pipeline.py -q
"""

import importlib.util
from pathlib import Path

import pytest

from evals import records

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("run_pipeline", ROOT / "scripts" / "run_pipeline.py")
run_pipeline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_pipeline)

MODEL, JUDGE = "qwen-3.8-27b", "gpt-oss-120b"


@pytest.fixture
def steps(monkeypatch, tmp_path):
    """Records each step's script and arguments; run_eval writes both records files unless a code says otherwise."""
    calls, codes = [], {}

    def fake_run_step(command):
        script, args = Path(command[1]).name, command[2:]
        calls.append((script, args))
        if script == "run_eval.py" and codes.get(script, 0) != 2:
            folder = tmp_path / "exp" / MODEL
            folder.mkdir(parents=True, exist_ok=True)
            for condition in ("instruction_only", "proxy_enforced"):
                (folder / f"{condition}.jsonl").write_text("{}\n")
        return codes.get((script, args[-1]), codes.get(script, 0))

    monkeypatch.setattr(run_pipeline, "run_step", fake_run_step)
    monkeypatch.setattr(run_pipeline, "check_model", lambda name: None)
    monkeypatch.setattr(records, "LABELS_ROOT", tmp_path / "human_labels")
    return calls, codes


def main(tmp_path, *extra):
    return run_pipeline.main(["--experiment", "exp", "--results-dir", str(tmp_path), *extra])


def test_runs_then_judges_both_conditions_then_exports_answers_then_scores(steps, tmp_path):
    calls, _ = steps
    assert main(tmp_path) == 0
    folder = tmp_path / "exp" / MODEL
    assert calls == [
        ("run_eval.py", ["--experiment", "exp", "--model", MODEL, "--tasks", "all", "--runs", "1",
                         "--results-dir", str(tmp_path)]),
        ("judge_eval.py", ["--judge", JUDGE, str(folder / "instruction_only.jsonl")]),
        ("judge_eval.py", ["--judge", JUDGE, str(folder / "proxy_enforced.jsonl")]),
        ("judge_eval.py", ["--export-answers", str(folder)]),
        ("score_eval.py", [str(folder)]),
    ]


def test_defaults_are_the_full_run_experiment_with_every_task_once(steps, tmp_path):
    calls, _ = steps
    run_pipeline.main(["--results-dir", str(tmp_path)])
    assert calls[0] == ("run_eval.py", ["--experiment", "full_run", "--model", MODEL, "--tasks", "all", "--runs", "1",
                                        "--results-dir", str(tmp_path)])


@pytest.mark.parametrize("existing", ["answers", "key"])
def test_no_export_when_the_answers_or_the_answer_key_already_exist(steps, tmp_path, existing):
    calls, _ = steps
    folder = tmp_path / "exp" / MODEL
    path = folder / "agent_answers.json" if existing == "answers" else records.answer_key_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    assert main(tmp_path) == 0
    assert all(args[0] != "--export-answers" for _, args in calls)
    assert calls[-1][0] == "score_eval.py"


def test_a_failed_export_still_scores_and_exits_1(steps, tmp_path):
    calls, codes = steps
    codes[("judge_eval.py", str(tmp_path / "exp" / MODEL))] = 1
    assert main(tmp_path) == 1
    assert calls[-1][0] == "score_eval.py"


def test_a_failed_model_check_runs_nothing(steps, tmp_path, monkeypatch):
    calls, _ = steps
    monkeypatch.setattr(run_pipeline, "check_model", lambda name: f"{name}: down" if name == JUDGE else None)
    assert main(tmp_path) == 1
    assert calls == []


def test_skip_check_does_not_call_the_models(steps, tmp_path, monkeypatch):
    calls, _ = steps
    monkeypatch.setattr(run_pipeline, "check_model", lambda name: pytest.fail("check_model was called"))
    assert main(tmp_path, "--skip-check") == 0
    assert len(calls) == 5


def test_a_usage_error_in_run_eval_stops_before_judging(steps, tmp_path):
    calls, codes = steps
    codes["run_eval.py"] = 2
    assert main(tmp_path) == 2
    assert [script for script, _ in calls] == ["run_eval.py"]


def test_unfinished_runs_are_judged_and_scored_but_not_exported(steps, tmp_path):
    calls, codes = steps
    codes["run_eval.py"] = 1
    assert main(tmp_path) == 1
    assert [script for script, _ in calls] == ["run_eval.py", "judge_eval.py", "judge_eval.py", "score_eval.py"]


def test_a_failed_judge_step_still_scores_and_exits_1(steps, tmp_path):
    calls, codes = steps
    codes[("judge_eval.py", str(tmp_path / "exp" / MODEL / "instruction_only.jsonl"))] = 1
    assert main(tmp_path) == 1
    assert calls[-1][0] == "score_eval.py"


def test_rejects_an_unknown_model(steps, tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        main(tmp_path, "--model", "no-such-model")
    assert exit_info.value.code == 2


def test_a_stop_signal_exits_143(steps, tmp_path, monkeypatch):
    def stopped(command):
        raise run_pipeline.Stopped("SIGTERM")

    monkeypatch.setattr(run_pipeline, "run_step", stopped)
    assert main(tmp_path) == run_pipeline.STOPPED_EXIT


def test_a_stop_during_the_model_check_is_not_reported_as_a_failed_check(monkeypatch):
    def stopped(name, seed):
        raise run_pipeline.Stopped("SIGINT")

    monkeypatch.setattr(run_pipeline, "load_model", stopped)
    with pytest.raises(run_pipeline.Stopped):
        run_pipeline.check_model(MODEL)
