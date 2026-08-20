"""Cron V1 execution workspace policy and allocation.

This module owns the translation from a durable job policy to one immutable
workspace per cron execution.  Scheduler code receives only the resulting
canonical path and must not derive paths from job IDs itself.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home


WORKSPACE_POLICY_VERSION = 1
_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,191}$")


class WorkspacePolicyError(ValueError):
    """A stored or requested cron workspace policy is invalid."""


def new_cron_session_id(job_id: str, *, now=None) -> str:
    """Mint a collision-resistant ID while preserving the legacy timestamp shape."""
    from datetime import datetime

    value = str(job_id or "").strip()
    if not _SAFE_COMPONENT.fullmatch(value):
        raise WorkspacePolicyError("cron job ID contains unsafe path characters")
    stamp = now or datetime.now()
    return f"cron_{value}_{stamp.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(4)}"


@dataclass(frozen=True)
class WorkspacePolicy:
    version: int
    strategy: str
    base_workspace: Path

    def as_dict(self) -> dict[str, object]:
        return {
            "version": self.version,
            "strategy": self.strategy,
            "base_workspace": str(self.base_workspace),
        }


@dataclass(frozen=True)
class ExecutionWorkspace:
    root: Path
    strategy: str
    repo_root: Path | None = None
    namespace_base: Path | None = None


def _default_base_workspace() -> Path:
    raw = str(os.getenv("HERMES_WEBUI_DEFAULT_WORKSPACE") or "").strip()
    candidate = Path(raw).expanduser() if raw else get_hermes_home() / "workspace"
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate.resolve()


def default_workspace_policy(*, base_workspace: str | Path | None = None) -> WorkspacePolicy:
    """Return the policy saved for a newly-created cron job.

    WebUI supplies its approved default workspace explicitly.  Direct Agent
    callers use a profile-local workspace, keeping this default profile scoped.
    """
    base = Path(base_workspace).expanduser() if base_workspace else _default_base_workspace()
    base.mkdir(parents=True, exist_ok=True)
    return WorkspacePolicy(WORKSPACE_POLICY_VERSION, "managed", base.resolve())


def normalize_workspace_policy(
    value: Any,
    *,
    create_default: bool = False,
    default_base_workspace: str | Path | None = None,
) -> WorkspacePolicy | None:
    """Validate and canonicalize a persisted V1 workspace policy."""
    if value is None:
        return default_workspace_policy(base_workspace=default_base_workspace) if create_default else None
    if not isinstance(value, dict):
        raise WorkspacePolicyError("workspace_policy must be an object")
    if value.get("version") != WORKSPACE_POLICY_VERSION:
        raise WorkspacePolicyError("workspace_policy.version must be 1")
    strategy = str(value.get("strategy") or "").strip().lower()
    if strategy not in {"managed", "worktree"}:
        raise WorkspacePolicyError("workspace_policy.strategy must be managed or worktree")
    raw_base = str(value.get("base_workspace") or "").strip()
    if not raw_base:
        raise WorkspacePolicyError("workspace_policy.base_workspace is required")
    base = Path(raw_base).expanduser()
    if not base.is_absolute():
        raise WorkspacePolicyError("workspace_policy.base_workspace must be absolute")
    base = base.resolve()
    if not base.is_dir():
        raise WorkspacePolicyError(f"workspace_policy.base_workspace is not a directory: {base}")
    return WorkspacePolicy(WORKSPACE_POLICY_VERSION, strategy, base)


def workspace_policy_for_job(job: dict[str, Any]) -> WorkspacePolicy | None:
    """Return a V1 policy for a job, leaving absent legacy policy untouched."""
    return normalize_workspace_policy((job or {}).get("workspace_policy"))


def _profile_component(job: dict[str, Any]) -> str:
    candidate = str((job or {}).get("profile") or "").strip().lower()
    if not candidate:
        try:
            from hermes_cli.profiles import get_active_profile_name

            active_profile = str(get_active_profile_name() or "").strip().lower()
        except Exception:
            active_profile = ""
        # ``custom`` means HERMES_HOME cannot be mapped to a named Profile;
        # retain the stable default namespace instead of creating one named
        # after an implementation detail.
        if active_profile and active_profile != "custom":
            candidate = active_profile
    candidate = candidate or "default"
    if not _SAFE_COMPONENT.fullmatch(candidate):
        raise WorkspacePolicyError("cron profile contains unsafe path characters")
    return candidate


def _execution_component(session_id: str) -> str:
    value = str(session_id or "").strip()
    if not _SAFE_COMPONENT.fullmatch(value):
        raise WorkspacePolicyError("cron session ID contains unsafe path characters")
    return value


def _managed_root(base: Path, job: dict[str, Any], session_id: str) -> Path:
    return base / "sessions" / "cron" / _profile_component(job) / _execution_component(session_id)


def _worktree_storage_base() -> Path:
    return _default_base_workspace() / "sessions" / "cron"


def _git_repo_root(base: Path) -> Path:
    if shutil.which("git") is None:
        raise WorkspacePolicyError("git is required for a worktree cron workspace")
    completed = subprocess.run(
        ["git", "-C", str(base), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        raise WorkspacePolicyError("workspace_policy.base_workspace is not a Git repository")
    root = Path(completed.stdout.strip()).resolve()
    if not root.is_dir():
        raise WorkspacePolicyError("Git repository root is unavailable")
    return root


def allocate_execution_workspace(
    policy: WorkspacePolicy,
    job: dict[str, Any],
    session_id: str,
) -> ExecutionWorkspace:
    """Create or return the one root owned by ``session_id``.

    Reusing a pre-existing directory is only allowed for an idempotent retry of
    the same session ID under the managed namespace.
    """
    if policy.strategy == "managed":
        root = _managed_root(policy.base_workspace, job, session_id)
        root.mkdir(parents=True, exist_ok=True)
        return ExecutionWorkspace(root=root.resolve(), strategy="managed", namespace_base=policy.base_workspace)

    repo_root = _git_repo_root(policy.base_workspace)
    root = _managed_root(_worktree_storage_base(), job, session_id)
    if root.exists():
        probe = subprocess.run(
            ["git", "-C", str(repo_root), "worktree", "list", "--porcelain"],
            check=False,
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0 and f"worktree {root}" in probe.stdout:
            return ExecutionWorkspace(
                root=root.resolve(),
                strategy="worktree",
                repo_root=repo_root,
                namespace_base=_worktree_storage_base().parent.parent,
            )
        raise WorkspacePolicyError(f"execution workspace already exists: {root}")
    root.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        ["git", "-C", str(repo_root), "worktree", "add", "--detach", str(root), "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        raise WorkspacePolicyError(
            (completed.stderr or completed.stdout or "failed to create detached worktree").strip()
        )
    return ExecutionWorkspace(
        root=root.resolve(),
        strategy="worktree",
        repo_root=repo_root,
        namespace_base=_worktree_storage_base().parent.parent,
    )


def cleanup_execution_workspace(
    root: str | Path,
    *,
    session_id: str,
    strategy: str,
    repo_root: str | Path | None = None,
    namespace_base: str | Path | None = None,
) -> dict[str, object]:
    """Remove only a verified execution root created by this module."""
    target = Path(root).expanduser().resolve()
    if target.name != _execution_component(session_id):
        return {"ok": False, "deleted": False, "reason": "unverified_workspace_root"}
    if namespace_base is not None:
        namespace = Path(namespace_base).expanduser().resolve() / "sessions" / "cron"
    else:
        if (
            len(target.parents) < 3
            or target.parents[1].name != "cron"
            or target.parents[2].name != "sessions"
        ):
            return {"ok": False, "deleted": False, "reason": "unverified_workspace_root"}
        namespace = target.parents[2] / "cron"
    try:
        target.relative_to(namespace)
    except ValueError:
        return {"ok": False, "deleted": False, "reason": "unverified_workspace_root"}
    if not target.exists():
        return {"ok": True, "deleted": False, "reason": "already_missing"}
    if strategy == "managed":
        try:
            shutil.rmtree(target)
        except OSError as exc:
            return {"ok": False, "deleted": False, "reason": str(exc)}
        return {"ok": True, "deleted": True, "mode": "managed"}
    if strategy != "worktree" or not repo_root:
        return {"ok": False, "deleted": False, "reason": "missing_worktree_repo_root"}
    repo = Path(repo_root).expanduser().resolve()
    result = subprocess.run(
        ["git", "-C", str(repo), "worktree", "remove", "--force", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        return {
            "ok": False,
            "deleted": False,
            "reason": (result.stderr or result.stdout or "git worktree remove failed").strip(),
        }
    return {"ok": True, "deleted": True, "mode": "worktree"}
