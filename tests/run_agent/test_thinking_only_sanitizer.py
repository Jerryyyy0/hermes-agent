"""Tests for the thinking-only assistant message sanitizer.

Covers _is_thinking_only_assistant() + _drop_thinking_only_and_merge_users()
in run_agent.py. The sanitizer runs on the per-call api_messages copy and
drops assistant turns that contain only reasoning (no visible content, no
tool_calls). Adjacent user messages left behind are merged so role
alternation is preserved for the provider.

Claude Code uses this exact pattern (filterOrphanedThinkingOnlyMessages +
mergeAdjacentUserMessages in src/utils/messages.ts). See #16823 for the
backstory on why the alternative — fabricating "." stub text — was rejected.
"""

import pytest

from run_agent import AIAgent


# ---------------------------------------------------------------------------
# _is_thinking_only_assistant — detection
# ---------------------------------------------------------------------------


class TestIsThinkingOnlyAssistant:

    def test_plain_assistant_reply_is_not_thinking_only(self):
        msg = {"role": "assistant", "content": "Hello there"}
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_assistant_with_tool_calls_is_not_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": "",
            "reasoning": "let me use a tool",
            "tool_calls": [{"id": "c1", "function": {"name": "terminal", "arguments": "{}"}}],
        }
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_empty_content_plus_reasoning_is_thinking_only(self):
        msg = {"role": "assistant", "content": "", "reasoning": "thinking..."}
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_none_content_plus_reasoning_content_is_thinking_only(self):
        msg = {"role": "assistant", "content": None, "reasoning_content": "thinking..."}
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_whitespace_only_content_plus_reasoning_is_thinking_only(self):
        msg = {"role": "assistant", "content": "   \n\n  ", "reasoning": "r"}
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_empty_content_no_reasoning_is_not_thinking_only(self):
        # If there's no reasoning either, this is just an empty turn — let
        # other sanitizers handle it (orphan-tool-pair, etc.). We only care
        # about the specific thinking-only case.
        msg = {"role": "assistant", "content": ""}
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_list_content_all_thinking_blocks_is_thinking_only(self):
        # Anthropic-native shape
        msg = {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "...", "signature": "sig"},
            ],
            "reasoning": "...",
        }
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_list_content_with_real_text_is_not_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "..."},
                {"type": "text", "text": "Hi there"},
            ],
            "reasoning": "...",
        }
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_list_content_with_tool_use_block_is_not_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "..."},
                {"type": "tool_use", "id": "tu1", "name": "terminal", "input": {}},
            ],
        }
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_list_content_thinking_plus_whitespace_text_is_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "..."},
                {"type": "text", "text": "   "},
            ],
            "reasoning": "...",
        }
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_reasoning_details_list_form_detected(self):
        msg = {
            "role": "assistant",
            "content": "",
            "reasoning_details": [{"type": "thinking", "text": "..."}],
        }
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_codex_reasoning_items_list_form_detected(self):
        msg = {
            "role": "assistant",
            "content": "",
            "codex_reasoning_items": [
                {"type": "reasoning", "id": "rs_123", "encrypted_content": "enc_blob"}
            ],
        }
        assert AIAgent._is_thinking_only_assistant(msg)

    def test_codex_reasoning_items_with_visible_text_is_not_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": "Visible answer",
            "codex_reasoning_items": [
                {"type": "reasoning", "id": "rs_123", "encrypted_content": "enc_blob"}
            ],
        }
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_empty_codex_reasoning_items_list_is_not_thinking_only(self):
        msg = {"role": "assistant", "content": "", "codex_reasoning_items": []}
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_non_reasoning_codex_items_are_not_thinking_only(self):
        msg = {
            "role": "assistant",
            "content": "",
            "codex_reasoning_items": [None, "x", {"type": "other"}],
        }
        assert not AIAgent._is_thinking_only_assistant(msg)

    def test_user_message_never_thinking_only(self):
        assert not AIAgent._is_thinking_only_assistant({"role": "user", "content": ""})

    def test_tool_message_never_thinking_only(self):
        assert not AIAgent._is_thinking_only_assistant(
            {"role": "tool", "content": "", "tool_call_id": "x"}
        )

    def test_non_dict_returns_false(self):
        assert not AIAgent._is_thinking_only_assistant(None)
        assert not AIAgent._is_thinking_only_assistant("hello")


# ---------------------------------------------------------------------------
# _drop_thinking_only_and_merge_users — the full pass
# ---------------------------------------------------------------------------


class TestDropThinkingOnlyAndMergeUsers:

    def test_empty_list_passthrough(self):
        assert AIAgent._drop_thinking_only_and_merge_users([]) == []

    def test_no_thinking_only_messages_is_noop_identity(self):
        msgs = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        # Should return the original list untouched (identity) when no changes.
        assert out is msgs

    def test_merges_adjacent_real_users_only_in_provider_copy(self):
        weather_request = {
            "role": "user",
            "content": "帮我设置定时任务，每三分钟获取今日杭州天气，并生成一个 Markdown 文件。",
            "_turn_key": "turn:3",
        }
        presentation_request = {
            "role": "user",
            "content": "[Workspace::v1: /tmp/workspace]\n请根据大纲制作 PPT 讲稿和 HTML 演示稿。\n[Attached files: 集团简介.docx]",
            "_turn_key": "turn:4",
        }
        canonical_messages = [weather_request, presentation_request]

        provider_messages = AIAgent._drop_thinking_only_and_merge_users(
            canonical_messages
        )

        assert [message["role"] for message in provider_messages] == ["user"]
        assert provider_messages[0]["content"] == (
            weather_request["content"] + "\n\n" + presentation_request["content"]
        )
        assert canonical_messages == [weather_request, presentation_request]

    def test_context_anchor_then_real_user_merges_only_in_provider_copy(self):
        """A durable summary anchor is an explicit canonical-only exception."""
        canonical_messages = [
            {"role": "assistant", "content": "previous answer"},
            {
                "role": "user",
                "content": "[CONTEXT COMPACTION — REFERENCE ONLY]\nsummary",
                "_hermes_message_class": "context_anchor",
                "_hermes_scaffold_kind": "compaction_summary",
            },
            {
                "role": "user",
                "content": "continue with the real request",
                "_turn_key": "turn:real",
            },
        ]

        provider_messages = AIAgent._drop_thinking_only_and_merge_users(
            canonical_messages
        )

        assert [message["role"] for message in provider_messages] == [
            "assistant",
            "user",
        ]
        assert provider_messages[-1]["content"] == (
            "[CONTEXT COMPACTION — REFERENCE ONLY]\nsummary\n\n"
            "continue with the real request"
        )
        assert canonical_messages[1]["_hermes_message_class"] == "context_anchor"
        assert canonical_messages[2]["_turn_key"] == "turn:real"

    def test_drops_thinking_only_between_user_messages_and_merges(self):
        msgs = [
            {"role": "user", "content": "help me with X"},
            {"role": "assistant", "content": "", "reasoning": "let me think"},
            {"role": "user", "content": "ok continue"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert len(out) == 1
        assert out[0]["role"] == "user"
        assert out[0]["content"] == "help me with X\n\nok continue"

    def test_preserves_alternation_after_drop(self):
        msgs = [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "", "reasoning": "..."},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "real reply"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        roles = [m["role"] for m in out]
        assert roles == ["user", "assistant"]
        assert out[0]["content"] == "u1\n\nu2"
        assert out[1]["content"] == "real reply"

    def test_does_not_merge_when_drop_leaves_non_adjacent_users(self):
        # Thinking-only at end of conversation — no trailing user to merge
        msgs = [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "reply"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "", "reasoning": "..."},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert [m["role"] for m in out] == ["user", "assistant", "user"]

    def test_multiple_thinking_only_in_sequence_collapses(self):
        msgs = [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "", "reasoning": "r1"},
            {"role": "assistant", "content": "", "reasoning": "r2"},
            {"role": "user", "content": "u2"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert len(out) == 1
        assert out[0]["content"] == "u1\n\nu2"

    def test_does_not_touch_stored_messages_original_list_unmutated(self):
        original_first_user = {"role": "user", "content": "u1"}
        original_assistant = {"role": "assistant", "content": "", "reasoning": "..."}
        original_second_user = {"role": "user", "content": "u2"}
        msgs = [original_first_user, original_assistant, original_second_user]
        AIAgent._drop_thinking_only_and_merge_users(msgs)
        # Caller passes in a per-call copy already, but the sanitizer itself
        # must not rewrite the dicts it was handed on the drop path.
        # (It CAN mutate merged dicts — those come from the caller's copy.)
        assert original_first_user["content"] == "u1"
        assert original_second_user["content"] == "u2"

    def test_tool_result_between_user_and_thinking_preserved(self):
        # Tool results shouldn't block a drop — but they do block the merge
        # (user/tool are different roles). This scenario shouldn't happen in
        # practice because a thinking-only turn won't have tool_calls, but if
        # it did somehow, the surrounding tool result stays put.
        msgs = [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "t", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "ok"},
            {"role": "assistant", "content": "", "reasoning": "..."},
            {"role": "user", "content": "u2"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert [m["role"] for m in out] == ["user", "assistant", "tool", "user"]

    def test_merge_concatenates_list_content_user_messages(self):
        msgs = [
            {"role": "user", "content": [{"type": "text", "text": "first"}]},
            {"role": "assistant", "content": "", "reasoning": "..."},
            {"role": "user", "content": [{"type": "text", "text": "second"}]},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert len(out) == 1
        assert out[0]["content"] == [
            {"type": "text", "text": "first"},
            {"type": "text", "text": "second"},
        ]

    def test_merge_preserves_cache_control_blocks_in_provider_copy(self):
        first = {
            "role": "user",
            "content": [{
                "type": "text",
                "text": "first",
                "cache_control": {"type": "ephemeral"},
            }],
        }
        second = {
            "role": "user",
            "content": [{
                "type": "text",
                "text": "second",
                "cache_control": {"type": "ephemeral"},
            }],
        }

        out = AIAgent._drop_thinking_only_and_merge_users([first, second])

        assert len(out) == 1
        assert out[0]["content"] == first["content"] + second["content"]
        assert first["content"][0]["text"] == "first"
        assert second["content"][0]["text"] == "second"

    def test_merge_mixed_string_and_list_content(self):
        msgs = [
            {"role": "user", "content": "plain text"},
            {"role": "assistant", "content": "", "reasoning": "..."},
            {"role": "user", "content": [{"type": "text", "text": "block text"}]},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert len(out) == 1
        assert out[0]["content"] == [
            {"type": "text", "text": "plain text"},
            {"type": "text", "text": "block text"},
        ]

    def test_merge_treats_none_user_content_as_empty(self):
        first = {"role": "user", "content": None}
        second = {"role": "user", "content": "real request"}
        third = {"role": "user", "content": None}

        out = AIAgent._drop_thinking_only_and_merge_users([first, second, third])

        assert out == [{"role": "user", "content": "real request"}]
        assert first["content"] is None
        assert second["content"] == "real request"
        assert third["content"] is None

    def test_merge_rejects_unsupported_user_content_type(self):
        messages = [
            {"role": "user", "content": {"unexpected": "shape"}},
            {"role": "user", "content": "real request"},
        ]

        with pytest.raises(TypeError, match="Unsupported adjacent user content"):
            AIAgent._drop_thinking_only_and_merge_users(messages)

    def test_system_messages_ignored_by_pass(self):
        msgs = [
            {"role": "system", "content": "sys prompt"},
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "", "reasoning": "..."},
            {"role": "user", "content": "u2"},
        ]
        out = AIAgent._drop_thinking_only_and_merge_users(msgs)
        assert len(out) == 2
        assert out[0]["role"] == "system"
        assert out[1]["role"] == "user"
        assert out[1]["content"] == "u1\n\nu2"
