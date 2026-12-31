import asyncio
import json
import os
import runpy
import shutil
from pathlib import Path

import pytest

from automaintainer.webhook import factory

trial_module = runpy.run_path("scripts/trial_registry.py")
A, B = trial_module["A"], trial_module["B"]


@pytest.fixture
def lab(tmp_path):
    return trial_module["Lab"](tmp_path.resolve())


def test_recorded_trial(tmp_path):
    assert asyncio.run(trial_module["trial"](tmp_path.resolve())) == json.loads(
        Path("reports/phase41/validation.json").read_text()
    )


@pytest.mark.parametrize(
    "override", [{"installation_id": 55}, {"repository": "demo/beta"}, {"repository_id": 24}]
)
def test_identity(lab, override):
    assert asyncio.run(lab.post({**A, **override}))[0] == 403
    assert not lab.calls and not list(lab.config.state_dir.iterdir())


def test_signature_and_actor(lab):
    assert asyncio.run(lab.post(A, valid=False))[0] == 401
    assert asyncio.run(lab.post(A, actor=34))[0] == 403
    assert asyncio.run(lab.post(A, kind="workflow_job")) == (200, "IGNORED")
    assert not lab.calls and not list(lab.config.state_dir.iterdir())


@pytest.mark.parametrize("mode", ["wrong", "extra", "readonly", "rename"])
def test_remote_denied(lab, mode):
    lab.mode = mode
    assert asyncio.run(lab.post(A))[0] == 403
    assert lab.count(22) == 0
    assert not any("/issues/" in p for p in lab.calls)


@pytest.mark.parametrize(
    "other",
    [
        A,
        {**B, "repository": "DEMO/ALPHA"},
        {**B, "actors": []},
        {**B, "access": "write"},
        {**B, "database": "events.sqlite"},
        {**B, "auto_analyze": "true"},
        {**B, "actors": [True]},
    ],
)
def test_bad_registry_fails_closed(lab, other):
    lab.write([A, other])
    assert asyncio.run(lab.post(A))[0] == 503
    assert not lab.calls
    lab.write([])
    assert asyncio.run(lab.post(A))[0] == 403
    lab.write([A])
    assert asyncio.run(lab.post(A))[0] == 200


def test_recheck_before_commit(lab, monkeypatch):
    from automaintainer import webhook

    original = webhook.analyst

    def revoke(*args):
        lab.write([B])
        return original(*args)

    monkeypatch.setattr(webhook, "analyst", revoke)
    assert asyncio.run(lab.post(A))[0] == 403
    assert lab.count(22) == 0


def test_parallel_and_scope_change(lab):
    async def concurrent():
        return await asyncio.gather(lab.post(A), lab.post(B))

    assert asyncio.run(concurrent()) == [(200, "ANALYZED")] * 2
    lab.write([{**A, "access": "pull_requests"}, B])
    assert asyncio.run(lab.post(A))[0] == 403
    assert asyncio.run(lab.post(A, 2, "pull_request"))[0] == 200
    assert (lab.count(22), lab.count(23)) == (2, 1)


@pytest.mark.parametrize("link", [True, False])
def test_cross_database_blocked(lab, link):
    assert asyncio.run(lab.post(A))[0] == 200
    one = lab.config.state_dir / "1-11-22.sqlite"
    two = lab.config.state_dir / "1-11-23.sqlite"
    if link:
        os.link(one, two)
    else:
        shutil.copyfile(one, two)
    lab.calls.clear()
    assert asyncio.run(lab.post(B))[0] == (503 if link else 403)
    assert not lab.calls


def test_factory(lab, monkeypatch):
    config = lab.config.registry.with_name("app.json")
    data = lab.config.model_dump(mode="json")
    data["webhook_secret"] = lab.secret
    config.write_text(json.dumps(data))
    monkeypatch.setenv("AM_GITHUB_CONFIG", str(config))
    assert factory()
    config.write_text(json.dumps({**data, "webhook_ollama": True}))
    with pytest.raises(RuntimeError):
        factory()


def test_new_installation_separates_history(lab):
    assert asyncio.run(lab.post(A)) == (200, "ANALYZED")
    changed = {**A, "installation_id": 12}
    lab.write([changed])
    assert asyncio.run(lab.post(A))[0] == 403
    assert asyncio.run(lab.post(changed)) == (200, "ANALYZED")
    assert "/app/installations/12/access_tokens" in lab.calls
    assert lab.count(22) == 1
    assert (lab.config.state_dir / "1-12-22.sqlite").is_file()


def test_same_pr_comparison_per_repository(lab):
    lab.write([{**A, "access": "both"}, B])
    for repo in [A, B]:
        assert asyncio.run(lab.post(repo, 1, "pull_request")) == (200, "ANALYZED")
        assert asyncio.run(lab.post(repo, 2, "pull_request")) == (200, "DUPLICATE")


def test_registry_unavailable(lab):
    lab.config.registry.unlink()
    assert asyncio.run(lab.post(A))[0] == 503
    assert not lab.calls
