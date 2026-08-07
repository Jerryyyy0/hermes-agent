"""get_messages_as_conversation(repair_alternation=True) — heal structural
corruption without rewriting canonical user turns.

A turn that persists a user row but no assistant row (e.g. its reply was
suppressed, or two concurrent turns interleaved their flushes) can leave a
``user;user`` pair in state.db. Those rows may be separate real user turns, so
restore must preserve them. Provider-only request shaping is responsible for
coalescing them when an API requires strict role alternation.

Default (``repair_alternation=False``) must stay verbatim: inspection and
export consumers (trace upload, context guard) read the transcript as-is.
"""

import pytest

from hermes_state import SessionDB


@pytest.fixture()
def db(tmp_path):
    db_path = tmp_path / "test_state.db"
    session_db = SessionDB(db_path=db_path)
    yield session_db
    session_db.close()


def _seed_wedged_session(db, session_id="s1"):
    """assistant → user → user (no assistant row between): the durable wedge."""
    db.create_session(session_id, "system prompt")
    db.append_message(session_id=session_id, role="user", content="first ask")
    db.append_message(session_id=session_id, role="assistant", content="first reply")
    db.append_message(session_id=session_id, role="user", content="unanswered turn")
    db.append_message(session_id=session_id, role="user", content="next turn")
    db.append_message(session_id=session_id, role="assistant", content="next reply")


def test_default_load_is_verbatim(db):
    _seed_wedged_session(db)
    messages = db.get_messages_as_conversation("s1")
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "user", "user", "assistant"]


def test_repair_alternation_preserves_user_pair(db):
    _seed_wedged_session(db)
    messages = db.get_messages_as_conversation("s1", repair_alternation=True)
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "user", "user", "assistant"]
    assert messages[2]["content"] == "unanswered turn"
    assert messages[3]["content"] == "next turn"


def test_repaired_load_preserves_users_under_prerequest_repair(db):
    """Canonical pre-request repair must not coalesce restored user turns."""
    from agent.agent_runtime_helpers import repair_message_sequence

    _seed_wedged_session(db)
    messages = db.get_messages_as_conversation("s1", repair_alternation=True)
    assert repair_message_sequence(None, messages) == 0
    assert [m["content"] for m in messages if m["role"] == "user"] == [
        "first ask",
        "unanswered turn",
        "next turn",
    ]


def test_repaired_load_survives_full_rewrite_with_api_content(db):
    """Retry/compression rewrites must not persist a provider-only aggregate."""
    db.create_session("rewrite", "system prompt")
    db.append_message(
        session_id="rewrite",
        role="user",
        content="first request",
        api_content="first request with injected context",
    )
    db.append_message(
        session_id="rewrite",
        role="user",
        content="second request",
        api_content="second request with attachment context",
    )

    restored = db.get_messages_as_conversation(
        "rewrite", repair_alternation=True
    )
    db.replace_messages("rewrite", restored)
    rewritten = db.get_messages_as_conversation("rewrite")

    assert [(m["content"], m.get("api_content")) for m in rewritten] == [
        ("first request", "first request with injected context"),
        ("second request", "second request with attachment context"),
    ]


def test_repair_noop_on_clean_transcript(db):
    db.create_session("s2", "system prompt")
    db.append_message(session_id="s2", role="user", content="ask")
    db.append_message(session_id="s2", role="assistant", content="reply")
    verbatim = db.get_messages_as_conversation("s2")
    repaired = db.get_messages_as_conversation("s2", repair_alternation=True)
    assert [m["role"] for m in repaired] == [m["role"] for m in verbatim]
    assert [m["content"] for m in repaired] == [m["content"] for m in verbatim]


# ---------------------------------------------------------------------------
# The live-replay restore SITES must pass repair_alternation=True. The initial
# fix covered gateway load_transcript + CLI startup resume; these are the other
# live-replay restore paths (ACP session resume, CLI /resume, TUI resume) that
# hand the loaded transcript to a live agent for subsequent turns.
# ---------------------------------------------------------------------------


def _seed_wedged_acp_session(db, session_id="acp1"):
    db.create_session(session_id, "acp")
    db.append_message(session_id=session_id, role="user", content="first ask")
    db.append_message(session_id=session_id, role="assistant", content="first reply")
    db.append_message(session_id=session_id, role="user", content="unanswered turn")
    db.append_message(session_id=session_id, role="user", content="next turn")
    db.append_message(session_id=session_id, role="assistant", content="next reply")


def test_acp_restore_preserves_real_user_turns_for_live_replay(db):
    """ACP live replay must not turn provider shaping into transcript state."""
    from acp_adapter.session import SessionManager

    _seed_wedged_acp_session(db, "acp1")

    class _StubAgent:
        model = "stub"

    mgr = SessionManager(agent_factory=lambda: _StubAgent(), db=db)
    state = mgr._restore("acp1")

    assert state is not None
    roles = [m["role"] for m in state.history]
    assert roles == ["user", "assistant", "user", "user", "assistant"], roles
    assert state.history[2]["content"] == "unanswered turn"
    assert state.history[3]["content"] == "next turn"
