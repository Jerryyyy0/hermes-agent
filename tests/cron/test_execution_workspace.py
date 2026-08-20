"""Behavior tests for V1 cron execution workspace allocation."""

from __future__ import annotations

import json
import sqlite3
import shutil
import subprocess

import pytest


@pytest.fixture
def cron_home(tmp_path, monkeypatch):
    home = tmp_path / "hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_WEBUI_DEFAULT_WORKSPACE", str(tmp_path / "workspace"))

    import cron.jobs as jobs

    monkeypatch.setattr(jobs, "CRON_DIR", home / "cron")
    monkeypatch.setattr(jobs, "JOBS_FILE", home / "cron" / "jobs.json")
    monkeypatch.setattr(jobs, "OUTPUT_DIR", home / "cron" / "output")
    return home


def test_new_job_persists_complete_managed_workspace_policy(cron_home):
    from cron.jobs import create_job, get_job

    job = create_job(prompt="hello", schedule="every 1h")
    stored = get_job(job["id"])

    assert stored["workspace_policy"] == {
        "version": 1,
        "strategy": "managed",
        "base_workspace": str((cron_home.parent / "workspace").resolve()),
    }


def test_legacy_job_update_does_not_add_workspace_policy(cron_home):
    from cron.jobs import get_job, update_job

    jobs_file = cron_home / "cron" / "jobs.json"
    jobs_file.parent.mkdir()
    jobs_file.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "id": "legacyjob001",
                        "name": "legacy",
                        "prompt": "hello",
                        "schedule": {"kind": "interval", "seconds": 3600},
                        "schedule_display": "every 1h",
                        "enabled": True,
                        "state": "scheduled",
                        "next_run_at": None,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    update_job("legacyjob001", {"name": "still legacy"})

    assert "workspace_policy" not in get_job("legacyjob001")


def test_managed_policy_allocates_one_root_per_session(cron_home):
    from cron.execution_workspace import allocate_execution_workspace, workspace_policy_for_job

    (cron_home.parent / "workspace").mkdir()
    job = {
        "id": "job000000001",
        "profile": "default",
        "workspace_policy": {
            "version": 1,
            "strategy": "managed",
            "base_workspace": str(cron_home.parent / "workspace"),
        },
    }
    policy = workspace_policy_for_job(job)

    first = allocate_execution_workspace(policy, job, "cron_job000000001_20260819_010101")
    second = allocate_execution_workspace(policy, job, "cron_job000000001_20260819_010102")

    assert first.root.is_dir()
    assert second.root.is_dir()
    assert first.root != second.root
    assert first.root.parent == second.root.parent


def test_managed_policy_uses_active_profile_when_job_profile_is_empty(cron_home, monkeypatch):
    from cron.execution_workspace import allocate_execution_workspace, workspace_policy_for_job
    import hermes_cli.profiles as profiles

    workspace = cron_home.parent / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(profiles, "get_active_profile_name", lambda: "abc")
    job = {
        "id": "job000000001",
        "workspace_policy": {
            "version": 1,
            "strategy": "managed",
            "base_workspace": str(workspace),
        },
    }

    execution = allocate_execution_workspace(
        workspace_policy_for_job(job), job, "cron_job000000001_20260820_171244"
    )

    assert execution.root.parent.name == "abc"


def test_new_cron_session_id_is_unique_within_same_second():
    from cron.execution_workspace import new_cron_session_id

    first = new_cron_session_id("job000000001")
    second = new_cron_session_id("job000000001")

    assert first != second
    assert first.startswith("cron_job000000001_")
    assert second.startswith("cron_job000000001_")


def test_v1_no_agent_persists_canonical_workspace_before_script(cron_home):
    from cron.jobs import create_job
    from cron.scheduler import run_job

    scripts = cron_home / "scripts"
    scripts.mkdir()
    (scripts / "watch.py").write_text("print('ok')\n", encoding="utf-8")
    job = create_job(
        prompt="watch",
        schedule="every 1h",
        script="watch.py",
        no_agent=True,
    )

    ok, _doc, output, error = run_job(job)

    assert ok is True
    assert output == "ok"
    assert error is None
    session_id = job["_cron_session_id"]
    expected_cwd = job["_cron_execution_workspace"]
    with sqlite3.connect(str(cron_home / "state.db")) as conn:
        row = conn.execute("SELECT cwd, source, end_reason FROM sessions WHERE id = ?", (session_id,)).fetchone()
    assert row == (expected_cwd, "cron", "cron_complete")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_worktree_policy_uses_detached_execution_root_without_changing_base(cron_home):
    from cron.execution_workspace import allocate_execution_workspace, workspace_policy_for_job

    repo = cron_home.parent / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    (repo / "tracked.txt").write_text("base", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "tracked.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "base"], check=True, capture_output=True, text=True)
    before = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    job = {
        "id": "job000000001",
        "profile": "default",
        "workspace_policy": {
            "version": 1,
            "strategy": "worktree",
            "base_workspace": str(repo),
        },
    }

    execution = allocate_execution_workspace(
        workspace_policy_for_job(job), job, "cron_job000000001_20260819_010103"
    )

    assert execution.strategy == "worktree"
    assert execution.root.is_dir()
    assert (execution.root / "tracked.txt").read_text(encoding="utf-8") == "base"
    detached = subprocess.run(
        ["git", "-C", str(execution.root), "symbolic-ref", "-q", "HEAD"],
        capture_output=True,
        text=True,
    )
    assert detached.returncode != 0
    after = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert after == before
