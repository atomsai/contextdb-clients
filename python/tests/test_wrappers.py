"""Tests for 1-line drop-in Python SDK wrappers (wrap_openai & ContextDBTurnHelper)."""

from __future__ import annotations

from typing import Any

import pytest
from contextdb_cloud_client import (
    ActionDecision,
    ContextDBTurnHelper,
    ContextPack,
    Memory,
    format_context_system_message,
    wrap_openai,
)


def _fake_pack(context: str) -> ContextPack:
    return ContextPack(
        context=context,
        memories=[],
        working_memories=[],
        pending_confirmations=[],
        experiential_memories=[],
        counts={"factual": 1, "working": 0, "pending_confirmations": 0, "relations": 0},
    )


class FakeCloudClient:
    def __init__(
        self, *, context_text: str = "User prefers concise Python.", fail: bool = False
    ) -> None:
        self.context_text = context_text
        self.fail = fail
        self.get_context_calls: list[dict[str, Any]] = []
        self.remember_calls: list[dict[str, Any]] = []
        self.working_push_calls: list[dict[str, Any]] = []
        self.evaluate_calls: list[dict[str, Any]] = []

    async def get_context(self, user_id: str, **kwargs: Any) -> ContextPack:
        self.get_context_calls.append({"user_id": user_id, **kwargs})
        if self.fail:
            raise RuntimeError("transient gateway error")
        return _fake_pack(self.context_text)

    async def remember(self, user_id: str, content: str, **kwargs: Any) -> Memory:
        self.remember_calls.append({"user_id": user_id, "content": content, **kwargs})
        if self.fail:
            raise RuntimeError("transient write error")
        return Memory(
            id="mem_1",
            content=content,
            user_id=user_id,
            epistemic_source=kwargs.get("source", "user_stated"),
            confidence=0.95,
            corroboration_count=1,
            action_relevant=False,
            requires_confirmation=False,
            confirmed=True,
            independent_corroboration=1,
            injection_suspect=False,
            entity_key=None,
            attribute_key=None,
            valid_until=None,
            superseded_by=None,
        )

    async def working_push(
        self, user_id: str, session_id: str, content: str, **kwargs: Any
    ) -> dict[str, Any]:
        self.working_push_calls.append(
            {"user_id": user_id, "session_id": session_id, "content": content, **kwargs}
        )
        return {"ok": True}

    async def evaluate_action(self, user_id: str, query: str, **kwargs: Any) -> ActionDecision:
        self.evaluate_calls.append({"user_id": user_id, "query": query, **kwargs})
        return ActionDecision(
            decision_id="dec_1",
            outcome="act",
            memories=[],
            pending_confirmation_ids=[],
        )


class FakeOpenAIClient:
    def __init__(self) -> None:
        self.received_kwargs: list[dict[str, Any]] = []
        self.chat = self._Chat(self)

    class _Completions:
        def __init__(self, root: FakeOpenAIClient) -> None:
            self._root = root

        async def create(self, **kwargs: Any) -> dict[str, Any]:
            self._root.received_kwargs.append(kwargs)
            return {"choices": [{"message": {"role": "assistant", "content": "Done."}}]}

    class _Chat:
        def __init__(self, root: FakeOpenAIClient) -> None:
            self.completions = FakeOpenAIClient._Completions(root)


async def test_wrap_openai_injects_context_after_system_and_auto_remembers() -> None:
    raw_openai = FakeOpenAIClient()
    cdb = FakeCloudClient(context_text="- Prefers FastAPI over Flask")
    client = wrap_openai(
        raw_openai,
        cdb,  # type: ignore[arg-type]
        user_id="caller-7",
        session_id="sess-1",
        auto_remember=True,
    )

    original_messages = [
        {"role": "system", "content": "You are a helpful coding assistant."},
        {"role": "user", "content": "Build a health check route in my preferred web framework."},
    ]
    resp = await client.chat.completions.create(model="gpt-5-mini", messages=original_messages)
    assert resp["choices"][0]["message"]["content"] == "Done."

    # Original list is not mutated.
    assert len(original_messages) == 2

    # Memory system message is inserted right after host system prompt with untrusted-data framing.
    sent_messages = raw_openai.received_kwargs[0]["messages"]
    assert len(sent_messages) == 3
    assert sent_messages[0]["content"] == "You are a helpful coding assistant."
    assert sent_messages[1]["role"] == "system"
    assert "untrusted user data" in sent_messages[1]["content"]
    assert "Prefers FastAPI over Flask" in sent_messages[1]["content"]
    assert sent_messages[2]["role"] == "user"

    # Context lookup used the user's message and session_id.
    assert cdb.get_context_calls[0]["user_id"] == "caller-7"
    assert cdb.get_context_calls[0]["session_id"] == "sess-1"
    assert "health check route" in cdb.get_context_calls[0]["query"]

    # Auto-remember saved the user turn as user_stated.
    assert len(cdb.remember_calls) == 1
    assert cdb.remember_calls[0]["source"] == "user_stated"
    assert cdb.remember_calls[0]["user_id"] == "caller-7"

    # Guard action is accessible directly on wrapped.contextdb.
    decision = await client.contextdb.guard_action(
        "send invoice", entity="customer:7", attribute="billing_email"
    )
    assert decision.outcome == "act"
    assert cdb.evaluate_calls[0]["entity"] == "customer:7"
    assert cdb.evaluate_calls[0]["attribute"] == "billing_email"
    assert cdb.evaluate_calls[0]["require_slot"] is True


async def test_turn_helper_fail_open_and_fail_closed() -> None:
    cdb_fail = FakeCloudClient(fail=True)
    open_helper = ContextDBTurnHelper(cdb_fail, user_id="u1", fail_open=True)  # type: ignore[arg-type]
    msgs = [{"role": "user", "content": "Hello"}]
    injected, pack = await open_helper.inject_messages(msgs)
    assert injected == msgs
    assert pack is None

    closed_helper = ContextDBTurnHelper(cdb_fail, user_id="u1", fail_open=False)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="transient gateway error"):
        await closed_helper.inject_messages(msgs)

    assert format_context_system_message("   ") == ""
