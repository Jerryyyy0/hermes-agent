"""Cron execution prompt binding tests."""

from __future__ import annotations


def test_prepare_cron_user_prompt_renders_current_execution_tokens_only():
    from cron import scheduler

    prepared = scheduler._prepare_cron_user_prompt(
        "save to {{cron.workspace}}/{{cron.session_id}}/report.md",
        execution_session_id="cron_current",
        execution_workspace="/tmp/cron-current",
    )

    assert "/tmp/cron-current/cron_current/report.md" in prepared
    assert "Default workspace: /tmp/cron-current" in prepared
    assert "{{cron.workspace}}" not in prepared
    assert "{{cron.session_id}}" not in prepared


def test_prepare_cron_user_prompt_preserves_explicit_absolute_path():
    from cron import scheduler

    stored_path = "/workspace/sessions/old-session/report.md"
    prepared = scheduler._prepare_cron_user_prompt(
        f"save the report to {stored_path}",
        execution_session_id="cron_current",
        execution_workspace="/tmp/cron-current",
    )

    assert stored_path in prepared
    assert "Default workspace: /tmp/cron-current" in prepared


def test_prepare_cron_user_prompt_does_not_bind_legacy_job_tokens():
    from cron import scheduler

    stored = "literal {{cron.workspace}} and {{cron.session_id}}"

    assert scheduler._prepare_cron_user_prompt(stored) == stored


def test_build_job_prompt_uses_prepared_prompt_without_mutating_job():
    from cron import scheduler

    job = {"id": "job-1", "prompt": "stored prompt"}
    prepared = scheduler._prepare_cron_user_prompt(
        "save to /workspace/sessions/old-session/report.md",
        execution_session_id="cron_current",
        execution_workspace="/tmp/cron-current",
    )

    assembled = scheduler._build_job_prompt(
        job,
        prepared_user_prompt=prepared,
    )

    assert "/workspace/sessions/old-session/report.md" in assembled
    assert "Default workspace: /tmp/cron-current" in assembled
    assert job["prompt"] == "stored prompt"


def test_v1_wake_gate_silent_finishes_session_without_constructing_agent(tmp_path, monkeypatch):
    from unittest.mock import MagicMock, patch

    from cron import scheduler

    session_db = MagicMock()
    execution_root = str(tmp_path / "cron-root")
    monkeypatch.setattr(
        scheduler,
        "_prepare_v1_execution_workspace",
        lambda _job: ("cron-silent", execution_root, "managed"),
    )
    monkeypatch.setattr(
        scheduler,
        "_run_job_script_with_claim_heartbeat",
        lambda *_args, **_kwargs: (True, '{"wakeAgent": false}'),
    )
    monkeypatch.setattr(scheduler, "_hermes_home", lambda: tmp_path)
    monkeypatch.setattr("hermes_state.SessionDB", lambda: session_db)

    with patch("run_agent.AIAgent") as agent_cls:
        result = scheduler.run_job(
            {
                "id": "silent-job",
                "name": "silent",
                "prompt": "write nothing",
                "script": "gate.py",
                "workdir": execution_root,
                "workspace_policy": {"version": 1},
            }
        )

    assert result[0] is True
    assert result[2] == scheduler.SILENT_MARKER
    agent_cls.assert_not_called()
    session_db.end_session.assert_called_once_with("cron-silent", "cron_complete")
    session_db.close.assert_called_once()
