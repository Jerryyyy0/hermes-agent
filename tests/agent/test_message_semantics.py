"""Regression tests for internal message provenance and durability."""

import pytest

from agent.message_semantics import (
    CONTEXT_ANCHOR_CLASS,
    INTERNAL_SCAFFOLD_CLASS,
    is_context_anchor,
    is_internal_scaffold,
    make_context_anchor,
    mark_context_anchor,
    mark_internal_scaffold,
)


INTERNAL_SCAFFOLD_KINDS = (
    "empty_response_recovery",
    "thinking_prefill",
    "verification_stop",
    "pre_verify",
    "kanban_stop",
)
CONTEXT_ANCHOR_KINDS = (
    "length_continuation",
    "codex_incomplete_nudge",
    "intent_ack_continuation",
    "max_iteration_summary_request",
    "todo_snapshot",
    "compaction_summary",
    "compression_no_user_anchor",
    "mcp_reload",
    "model_switch",
    "personality_pivot",
)


def test_internal_scaffold_keeps_legacy_flag_and_is_not_durable():
    message = mark_internal_scaffold(
        {"role": "user", "content": "[System: run verification]"},
        "verification_stop",
        legacy_flag="_verification_stop_synthetic",
    )

    assert message["_hermes_message_class"] == INTERNAL_SCAFFOLD_CLASS
    assert message["_hermes_scaffold_kind"] == "verification_stop"
    assert message["_verification_stop_synthetic"] is True
    assert is_internal_scaffold(message) is True


def test_new_internal_scaffold_kind_needs_no_legacy_alias():
    message = mark_internal_scaffold(
        {"role": "user", "content": "Continue the truncated answer."},
        "kanban_stop",
    )

    assert message["_hermes_message_class"] == INTERNAL_SCAFFOLD_CLASS
    assert message["_hermes_scaffold_kind"] == "kanban_stop"
    assert is_internal_scaffold(message) is True
    assert not any(key.endswith("_synthetic") for key in message)


def test_context_anchor_preserves_original_content_and_semantics():
    message = make_context_anchor(
        "todo_snapshot",
        "[Todo snapshot with model-only details]",
    )

    assert message["_hermes_message_class"] == CONTEXT_ANCHOR_CLASS
    assert message["_hermes_scaffold_kind"] == "todo_snapshot"
    assert message["content"] == "[Todo snapshot with model-only details]"
    assert "api_content" not in message
    assert is_context_anchor(message) is True


def test_legacy_flags_remain_compatible_without_new_fields():
    assert is_internal_scaffold({
        "role": "user",
        "content": "legacy",
        "_pre_verify_synthetic": True,
    }) is True
    assert is_context_anchor({
        "role": "user",
        "content": "legacy todo",
        "_todo_snapshot_synthetic": True,
    }) is True


def test_run_agent_persistence_chokepoint_rejects_new_semantic_scaffolding():
    from run_agent import _is_ephemeral_scaffolding

    message = mark_internal_scaffold(
        {"role": "user", "content": "continue"},
        "empty_response_recovery",
    )

    assert _is_ephemeral_scaffolding(message) is True


def test_internal_assistant_scaffold_never_reaches_interim_callback():
    """A completed control candidate must not become an ordinary SSE message."""
    from run_agent import AIAgent

    delivered = []
    agent = AIAgent.__new__(AIAgent)
    agent.interim_assistant_callback = lambda text, **kwargs: delivered.append((text, kwargs))
    agent.session_id = "semantic-callback"
    candidate = mark_internal_scaffold(
        {"role": "assistant", "content": "premature done"},
        "verification_stop",
        legacy_flag="_verification_stop_synthetic",
    )

    agent._emit_interim_assistant_message(candidate)

    assert delivered == []


def test_provider_message_copy_strips_semantic_and_legacy_metadata():
    """Semantic provenance is local bookkeeping, never a provider field."""
    from agent.transports.chat_completions import ChatCompletionsTransport

    message = make_context_anchor("todo_snapshot", "[Todo: verify the fix]")
    message["_todo_snapshot_synthetic"] = True

    sent = ChatCompletionsTransport().convert_messages([message])

    assert sent == [{"role": "user", "content": "[Todo: verify the fix]"}]


@pytest.mark.parametrize("kind", INTERNAL_SCAFFOLD_KINDS)
def test_compression_never_treats_internal_user_scaffold_as_human_anchor(kind):
    from agent.conversation_compression import _is_real_user_message

    message = mark_internal_scaffold(
        {"role": "user", "content": "private control prompt"}, kind
    )

    assert _is_real_user_message(message) is False


def test_state_db_skips_scaffold_and_round_trips_anchor(tmp_path):
    from hermes_state import SessionDB

    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        db.create_session("semantic", source="test")
        scaffold = mark_internal_scaffold(
            {"role": "user", "content": "[System: continue]"},
            "empty_response_recovery",
        )
        anchor = make_context_anchor("todo_snapshot", "[Todo: keep original text]")

        assert db.append_message(
            "semantic", role="user", content=scaffold["content"],
            hermes_message_class=scaffold["_hermes_message_class"],
            hermes_scaffold_kind=scaffold["_hermes_scaffold_kind"],
        ) == 0
        assert db.append_message(
            "semantic", role="user", content=anchor["content"],
            hermes_message_class=anchor["_hermes_message_class"],
            hermes_scaffold_kind=anchor["_hermes_scaffold_kind"],
        ) > 0

        messages = db.get_messages_as_conversation("semantic")
        assert len(messages) == 1
        assert messages[0]["content"] == "[Todo: keep original text]"
        assert messages[0]["_hermes_message_class"] == "context_anchor"
        assert messages[0]["_hermes_scaffold_kind"] == "todo_snapshot"
    finally:
        db.close()


def test_state_db_round_trips_assistant_role_compaction_summary(tmp_path):
    from hermes_state import SessionDB

    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        db.create_session("compaction-summary", source="test")
        summary = mark_context_anchor(
            {"role": "assistant", "content": "[CONTEXT COMPACTION] summary"},
            "compaction_summary",
        )

        assert db.append_message(
            "compaction-summary",
            role=summary["role"],
            content=summary["content"],
            hermes_message_class=summary["_hermes_message_class"],
            hermes_scaffold_kind=summary["_hermes_scaffold_kind"],
        ) > 0

        restored = db.get_messages_as_conversation("compaction-summary")
        assert len(restored) == 1
        assert {
            key: restored[0][key]
            for key in ("role", "content", "_hermes_message_class", "_hermes_scaffold_kind")
        } == summary
    finally:
        db.close()


def test_bulk_context_anchor_persistence_is_audited(tmp_path, caplog):
    from hermes_state import SessionDB

    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        db.create_session("semantic-bulk", source="test")
        anchor = make_context_anchor("todo_snapshot", "[Todo: durable context]")
        with caplog.at_level("DEBUG"):
            db.replace_messages("semantic-bulk", [anchor])

        assert "action=persistence_write" in caplog.text
        assert "class=context_anchor" in caplog.text
        assert "kind=todo_snapshot" in caplog.text
        assert "session_id=semantic-bulk" in caplog.text
        assert "content=" not in caplog.text
    finally:
        db.close()


@pytest.mark.parametrize("kind", INTERNAL_SCAFFOLD_KINDS)
def test_every_internal_scaffold_kind_is_logged_and_rejected_by_persistence(kind, caplog):
    from run_agent import _is_ephemeral_scaffolding

    with caplog.at_level("DEBUG"):
        message = mark_internal_scaffold(
            {"role": "user", "content": "private-control-prompt"}, kind
        )

    assert message["_hermes_message_class"] == INTERNAL_SCAFFOLD_CLASS
    assert message["_hermes_scaffold_kind"] == kind
    assert _is_ephemeral_scaffolding(message) is True
    assert f"kind={kind}" in caplog.text
    assert "content=" not in caplog.text


@pytest.mark.parametrize("kind", CONTEXT_ANCHOR_KINDS)
def test_every_context_anchor_kind_preserves_model_context(kind, caplog):
    with caplog.at_level("DEBUG"):
        message = make_context_anchor(kind, "private-model-only-context")

    assert message["_hermes_message_class"] == CONTEXT_ANCHOR_CLASS
    assert message["_hermes_scaffold_kind"] == kind
    assert message["content"] == "private-model-only-context"
    assert is_context_anchor(message) is True
    assert f"kind={kind}" in caplog.text
    assert "content=" not in caplog.text


def test_message_semantics_audit_log_never_contains_message_content(caplog):
    sensitive_content = "private-model-context-" + ("x" * 650)

    with caplog.at_level("DEBUG"):
        message = make_context_anchor(
            "async_delegation_completion", sensitive_content
        )

    assert message["content"] == sensitive_content
    assert "action=created" in caplog.text
    assert "class=context_anchor" in caplog.text
    assert "kind=async_delegation_completion" in caplog.text
    assert sensitive_content not in caplog.text
    assert "content=" not in caplog.text
