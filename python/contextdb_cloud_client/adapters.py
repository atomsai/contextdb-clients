"""Zero-dependency, duck-typed framework adapters for ContextDB Cloud.

These adapters avoid importing heavy third-party framework packages at runtime
so applications using LangGraph, CrewAI, OpenAI Agents SDK, or voice pipelines
(LiveKit, Pipecat, Retell) can adopt ContextDB with only ``contextdb-cloud-client``.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import time
import uuid
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from contextdb_cloud_client.client import CloudClient
from contextdb_cloud_client.types import (
    ActionDecision,
    ContextPack,
    EpistemicSource,
    ExecutionReceiptResponse,
    ForgetResponse,
    Memory,
    ReceiptStatus,
)
from contextdb_cloud_client.wrappers import format_context_system_message

_logger = logging.getLogger(__name__)
_T = TypeVar("_T")


def _run_sync(coro: Coroutine[Any, Any, _T]) -> _T:
    """Run an async coroutine from sync code, even if an event loop is active."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _decode_json_value(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"value": parsed}
    except (TypeError, ValueError):
        return {"content": raw}


def _matches_filter(value: dict[str, Any], flt: dict[str, Any] | None) -> bool:
    if not flt:
        return True
    for k, expected in flt.items():
        if value.get(k) != expected:
            return False
    return True


@dataclass(frozen=True)
class LangGraphStoreItem:
    """Duck-typed LangGraph ``Item`` / ``SearchItem`` record."""

    namespace: tuple[str, ...]
    key: str
    value: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None
    score: float | None = None
    memory_id: str | None = None


class ContextDBLangGraphStore:
    """Duck-typed LangGraph ``BaseStore`` backed by ``ContextDBCloudClient``.

    Implements both synchronous (``get``, ``put``, ``search``, ``delete``) and
    asynchronous (``aget``, ``aput``, ``asearch``, ``adelete``) methods without
    requiring ``langgraph`` to be installed at import time.
    """

    def __init__(
        self,
        client: CloudClient,
        *,
        user_id: str | None = None,
        space: str | None = None,
        source: EpistemicSource = "agent_inferred",
    ) -> None:
        self.client = client
        self.user_id = user_id
        self.space = space
        self.source: EpistemicSource = source

    def _resolve_scope(
        self,
        namespace: Sequence[str],
    ) -> tuple[str, str]:
        parts = tuple(str(part).strip() for part in namespace if str(part).strip())
        if self.user_id is not None:
            uid = self.user_id
            entity = "/".join(parts) if parts else "default"
        elif parts:
            uid = parts[0]
            entity = "/".join(parts[1:]) if len(parts) > 1 else "default"
        else:
            uid = "default"
            entity = "default"
        return uid, entity[:200]

    def _partition_user_id(self, uid: str) -> str:
        if self.space is not None:
            return f"space:{self.space}"
        return uid

    def _item_from_memory(
        self,
        mem: Memory,
        namespace_fallback: tuple[str, ...],
        key_fallback: str | None = None,
    ) -> LangGraphStoreItem:
        if mem.entity_key:
            ns_parts = tuple(p for p in mem.entity_key.split("/") if p)
            if self.user_id is None and namespace_fallback:
                ns = (namespace_fallback[0], *ns_parts) if ns_parts != ("default",) else (namespace_fallback[0],)
            else:
                ns = ns_parts
        else:
            ns = namespace_fallback
        item_key = mem.attribute_key or key_fallback or mem.id
        return LangGraphStoreItem(
            namespace=ns,
            key=item_key,
            value=_decode_json_value(mem.content),
            score=mem.confidence,
            memory_id=mem.id,
        )

    async def aget(
        self,
        namespace: tuple[str, ...],
        key: str,
    ) -> LangGraphStoreItem | None:
        uid, entity = self._resolve_scope(namespace)
        memories = await self.client.list_memories(
            self._partition_user_id(uid),
            entity=entity,
            attribute=key,
            limit=1,
        )
        if not memories:
            return None
        return self._item_from_memory(memories[0], tuple(namespace), key_fallback=key)

    async def aput(
        self,
        namespace: tuple[str, ...],
        key: str,
        value: dict[str, Any],
        *,
        index: bool | list[str] | None = None,
        ttl: float | None = None,
        ttl_seconds: int | None = None,
    ) -> Memory:
        del index  # Indexing is handled server-side by ContextDB.
        uid, entity = self._resolve_scope(namespace)
        resolved_ttl = ttl_seconds
        if resolved_ttl is None and ttl is not None:
            resolved_ttl = max(60, round(float(ttl) * 60))
        serialized = json.dumps(value, sort_keys=True, ensure_ascii=False)
        return await self.client.remember(
            uid,
            serialized,
            source=self.source,
            entity=entity,
            attribute=key,
            ttl_seconds=resolved_ttl,
            space=self.space,
        )

    async def asearch(
        self,
        namespace_prefix: tuple[str, ...],
        *,
        query: str | None = None,
        filter: dict[str, Any] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[LangGraphStoreItem]:
        uid, entity = self._resolve_scope(namespace_prefix)
        has_prefix = len(namespace_prefix) > (0 if self.user_id is not None else 1)
        entity_filter = entity if has_prefix else None
        fetch_k = max(1, limit + offset)

        if query:
            recalled = await self.client.recall(
                uid,
                query,
                top_k=min(fetch_k, 50),
                entity=entity_filter,
                space=self.space,
            )
            memories = recalled.memories
        else:
            memories = await self.client.list_memories(
                self._partition_user_id(uid),
                entity=entity_filter,
                limit=min(fetch_k, 200),
            )

        items: list[LangGraphStoreItem] = []
        prefix_tuple = tuple(namespace_prefix)
        for mem in memories:
            item = self._item_from_memory(mem, prefix_tuple)
            if _matches_filter(item.value, filter):
                items.append(item)
        return items[offset : offset + limit]

    async def adelete(
        self,
        namespace: tuple[str, ...],
        key: str,
    ) -> ForgetResponse:
        uid, entity = self._resolve_scope(namespace)
        return await self.client.forget(
            self._partition_user_id(uid),
            entity=entity,
            attribute=key,
        )

    def get(
        self,
        namespace: tuple[str, ...],
        key: str,
    ) -> LangGraphStoreItem | None:
        return _run_sync(self.aget(namespace, key))

    def put(
        self,
        namespace: tuple[str, ...],
        key: str,
        value: dict[str, Any],
        *,
        index: bool | list[str] | None = None,
        ttl: float | None = None,
        ttl_seconds: int | None = None,
    ) -> Memory:
        return _run_sync(
            self.aput(
                namespace,
                key,
                value,
                index=index,
                ttl=ttl,
                ttl_seconds=ttl_seconds,
            )
        )

    def search(
        self,
        namespace_prefix: tuple[str, ...],
        *,
        query: str | None = None,
        filter: dict[str, Any] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[LangGraphStoreItem]:
        return _run_sync(
            self.asearch(
                namespace_prefix,
                query=query,
                filter=filter,
                limit=limit,
                offset=offset,
            )
        )

    def delete(
        self,
        namespace: tuple[str, ...],
        key: str,
    ) -> ForgetResponse:
        return _run_sync(self.adelete(namespace, key))


class ContextDBCrewAIMemory:
    """Duck-typed CrewAI memory adapter (``save``, ``search``, ``reset``)."""

    def __init__(
        self,
        client: CloudClient,
        *,
        user_id: str,
        space: str | None = None,
        source: EpistemicSource = "agent_inferred",
    ) -> None:
        self.client = client
        self.user_id = user_id
        self.space = space
        self.source: EpistemicSource = source

    def _extract_content(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        if hasattr(value, "value") and isinstance(value.value, str):
            return value.value
        if hasattr(value, "content") and isinstance(value.content, str):
            return value.content
        return json.dumps(value, sort_keys=True, ensure_ascii=False)

    async def asave(
        self,
        value: Any,
        metadata: dict[str, Any] | None = None,
        agent: str | None = None,
    ) -> Memory:
        meta = dict(metadata or {})
        content = self._extract_content(value)
        source: EpistemicSource = meta.get("source", self.source)
        confidence = meta.get("confidence")
        action_relevant = meta.get("action_relevant")
        entity = meta.get("entity")
        attribute = meta.get("attribute")
        if entity is None and attribute is not None and agent:
            entity = agent
        if (entity is None) != (attribute is None):
            entity = None
            attribute = None
        ttl_seconds = meta.get("ttl_seconds")
        space = meta.get("space", self.space)
        return await self.client.remember(
            self.user_id,
            content,
            source=source,
            confidence=confidence,
            action_relevant=action_relevant,
            entity=entity,
            attribute=attribute,
            ttl_seconds=ttl_seconds,
            space=space,
        )

    async def asearch(
        self,
        query: str,
        limit: int = 5,
        score_threshold: float = 0.0,
    ) -> list[dict[str, Any]]:
        result = await self.client.recall(
            self.user_id,
            query,
            top_k=limit,
            min_confidence=score_threshold if score_threshold > 0 else None,
            space=self.space,
        )
        return [
            {
                "id": mem.id,
                "memory": mem.content,
                "content": mem.content,
                "score": mem.confidence,
                "metadata": {
                    "epistemic_source": mem.epistemic_source,
                    "entity": mem.entity_key,
                    "attribute": mem.attribute_key,
                    "confirmed": mem.confirmed,
                    "action_relevant": mem.action_relevant,
                },
            }
            for mem in result.memories
        ]

    async def areset(
        self,
        *,
        idempotency_key: str | None = None,
    ) -> ForgetResponse:
        target_uid = f"space:{self.space}" if self.space else self.user_id
        key = idempotency_key or f"crewai-reset-{uuid.uuid4().hex}"
        return await self.client.forget(
            target_uid,
            erase_partition=True,
            confirmation=target_uid,
            idempotency_key=key,
        )

    def save(
        self,
        value: Any,
        metadata: dict[str, Any] | None = None,
        agent: str | None = None,
    ) -> Memory:
        return _run_sync(self.asave(value, metadata=metadata, agent=agent))

    def search(
        self,
        query: str,
        limit: int = 5,
        score_threshold: float = 0.0,
    ) -> list[dict[str, Any]]:
        return _run_sync(
            self.asearch(query, limit=limit, score_threshold=score_threshold)
        )

    def reset(
        self,
        *,
        idempotency_key: str | None = None,
    ) -> ForgetResponse:
        return _run_sync(self.areset(idempotency_key=idempotency_key))


class ContextDBOpenAIAgentsHooks:
    """Session and run lifecycle hooks for the OpenAI Agents SDK.

    Wires ``before_turn`` -> ``get_context``, ``before_tool`` -> ``evaluate_action``,
    and ``after_turn`` -> ``remember``, with duck-typed ``RunHooks`` aliases
    (``on_agent_start``, ``on_tool_start``, ``on_agent_end``).
    """

    def __init__(
        self,
        client: CloudClient,
        *,
        user_id: str,
        session_id: str | None = None,
        space: str | None = None,
        max_context_tokens: int = 1024,
        top_k: int = 10,
        fail_open: bool = True,
    ) -> None:
        self.client = client
        self.user_id = user_id
        self.session_id = session_id
        self.space = space
        self.max_context_tokens = max_context_tokens
        self.top_k = top_k
        self.fail_open = fail_open
        self.last_context_pack: ContextPack | None = None
        self.last_system_prompt: str = ""
        self.last_decisions: dict[str, ActionDecision] = {}

    async def before_turn(
        self,
        query: str | None = None,
        *,
        session_id: str | None = None,
        space: str | None = None,
    ) -> ContextPack | None:
        """Load turn-start context continuity bundle via ``get_context``."""
        try:
            pack = await self.client.get_context(
                self.user_id,
                query=query,
                session_id=session_id if session_id is not None else self.session_id,
                top_k=self.top_k,
                max_context_tokens=self.max_context_tokens,
                space=space if space is not None else self.space,
            )
        except Exception:
            if not self.fail_open:
                raise
            _logger.warning(
                "contextdb get_context failed in before_turn; continuing fail-open",
                exc_info=True,
            )
            self.last_context_pack = None
            self.last_system_prompt = ""
            return None
        self.last_context_pack = pack
        self.last_system_prompt = format_context_system_message(pack.context)
        return pack

    async def before_tool(
        self,
        tool_name: str,
        query: str,
        *,
        entity: str | None = None,
        attribute: str | None = None,
        require_slot: bool | None = None,
        top_k: int = 5,
        space: str | None = None,
    ) -> ActionDecision:
        """Evaluate pre-action memory policy before executing a tool."""
        resolved_require_slot = (
            require_slot
            if require_slot is not None
            else (entity is not None and attribute is not None)
        )
        decision = await self.client.evaluate_action(
            self.user_id,
            query,
            top_k=top_k,
            entity=entity,
            attribute=attribute,
            require_slot=resolved_require_slot,
            space=space if space is not None else self.space,
        )
        self.last_decisions[tool_name] = decision
        return decision

    async def after_turn(
        self,
        content: str,
        *,
        source: EpistemicSource = "user_stated",
        confidence: float | None = None,
        action_relevant: bool | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        ttl_seconds: int | None = None,
        space: str | None = None,
    ) -> Memory | None:
        """Persist durable memory from a completed turn via ``remember``."""
        cleaned = content.strip()
        if not cleaned:
            return None
        try:
            return await self.client.remember(
                self.user_id,
                cleaned,
                source=source,
                confidence=confidence,
                action_relevant=action_relevant,
                entity=entity,
                attribute=attribute,
                ttl_seconds=ttl_seconds,
                space=space if space is not None else self.space,
            )
        except Exception:
            if not self.fail_open:
                raise
            _logger.warning(
                "contextdb remember failed in after_turn; continuing fail-open",
                exc_info=True,
            )
            return None

    async def report_tool_execution(
        self,
        tool_name: str,
        status: ReceiptStatus,
        *,
        decision_id: str | None = None,
        idempotency_key: str,
        external_ref: str | None = None,
        error_code: str | None = None,
    ) -> ExecutionReceiptResponse:
        """Report terminal execution receipt for the last gated tool call."""
        resolved_decision_id = decision_id or (
            self.last_decisions[tool_name].decision_id
            if tool_name in self.last_decisions
            else ""
        )
        if not resolved_decision_id:
            raise ValueError(
                f"no recorded decision_id for tool {tool_name!r}; pass decision_id explicitly"
            )
        return await self.client.report_execution(
            self.user_id,
            resolved_decision_id,
            tool_name,
            status,
            idempotency_key=idempotency_key,
            external_ref=external_ref,
            error_code=error_code,
        )

    # Duck-typed OpenAI Agents SDK RunHooks aliases
    async def on_agent_start(
        self,
        context: Any,
        agent: Any,
        *,
        query: str | None = None,
    ) -> ContextPack | None:
        del agent
        resolved_query = query or getattr(context, "query", None)
        return await self.before_turn(query=resolved_query)

    async def on_tool_start(
        self,
        context: Any,
        agent: Any,
        tool: Any,
        *,
        query: str | None = None,
        entity: str | None = None,
        attribute: str | None = None,
    ) -> ActionDecision:
        del context, agent
        tool_name = str(getattr(tool, "name", tool))
        return await self.before_tool(
            tool_name,
            query or f"execute {tool_name}",
            entity=entity,
            attribute=attribute,
        )

    async def on_agent_end(
        self,
        context: Any,
        agent: Any,
        output: Any,
    ) -> Memory | None:
        del context, agent
        if isinstance(output, str) and output.strip():
            return await self.after_turn(output, source="agent_inferred")
        return None


@dataclass(frozen=True)
class VoiceTurnContext:
    """Bounded turn-hydration result for real-time voice pipelines."""

    system_prompt: str
    context: str
    pack: ContextPack | None
    latency_ms: float
    timed_out: bool = False


class VoiceTurnMemory:
    """Low-latency turn memory helper for LiveKit, Pipecat, and Retell pipelines.

    Enforces a strict per-turn hydration budget (``timeout_ms``) so network
    jitter never stalls voice audio playback, while keeping ``gate_action``
    fail-closed before side-effecting tool calls.
    """

    def __init__(
        self,
        client: CloudClient,
        *,
        user_id: str,
        session_id: str | None = None,
        space: str | None = None,
        max_context_tokens: int = 512,
        top_k: int = 6,
        timeout_ms: float = 250.0,
        fail_open: bool = True,
    ) -> None:
        self.client = client
        self.user_id = user_id
        self.session_id = session_id
        self.space = space
        self.max_context_tokens = max_context_tokens
        self.top_k = top_k
        self.timeout_ms = timeout_ms
        self.fail_open = fail_open

    async def hydrate_turn(
        self,
        transcript: str | None = None,
        *,
        session_id: str | None = None,
        space: str | None = None,
        timeout_ms: float | None = None,
    ) -> VoiceTurnContext:
        """Load compact turn context within a latency budget."""
        budget_ms = self.timeout_ms if timeout_ms is None else timeout_ms
        started = time.perf_counter()
        coro = self.client.get_context(
            self.user_id,
            query=transcript,
            session_id=session_id if session_id is not None else self.session_id,
            top_k=self.top_k,
            max_context_tokens=self.max_context_tokens,
            include_working=True,
            include_pending=True,
            space=space if space is not None else self.space,
        )
        try:
            pack = await asyncio.wait_for(coro, timeout=max(0.001, budget_ms / 1000.0))
        except asyncio.TimeoutError:
            elapsed = (time.perf_counter() - started) * 1000.0
            if not self.fail_open:
                raise
            return VoiceTurnContext(
                system_prompt="",
                context="",
                pack=None,
                latency_ms=elapsed,
                timed_out=True,
            )
        except Exception:
            elapsed = (time.perf_counter() - started) * 1000.0
            if not self.fail_open:
                raise
            _logger.warning(
                "contextdb hydrate_turn failed; continuing fail-open",
                exc_info=True,
            )
            return VoiceTurnContext(
                system_prompt="",
                context="",
                pack=None,
                latency_ms=elapsed,
                timed_out=False,
            )
        elapsed = (time.perf_counter() - started) * 1000.0
        return VoiceTurnContext(
            system_prompt=format_context_system_message(pack.context),
            context=pack.context,
            pack=pack,
            latency_ms=elapsed,
            timed_out=False,
        )

    async def gate_action(
        self,
        query: str,
        *,
        entity: str | None = None,
        attribute: str | None = None,
        require_slot: bool | None = None,
        top_k: int = 5,
        space: str | None = None,
    ) -> ActionDecision:
        """Fail-closed action gate before a voice agent executes a tool."""
        resolved_require_slot = (
            require_slot
            if require_slot is not None
            else (entity is not None and attribute is not None)
        )
        return await self.client.evaluate_action(
            self.user_id,
            query,
            top_k=top_k,
            entity=entity,
            attribute=attribute,
            require_slot=resolved_require_slot,
            space=space if space is not None else self.space,
        )

    async def commit_turn(
        self,
        user_transcript: str,
        *,
        assistant_transcript: str | None = None,
        source: EpistemicSource = "user_stated",
        remember: bool = True,
        record_working_note: bool = False,
        session_id: str | None = None,
        space: str | None = None,
        ttl_seconds: int | None = None,
    ) -> Memory | None:
        """Persist a spoken user fact and optionally append a working-memory note."""
        cleaned = user_transcript.strip()
        saved: Memory | None = None
        if remember and cleaned:
            try:
                saved = await self.client.remember(
                    self.user_id,
                    cleaned,
                    source=source,
                    ttl_seconds=ttl_seconds,
                    space=space if space is not None else self.space,
                )
            except Exception:
                if not self.fail_open:
                    raise
                _logger.warning(
                    "contextdb commit_turn remember failed; continuing fail-open",
                    exc_info=True,
                )
        resolved_session = session_id if session_id is not None else self.session_id
        if record_working_note and resolved_session and cleaned:
            note = (
                f"Caller: {cleaned}\nAgent: {assistant_transcript.strip()}"
                if assistant_transcript and assistant_transcript.strip()
                else f"Caller: {cleaned}"
            )
            try:
                await self.client.working_push(
                    self.user_id,
                    resolved_session,
                    note[:2000],
                )
            except Exception:
                if not self.fail_open:
                    raise
                _logger.warning(
                    "contextdb commit_turn working_push failed; continuing fail-open",
                    exc_info=True,
                )
        return saved
