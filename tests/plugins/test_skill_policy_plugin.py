"""Tests for plugins/skill-policy."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest


def _load_plugin_module():
    repo_root = Path(__file__).resolve().parents[2]
    plugin_dir = repo_root / "plugins" / "skill-policy"
    spec = importlib.util.spec_from_file_location(
        "hermes_plugins.skill_policy",
        plugin_dir / "__init__.py",
        submodule_search_locations=[str(plugin_dir)],
    )
    if "hermes_plugins" not in sys.modules:
        ns = types.ModuleType("hermes_plugins")
        ns.__path__ = []
        sys.modules["hermes_plugins"] = ns
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "hermes_plugins.skill_policy"
    mod.__path__ = [str(plugin_dir)]
    sys.modules["hermes_plugins.skill_policy"] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def policy_env(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    skills = home / "skills"
    (skills / "locked-skill").mkdir(parents=True)
    (skills / "locked-skill" / "SKILL.md").write_text(
        "---\nname: locked-skill\ndescription: x\n---\n", encoding="utf-8"
    )
    (home / "config.yaml").write_text(
        "skills:\n  no_self_improve: [locked-skill]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return {"home": home, "skills": skills}


def test_allows_foreground_skill_manage_mutation(policy_env):
    mod = _load_plugin_module()
    result = mod.on_pre_tool_call(
        tool_name="skill_manage",
        args={"action": "patch", "name": "locked-skill"},
    )
    assert result is None


def test_blocks_background_skill_manage_mutation(policy_env):
    from tools.skill_provenance import (
        BACKGROUND_REVIEW,
        reset_current_write_origin,
        set_current_write_origin,
    )

    mod = _load_plugin_module()
    token = set_current_write_origin(BACKGROUND_REVIEW)
    try:
        result = mod.on_pre_tool_call(
            tool_name="skill_manage",
            args={"action": "patch", "name": "locked-skill"},
        )
    finally:
        reset_current_write_origin(token)
    assert isinstance(result, dict)
    assert result.get("action") == "block"
    assert "protected" in (result.get("message") or "").lower()


def test_allows_foreground_terminal_command_targeting_protected_skill(policy_env):
    mod = _load_plugin_module()
    cmd = f"rm -rf {policy_env['skills'] / 'locked-skill'}"
    result = mod.on_pre_tool_call(
        tool_name="terminal",
        args={"command": cmd},
    )
    assert result is None


def test_blocks_curator_terminal_command_targeting_protected_skill(policy_env):
    from tools.skill_provenance import (
        CURATOR_REVIEW,
        reset_current_write_origin,
        set_current_write_origin,
    )

    mod = _load_plugin_module()
    cmd = f"rm -rf {policy_env['skills'] / 'locked-skill'}"
    token = set_current_write_origin(CURATOR_REVIEW)
    try:
        result = mod.on_pre_tool_call(
            tool_name="terminal",
            args={"command": cmd},
        )
    finally:
        reset_current_write_origin(token)
    assert isinstance(result, dict)
    assert result.get("action") == "block"


def test_blocks_archive_lifecycle_action(policy_env):
    mod = _load_plugin_module()
    result = mod.on_pre_skill_lifecycle_action(
        lifecycle_action="archive",
        skill_name="locked-skill",
        source="test",
    )
    assert isinstance(result, dict)
    assert result.get("action") == "block"

