"""Every unit test starts from the harness's own MODELS and inherits no model-server or pipeline setting."""
import pytest

from app.models import MODELS

SETTINGS = ("MODEL_SERVER", "BEDROCK_MODEL", "BEDROCK_JUDGE_MODEL", "EXPERIMENT", "TASKS", "RUNS", "RESULTS_S3_URI")


@pytest.fixture(autouse=True)
def harness_models(monkeypatch):
    """Answers MODELS; Bedrock entries a test adds are removed afterwards."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    saved = dict(MODELS)
    yield MODELS
    MODELS.clear()
    MODELS.update(saved)


@pytest.fixture
def aws(monkeypatch, tmp_path):
    """An AWS environment that never reaches AWS: fake keys, a fixed region and none of the machine's own files."""
    for name in ("AWS_PROFILE", "AWS_DEFAULT_PROFILE", "AWS_SESSION_TOKEN", "AWS_BEARER_TOKEN_BEDROCK",
                 "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "no-aws-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "no-aws-credentials"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
