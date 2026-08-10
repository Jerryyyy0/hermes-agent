"""Regression coverage for durable compaction-summary context anchors."""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture()
def compressor():
    from agent.context_compressor import ContextCompressor

    with patch(
        "agent.context_compressor.get_model_context_length",
        return_value=100_000,
    ):
        return ContextCompressor(
            model="test/model",
            threshold_percent=0.85,
            protect_first_n=1,
            protect_last_n=2,
            quiet_mode=True,
        )


def _compress_at_boundary(compressor, messages, compress_end):
    from agent.context_compressor import SUMMARY_PREFIX

    with (
        patch.object(
            compressor,
            "_find_tail_cut_by_tokens",
            return_value=compress_end,
        ),
        patch.object(
            compressor,
            "_generate_summary",
            return_value=f"{SUMMARY_PREFIX}\ncompressed history",
        ),
    ):
        return compressor.compress(messages, current_tokens=90_000)


def _summary_row(messages):
    return next(
        message
        for message in messages
        if message.get("_hermes_message_class") == "context_anchor"
        and message.get("_hermes_scaffold_kind") == "compaction_summary"
    )


def test_context_anchor_marker_preserves_existing_assistant_role():
    from agent.message_semantics import mark_context_anchor

    summary = mark_context_anchor(
        {"role": "assistant", "content": "summary"},
        "compaction_summary",
    )

    assert summary == {
        "role": "assistant",
        "content": "summary",
        "_hermes_message_class": "context_anchor",
        "_hermes_scaffold_kind": "compaction_summary",
    }


def test_head_assistant_tail_user_keeps_tail_and_sidecar_intact(compressor):
    """The old double-collision branch rewrites the real tail user."""
    from agent.context_compressor import _SUMMARY_END_MARKER

    compressor.protect_first_n = 2
    tail = {
        "role": "user",
        "content": "current real request",
        "api_content": "current real request\n\nprivate injected context",
        "_turn_key": "turn:current",
        "source_message_id": "source:current",
    }
    messages = [
        {"role": "user", "content": "head request"},
        {"role": "assistant", "content": "head response"},
        {"role": "user", "content": "middle request"},
        {"role": "assistant", "content": "middle response"},
        tail,
        {"role": "assistant", "content": "tail response"},
        {"role": "user", "content": "latest request"},
    ]

    result = _compress_at_boundary(compressor, messages, compress_end=4)

    summary = _summary_row(result)
    persisted_tail = next(
        message for message in result if message.get("_turn_key") == "turn:current"
    )
    assert summary["role"] == "user"
    assert summary["content"].endswith(_SUMMARY_END_MARKER)
    assert persisted_tail == tail


def test_head_user_tail_assistant_uses_user_anchor_without_merging_tail(compressor):
    """A standalone assistant summary would be canonically merged into tail."""
    from agent.context_compressor import _SUMMARY_END_MARKER

    tail = {
        "role": "assistant",
        "content": "real tail response",
        "api_content": "real tail response on wire",
        "source_message_id": "source:tail-assistant",
    }
    messages = [
        {"role": "user", "content": "head request"},
        {"role": "assistant", "content": "middle response"},
        {"role": "user", "content": "middle request"},
        tail,
        {"role": "user", "content": "tail follow-up"},
        {"role": "assistant", "content": "latest response"},
    ]

    result = _compress_at_boundary(compressor, messages, compress_end=3)

    summary = _summary_row(result)
    persisted_tail = next(
        message
        for message in result
        if message.get("source_message_id") == "source:tail-assistant"
    )
    assert summary["role"] == "user"
    assert summary["content"].endswith(_SUMMARY_END_MARKER)
    assert persisted_tail == tail
