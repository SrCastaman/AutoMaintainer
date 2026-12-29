"""Opt-in local inference check using only the trusted sample."""

import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.domain import ExecutionState


@pytest.mark.skipif(os.getenv("AM_LIVE") != "1", reason="Requires local Ollama")
def test_local_inference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AM_DB", str(tmp_path / "live.sqlite"))
    model = os.environ["AM_OLLAMA_MODEL"]
    result = CliRunner().invoke(
        app, ["plan", "--issue", "examples/issues/bug.json", "--repo", "examples/sample_repository"]
    )
    assert result.exit_code == 0, result.output
    run = ExecutionState.model_validate_json(result.stdout)
    assert run.provider == "Ollama" and run.model_name == model
    assert run.analysis and run.analysis.classification == "bug"
    assert run.plan and "calculator.py" in run.plan.files
    assert run.status == "COMPLETED" and run.usage["tokens"] > 0
