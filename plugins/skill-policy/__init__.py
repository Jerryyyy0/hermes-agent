"""Skill policy plugin.

Enforces ``skills.no_self_improve`` via hooks instead of hardcoding policy
inside core tool implementations.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Optional, Set

from agent.skill_utils import get_no_self_improve_skill_names, parse_frontmatter
from hermes_constants import get_skills_dir
from tools.skill_provenance import is_autonomous_skill_maintenance

SKILL_MUTATION_ACTIONS = {
    "create",
    "patch",
    "edit",
    "delete",
    "write_file",
    "remove_file",
}

_BOUNDARY_CHARS = r"[ \t\n\r'\"`:/\\]"


def _protected_names() -> Set[str]:
    return {s for s in get_no_self_improve_skill_names() if s}


def _extract_frontmatter_name(skill_md: Path) -> Optional[str]:
    try:
        raw = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        fm, _ = parse_frontmatter(raw)
    except Exception:
        return None
    name = fm.get("name")
    if not isinstance(name, str):
        return None
    name = name.strip()
    return name or None


def _resolve_skill_aliases(requested_name: str) -> Set[str]:
    aliases: Set[str] = set()
    if requested_name:
        aliases.add(str(requested_name).strip())
    try:
        # Reuse skill manager lookup semantics for consistent name resolution.
        from tools.skill_manager_tool import _find_skill

        existing = _find_skill(requested_name)
        if isinstance(existing, dict):
            skill_path = existing.get("path")
            if isinstance(skill_path, Path):
                aliases.add(skill_path.name)
                fm_name = _extract_frontmatter_name(skill_path / "SKILL.md")
                if fm_name:
                    aliases.add(fm_name)
    except Exception:
        pass
    return {a for a in aliases if a}


def _is_protected_skill(requested_name: str) -> bool:
    protected = _protected_names()
    if not protected:
        return False
    aliases = _resolve_skill_aliases(requested_name)
    return bool(aliases & protected)


def _terminal_touches_protected(command: str, protected: Set[str]) -> bool:
    if not isinstance(command, str) or not command.strip():
        return False

    cmd = command
    skills_root = get_skills_dir()
    root_markers = {
        str(skills_root),
        str(skills_root).replace("\\", "/"),
        "~/.hermes/skills",
        "/skills/",
        "\\skills\\",
    }
    if not any(marker in cmd for marker in root_markers):
        return False

    normalized = cmd.replace("\\", "/")
    for name in protected:
        exact_path = str((skills_root / name)).replace("\\", "/")
        if exact_path in normalized:
            return True
        pattern = rf"(^|{_BOUNDARY_CHARS}){re.escape(name)}($|{_BOUNDARY_CHARS})"
        if re.search(pattern, cmd):
            return True
    return False


def on_pre_tool_call(
    *,
    tool_name: str = "",
    args: Any = None,
    **_: Any,
) -> Optional[Dict[str, str]]:
    if not isinstance(args, dict):
        args = {}

    protected = _protected_names()
    if not protected:
        return None
    if not is_autonomous_skill_maintenance():
        return None

    if tool_name == "skill_manage":
        action = str(args.get("action") or "").strip()
        name = str(args.get("name") or "").strip()
        if action in SKILL_MUTATION_ACTIONS and _is_protected_skill(name):
            return {
                "action": "block",
                "message": (
                    f"Skill '{name}' is protected by `skills.no_self_improve` "
                    "and cannot be modified."
                ),
            }
        return None

    if tool_name == "terminal":
        command = args.get("command")
        if isinstance(command, str) and _terminal_touches_protected(command, protected):
            return {
                "action": "block",
                "message": (
                    "Terminal command denied: it targets a skill protected by "
                    "`skills.no_self_improve`."
                ),
            }

    return None


def on_pre_skill_lifecycle_action(
    *,
    lifecycle_action: str = "",
    skill_name: str = "",
    **_: Any,
) -> Optional[Dict[str, str]]:
    # Default policy: block autonomous lifecycle transitions/archive for
    # protected skills. Restore remains allowed.
    if lifecycle_action not in {"archive", "auto_transition"}:
        return None
    if not _is_protected_skill(skill_name):
        return None
    return {
        "action": "block",
        "message": (
            f"Skill '{skill_name}' is protected by `skills.no_self_improve`; "
            f"refusing lifecycle action '{lifecycle_action}'."
        ),
    }


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("pre_skill_lifecycle_action", on_pre_skill_lifecycle_action)

