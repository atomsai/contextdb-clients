"""Unit tests for zero-dependency duck-typed framework adapters."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from contextdb_cloud_client import (
    ActionDecision,
    CloudClient,
    ContextDBCloudClient,
    ContextDBCrewAIMemory,
    ContextDBLangGraphStore,
    ContextDBOpenAIAgentsHooks,
    ContextPack,
    ExecutionReceipt,
    ExecutionReceiptResponse,
    ForgetResponse,
    Memory,
    RecallResult,
    VoiceTurnMemory,
)


def _memory(
    mem_id: str,
    content: str,
    *,
    user_id: str = "caller-1",
    entity: str | None = None,
    attribute: str | None = None,
    confidence: float = 0.95,
    source: str = "agent_inferred",
) -> Memory:
    return Memory(
        id=mem_id,
        content=content,
        user_id=user_id,
        epistemic_source=source,
        confidence=confidence,
        corroboration_count=1,
        action_relevant=False,
        requires_confirmation=False,
        confirmed=True,
        independent_corroboration=1,
        injection_suspect=False,
        entity_key=entity,
        attribute_key=attribute,
        valid_until=None,
        superseded_by=None,
    )


class _StubClient:
    """In-memory stub matching the CloudClient async surface."""

    def __init__(self, *, delay_seconds: float = 0.0, fail_context: bool = False) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.memories: list[Memory] = []
        self.delay_seconds = delay_seconds
        self.fail_context = fail_context

    async def remember(
        self,
        user_id: str,
        content: str,
        *,
        source: str,
        confidence: float | None = None,
        action_relevant: bool | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        ttl_seconds: int | None = None,
        space: str | None = None,
        **_: Any,
    ) -> Memory:
        self.calls.append(
            (
                "remember",
                {
                    "user_id": user_id,
                    "content": content,
                    "source": source,
                    "confidence": confidence,
                    "action_relevant": action_relevant,
                    "entity": entity,
                    "attribute": attribute,
                    "ttl_seconds": ttl_seconds,
                    "space": space,
                },
            )
        )
        mem = _memory(
            f"mem-{len(self.memories) + 1}",
            content,
            user_id=f"space:{space}" if space else user_id,
            entity=entity,
            attribute=attribute,
            confidence=confidence if confidence is not None else 0.95,
            source=source,
        )
        self.memories.append(mem)
        return mem

    async def list_memories(
        self,
        user_id: str,
        *,
        entity: str | None = None,
        attribute: str | None = None,
        limit: int = 50,
        **_: Any,
    ) -> list[Memory]:
        self.calls.append(
            (
                "list_memories",
                {
                    "user_id": user_id,
                    "entity": entity,
                    "attribute": attribute,
                    "limit": limit,
                },
            )
        )
        matched = [
            m
            for m in self.memories
            if m.user_id == user_id
            and (entity is None or m.entity_key == entity)
            and (attribute is None or m.attribute_key == attribute)
        ]
        return matched[:limit]

    async def recall(
        self,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        entity: str | None = None,
        min_confidence: float | None = None,
        space: str | None = None,
        **_: Any,
    ) -> RecallResult:
        self.calls.append(
            (
                "recall",
                {
                    "user_id": user_id,
                    "query": query,
                    "top_k": top_k,
                    "entity": entity,
                    "min_confidence": min_confidence,
                    "space": space,
                },
            )
        )
        target_uid = f"space:{space}" if space else user_id
        matched = [
            m
            for m in self.memories
            if m.user_id == target_uid
            and (entity is None or m.entity_key == entity)
            and (min_confidence is None or m.confidence >= min_confidence)
        ][:top_k]
        return RecallResult(
            context="\n".join(m.content for m in matched),
            memories=matched,
        )

    async def forget(
        self,
        user_id: str,
        *,
        memory_id: str | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        erase_partition: bool = False,
        confirmation: str | None = None,
        idempotency_key: str | None = None,
        **_: Any,
    ) -> ForgetResponse:
        self.calls.append(
            (
                "forget",
                {
                    "user_id": user_id,
                    "memory_id": memory_id,
                    "entity": entity,
                    "attribute": attribute,
                    "erase_partition": erase_partition,
                    "confirmation": confirmation,
                    "idempotency_key": idempotency_key,
                },
            )
        )
        before = len(self.memories)
        if erase_partition:
            self.memories = [m for m in self.memories if m.user_id != user_id]
            mode = "partition"
        else:
            self.memories = [
                m
                for m in self.memories
                if not (
                    m.user_id == user_id
                    and m.entity_key == entity
                    and m.attribute_key == attribute
                )
            ]
            mode = "slot"
        return ForgetResponse(
            mode=mode,  # type: ignore[arg-type]
            deleted=before - len(self.memories),
            verified=True if erase_partition else None,
            request_id="req-forget",
            memory_version=2,
            primary_wal_lsn="0/2",
        )

    async def get_context(
        self,
        user_id: str,
        *,
        query: str | None = None,
        session_id: str | None = None,
        top_k: int = 10,
        max_context_tokens: int = 1024,
        space: str | None = None,
        **_: Any,
    ) -> ContextPack:
        self.calls.append(
            (
                "get_context",
                {
                    "user_id": user_id,
                    "query": query,
                    "session_id": session_id,
                    "top_k": top_k,
                    "max_context_tokens": max_context_tokens,
                    "space": space,
                },
            )
        )
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.fail_context:
            raise RuntimeError("transient outage")
        return ContextPack(
            context="Caller prefers window seats",
            memories=list(self.memories),
            working_memories=[],
            pending_confirmations=[],
            experiential_memories=[],
            counts={
                "factual": len(self.memories),
                "working": 0,
                "pending_confirmations": 0,
                "relations": 0,
                "experiential": 0,
            },
        )

    async def evaluate_action(
        self,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        entity: str | None = None,
        attribute: str | None = None,
        require_slot: bool = False,
        space: str | None = None,
        **_: Any,
    ) -> ActionDecision:
        self.calls.append(
            (
                "evaluate_action",
                {
                    "user_id": user_id,
                    "query": query,
                    "top_k": top_k,
                    "entity": entity,
                    "attribute": attribute,
                    "require_slot": require_slot,
                    "space": space,
                },
            )
        )
        return ActionDecision(
            decision_id="dec-123",
            outcome="act",
            memories=list(self.memories),
            pending_confirmation_ids=[],
            slot_scoped=bool(entity and attribute),
        )

    async def report_execution(
        self,
        user_id: str,
        decision_id: str,
        action_name: str,
        status: str,
        *,
        idempotency_key: str,
        external_ref: str | None = None,
        error_code: str | None = None,
        **_: Any,
    ) -> ExecutionReceiptResponse:
        self.calls.append(
            (
                "report_execution",
                {
                    "user_id": user_id,
                    "decision_id": decision_id,
                    "action_name": action_name,
                    "status": status,
                    "idempotency_key": idempotency_key,
                    "external_ref": external_ref,
                    "error_code": error_code,
                },
            )
        )
        return ExecutionReceiptResponse(
            decision_id=decision_id,
            outcome="act",
            receipt=ExecutionReceipt(
                id="rcp-1",
                decision_id=decision_id,
                action_name=action_name,
                status=status,  # type: ignore[arg-type]
                policy_alignment="aligned",
                external_ref=external_ref,
                error_code=error_code,
                request_id="req-rcp",
                created_at="2026-12-12T00:00:00Z",
            ),
        )

    async def working_push(
        self,
        user_id: str,
        session_id: str,
        content: str,
        **_: Any,
    ) -> None:
        self.calls.append(
            (
                "working_push",
                {"user_id": user_id, "session_id": session_id, "content": content},
            )
        )


def test_contextdb_cloud_client_alias() -> None:
    assert ContextDBCloudClient is CloudClient


async def test_langgraph_store_async_and_sync_lifecycle() -> None:
    stub = _StubClient()
    store = ContextDBLangGraphStore(stub, user_id="alice")  # type: ignore[arg-type]

    # Async lifecycle: aput -> aget -> asearch -> adelete
    await store.aput(("prefs", "travel"), "seat", {"seat": "window", "tier": "gold"}, ttl=5)
    item = await store.aget(("prefs", "travel"), "seat")
    assert item is not None
    assert item.key == "seat"
    assert item.value == {"seat": "window", "tier": "gold"}
    assert stub.calls[0][1]["ttl_seconds"] == 300

    found = await store.asearch(("prefs", "travel"), query="seat", filter={"tier": "gold"})
    assert len(found) == 1
    assert found[0].value["seat"] == "window"

    miss = await store.asearch(("prefs", "travel"), query="seat", filter={"tier": "silver"})
    assert miss == []

    deleted = await store.adelete(("prefs", "travel"), "seat")
    assert deleted.deleted == 1
    assert await store.aget(("prefs", "travel"), "seat") is None

    # Sync lifecycle (works even while an event loop is running!)
    store.put(("prefs", "billing"), "currency", {"code": "USD"})
    sync_item = store.get(("prefs", "billing"), "currency")
    assert sync_item is not None
    assert sync_item.value == {"code": "USD"}
    assert len(store.search(("prefs", "billing"))) == 1
    store.delete(("prefs", "billing"), "currency")
    assert store.get(("prefs", "billing"), "currency") is None


async def test_langgraph_store_shared_space_routing() -> None:
    stub = _StubClient()
    store = ContextDBLangGraphStore(
        stub, user_id="alice", space="eng-standards"  # type: ignore[arg-type]
    )
    await store.aput(("standards",), "linter", {"tool": "ruff"})
    assert stub.calls[0][1]["space"] == "eng-standards"

    got = await store.aget(("standards",), "linter")
    assert got is not None
    assert got.value == {"tool": "ruff"}


def test_crewai_memory_save_search_reset() -> None:
    stub = _StubClient()
    mem = ContextDBCrewAIMemory(
        stub, user_id="crew-user-1", space="support-playbooks"  # type: ignore[arg-type]
    )

    saved = mem.save(
        "Escalate billing disputes above $500 to tier-2.",
        metadata={"entity": "policy", "attribute": "escalation", "confidence": 0.9},
        agent="triage-agent",
    )
    assert saved.id == "mem-1"
    assert stub.calls[0][1]["space"] == "support-playbooks"

    hits = mem.search("billing dispute", limit=3, score_threshold=0.5)
    assert len(hits) == 1
    assert hits[0]["memory"] == "Escalate billing disputes above $500 to tier-2."
    assert hits[0]["score"] == 0.9

    reset_res = mem.reset(idempotency_key="crewai-reset-0001")
    assert reset_res.mode == "partition"
    assert reset_res.deleted == 1
    assert stub.calls[-1][1]["user_id"] == "space:support-playbooks"


async def test_openai_agents_hooks_lifecycle() -> None:
    stub = _StubClient()
    hooks = ContextDBOpenAIAgentsHooks(
        stub, user_id="caller-1", session_id="sess-1", space="eng-standards"  # type: ignore[arg-type]
    )

    pack = await hooks.before_turn("seat preference")
    assert pack is not None
    assert "Caller prefers window seats" in hooks.last_system_prompt
    assert stub.calls[-1][1]["space"] == "eng-standards"

    decision = await hooks.before_tool(
        "book_flight",
        "book window seat",
        entity="user",
        attribute="seat_preference",
    )
    assert decision.outcome == "act"
    assert stub.calls[-1][1]["require_slot"] is True

    receipt = await hooks.report_tool_execution(
        "book_flight",
        "succeeded",
        idempotency_key="exec-book-0001",
        external_ref="pnr-99",
    )
    assert receipt.receipt.status == "succeeded"

    saved = await hooks.after_turn("Confirmed window seat on flight 42.")
    assert saved is not None

    # Duck-typed RunHooks aliases
    @dataclass
    class _FakeTool:
        name: str

    await hooks.on_agent_start(object(), object(), query="follow up")
    await hooks.on_tool_start(object(), object(), _FakeTool(name="send_sms"))
    await hooks.on_agent_end(object(), object(), "Sent confirmation SMS.")
    assert any(name == "evaluate_action" for name, _ in stub.calls)


async def test_voice_turn_memory_hydrate_gate_commit_and_timeout() -> None:
    fast_stub = _StubClient()
    voice = VoiceTurnMemory(
        fast_stub,  # type: ignore[arg-type]
        user_id="caller-9",
        session_id="call-42",
        timeout_ms=200.0,
    )

    ctx = await voice.hydrate_turn("Can I reschedule to Friday?")
    assert not ctx.timed_out
    assert "Caller prefers window seats" in ctx.system_prompt
    assert ctx.pack is not None

    decision = await voice.gate_action(
        "reschedule appointment",
        entity="appointment",
        attribute="preferred_day",
    )
    assert decision.outcome == "act"
    assert fast_stub.calls[-1][1]["require_slot"] is True

    saved = await voice.commit_turn(
        "Move my appointment to Friday at 2pm.",
        assistant_transcript="Done, moved to Friday at 2pm.",
        record_working_note=True,
    )
    assert saved is not None
    assert any(name == "working_push" for name, _ in fast_stub.calls)

    # Strict voice latency budget fails open cleanly on timeout
    slow_stub = _StubClient(delay_seconds=0.25)
    slow_voice = VoiceTurnMemory(
        slow_stub,  # type: ignore[arg-type]
        user_id="caller-9",
        timeout_ms=15.0,
        fail_open=True,
    )
    timed_out_ctx = await slow_voice.hydrate_turn("hello")
    assert timed_out_ctx.timed_out is True
    assert timed_out_ctx.pack is None
    assert timed_out_ctx.system_prompt == ""
