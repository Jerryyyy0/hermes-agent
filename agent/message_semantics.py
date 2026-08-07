"""Classify Agent-generated messages without inferring from their text.

The Agent sometimes adds role=user/assistant rows only to keep a model loop
moving or to preserve model-only context.  They must never become durable user
turns in consumers such as Hermes WebUI.  New fields are authoritative; legacy
flags remain readable while older WebUI builds are still deployed.
"""

from __future__ import annotations

import logging
import os
from typing import Any


logger = logging.getLogger(__name__)

INTERNAL_SCAFFOLD_CLASS = "internal_scaffold"
CONTEXT_ANCHOR_CLASS = "context_anchor"
MESSAGE_CLASS_FIELD = "_hermes_message_class"
MESSAGE_KIND_FIELD = "_hermes_scaffold_kind"
_DEFAULT_LOG_CONTENT_MAX_CHARS = 500
_LEGACY_INTERNAL_FLAGS = {
    "_empty_recovery_synthetic": "empty_response_recovery",
    "_empty_terminal_sentinel": "empty_response_recovery",
    "_thinking_prefill": "thinking_prefill",
    "_verification_stop_synthetic": "verification_stop",
    "_pre_verify_synthetic": "pre_verify",
    "_kanban_stop_synthetic": "kanban_stop",
}
_LEGACY_CONTEXT_FLAGS = {
    "_todo_snapshot_synthetic": "todo_snapshot",
}


def _log_content_max_chars() -> int:
    """Max chars for audit log content; <=0 disables truncation."""
    raw = (os.getenv("HERMES_MESSAGE_SEMANTICS_LOG_MAX_CHARS") or "").strip()
    if not raw:
        return _DEFAULT_LOG_CONTENT_MAX_CHARS
    try:
        return int(raw)
    except ValueError:
        return _DEFAULT_LOG_CONTENT_MAX_CHARS


def _log_content_preview(value: Any) -> Any:
    """Truncate long strings for logs; leave non-strings and short text alone."""
    if not isinstance(value, str):
        return value
    max_chars = _log_content_max_chars()
    if max_chars <= 0 or len(value) <= max_chars:
        return value
    omitted = len(value) - max_chars
    return f"{value[:max_chars]}…(+{omitted} chars)"


def log_message_semantics(
    action: str,
    message: dict[str, Any],
    *,
    session_id: str | None = None,
) -> None:
    """Record control-message provenance and a preview of model-facing text."""
    resolved = resolve_message_semantics(message)
    if resolved is None:
        return
    message_class, kind = resolved
    logger.info(
        "hermes_message_semantics action=%s class=%s kind=%s role=%s content=%r "
        "session_id=%s turn_key=%s",
        action,
        message_class,
        kind,
        str(message.get("role") or "unknown"),
        _log_content_preview(message.get("content")),
        session_id or "",
        message.get("_turn_key") or "",
    )


def mark_internal_scaffold(
    message: dict[str, Any], kind: str, *, legacy_flag: str | None = None
) -> dict[str, Any]:
    """Stamp an in-process control message and optionally retain its old flag."""
    message[MESSAGE_CLASS_FIELD] = INTERNAL_SCAFFOLD_CLASS
    message[MESSAGE_KIND_FIELD] = str(kind)
    if legacy_flag:
        message[legacy_flag] = True
    log_message_semantics("created", message)
    return message


def make_context_anchor(kind: str, content: str) -> dict[str, Any]:
    """Create durable model context without rewriting its original text."""
    message = {
        "role": "user",
        "content": content,
        MESSAGE_CLASS_FIELD: CONTEXT_ANCHOR_CLASS,
        MESSAGE_KIND_FIELD: str(kind),
    }
    log_message_semantics("created", message)
    return message


def resolve_message_semantics(message: Any) -> tuple[str, str] | None:
    """Resolve authoritative metadata first, then legacy compatibility flags."""
    if not isinstance(message, dict):
        return None
    message_class = message.get(MESSAGE_CLASS_FIELD)
    if message_class in {INTERNAL_SCAFFOLD_CLASS, CONTEXT_ANCHOR_CLASS}:
        return str(message_class), str(message.get(MESSAGE_KIND_FIELD) or "unknown")
    for flag, legacy_kind in _LEGACY_INTERNAL_FLAGS.items():
        if message.get(flag):
            return INTERNAL_SCAFFOLD_CLASS, legacy_kind
    for flag, legacy_kind in _LEGACY_CONTEXT_FLAGS.items():
        if message.get(flag):
            return CONTEXT_ANCHOR_CLASS, legacy_kind
    return None


def is_internal_scaffold(message: Any) -> bool:
    if not isinstance(message, dict):
        return False
    resolved = resolve_message_semantics(message)
    return bool(resolved and resolved[0] == INTERNAL_SCAFFOLD_CLASS)


def is_context_anchor(message: Any) -> bool:
    if not isinstance(message, dict):
        return False
    resolved = resolve_message_semantics(message)
    return bool(resolved and resolved[0] == CONTEXT_ANCHOR_CLASS)


def is_non_anchor_control_message(message: Any) -> bool:
    return is_internal_scaffold(message) or is_context_anchor(message)
