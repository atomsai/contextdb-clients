"""CloudClient — the remote client for the ContextDB Cloud data plane.

Speaks the versioned contract in openapi/v1alpha.yaml. The API key
is a project-wide server credential (`cdb_…`): keep it in your server's
secret store, never in a browser or client-side code.

Hosted alpha. Not production-ready.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

import httpx

from contextdb_cloud_client.types import (
    ActionDecision,
    ApiError,
    ContextPack,
    EntityRelation,
    EpistemicSource,
    EvolutionOperation,
    EvolutionResult,
    ExecutionReceiptResponse,
    ExperienceItem,
    ForgetResponse,
    FormationJob,
    FormationJobSubmission,
    FormationMode,
    FormationResponse,
    Health,
    MemoriesExportResponse,
    MemoriesImportResponse,
    Memory,
    PortableExportFormat,
    PortableImportFormat,
    ReadConsistency,
    Ready,
    RecallResult,
    ReceiptStatus,
    RelationUpsertResult,
    TimelineEvent,
    WorkingClearResult,
    WorkingListResult,
    WorkingPushResult,
    WorkingReplaceResult,
)

_USER_ID = re.compile(r"^[A-Za-z0-9._:@+\-]{1,128}$")
_SOURCE_ID = _USER_ID
_SPACE_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:\-]{8,128}$")
_FORMATION_JOB_ID = re.compile(r"^frm_[a-f0-9]{32}$")
_METADATA_KEY = re.compile(r"^[A-Za-z0-9._:\-]{1,128}$")
_EVOLUTION_OPERATIONS = frozenset(("add", "update", "delete", "noop"))
_EPISTEMIC_SOURCES = frozenset(("user_stated", "agent_inferred", "third_party"))
_FORMATION_MODES = frozenset(("propose", "commit"))
_FORMATION_SPEAKERS = frozenset(("user", "agent", "third_party"))
_PORTABLE_IMPORT_FORMATS = frozenset(
    ("auto", "cmf_v1", "chatgpt", "claude", "mem0", "markdown")
)
_PORTABLE_EXPORT_FORMATS = frozenset(("cmf_v1", "markdown"))


def _validate_opaque(
    value: Any,
    name: str,
    *,
    pattern: re.Pattern[str] | None = None,
    maximum: int | None = None,
    allow_blank: bool = False,
) -> str:
    if not isinstance(value, str) or (not allow_blank and not value.strip()):
        raise ValueError(f"{name} must be a non-empty string")
    if maximum is not None and len(value) > maximum:
        raise ValueError(f"{name} exceeds {maximum} characters")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ValueError(f"{name} has an invalid format")
    return value


def _validate_choice(value: Any, name: str, allowed: frozenset[str]) -> None:
    if not isinstance(value, str) or value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ValueError(f"{name} must be one of: {choices}")


def _validate_integer(
    value: Any,
    name: str,
    *,
    minimum: int,
    maximum: int,
) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < minimum
        or value > maximum
    ):
        raise ValueError(f"{name} must be between {minimum} and {maximum}")


def _validate_formation_input(
    user_id: str,
    turns: list[dict[str, str]],
    *,
    mode: FormationMode,
    source_id: str | None,
    max_memories: int,
) -> None:
    _validate_opaque(user_id, "user_id", pattern=_USER_ID)
    _validate_choice(mode, "mode", _FORMATION_MODES)
    _validate_integer(max_memories, "max_memories", minimum=1, maximum=20)
    if source_id is not None:
        _validate_opaque(source_id, "source_id", pattern=_SOURCE_ID)
    if not isinstance(turns, list) or not 1 <= len(turns) <= 100:
        raise ValueError("turns must contain between 1 and 100 items")
    for index, turn in enumerate(turns):
        if not isinstance(turn, dict) or set(turn) != {"speaker", "content"}:
            raise ValueError(
                f"turns[{index}] must contain exactly speaker and content"
            )
        _validate_choice(
            turn["speaker"],
            f"turns[{index}].speaker",
            _FORMATION_SPEAKERS,
        )
        content = _validate_opaque(
            turn["content"],
            f"turns[{index}].content",
            maximum=2000,
        )
        if len(content) < 1:
            raise ValueError(f"turns[{index}].content must not be empty")


def _validate_evolve_input(
    user_id: str,
    operation: EvolutionOperation,
    *,
    idempotency_key: str,
    content: str | None,
    source: EpistemicSource | None,
    confidence: float | None,
    action_relevant: bool | None,
    entity: str | None,
    attribute: str | None,
    target_memory_id: str | None,
    metadata: dict[str, Any] | None,
    noop_reason: str | None,
) -> None:
    _validate_opaque(user_id, "user_id", pattern=_USER_ID)
    _validate_choice(operation, "operation", _EVOLUTION_OPERATIONS)
    _validate_opaque(
        idempotency_key,
        "idempotency_key",
        pattern=_IDEMPOTENCY_KEY,
    )
    if content is not None:
        _validate_opaque(content, "content", maximum=4000)
    if source is not None:
        _validate_choice(source, "source", _EPISTEMIC_SOURCES)
    if confidence is not None and (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not 0 <= confidence <= 1
    ):
        raise ValueError("confidence must be between 0 and 1")
    if action_relevant is not None and not isinstance(action_relevant, bool):
        raise ValueError("action_relevant must be a boolean")
    if (entity is None) != (attribute is None):
        raise ValueError("entity and attribute must be supplied together")
    if entity is not None:
        _validate_opaque(entity, "entity", maximum=200)
        _validate_opaque(attribute, "attribute", maximum=200)
    if target_memory_id is not None:
        _validate_opaque(
            target_memory_id,
            "target_memory_id",
            maximum=256,
        )
    if noop_reason is not None:
        _validate_opaque(noop_reason, "noop_reason", maximum=256)
    if metadata is not None:
        if (
            not isinstance(metadata, dict)
            or len(metadata) > 50
            or any(
                not isinstance(key, str) or _METADATA_KEY.fullmatch(key) is None
                for key in metadata
            )
        ):
            raise ValueError("metadata exceeds its structured bounds")
        try:
            encoded_metadata = json.dumps(
                metadata,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("metadata must be JSON serializable") from exc
        if len(encoded_metadata) > 16_384:
            raise ValueError("metadata exceeds its structured bounds")

    has_slot = entity is not None and attribute is not None
    if operation in {"add", "update"}:
        if content is None or source is None:
            raise ValueError(f"{operation.upper()} requires content and source")
        if noop_reason is not None:
            raise ValueError("noop_reason is allowed only for NOOP")
        if operation == "add" and target_memory_id is not None:
            raise ValueError("ADD does not accept target_memory_id")
        if operation == "update" and target_memory_id is None and not has_slot:
            raise ValueError(
                "UPDATE requires target_memory_id or entity+attribute"
            )
        return

    if content is not None:
        raise ValueError(f"{operation.upper()} does not accept content")
    if any(
        value is not None
        for value in (source, confidence, action_relevant, metadata)
    ):
        raise ValueError(
            f"{operation.upper()} does not accept write attributes"
        )
    if operation == "delete":
        if target_memory_id is None and not has_slot:
            raise ValueError(
                "DELETE requires target_memory_id or entity+attribute"
            )
        if noop_reason is not None:
            raise ValueError("noop_reason is allowed only for NOOP")
        return
    if noop_reason is None:
        raise ValueError("NOOP requires noop_reason")


class CloudClient:
    """Async client for the alpha data plane. One instance per project key."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key.startswith("cdb_"):
            raise ValueError("api_key must be a project key (cdb_…)")
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
            transport=transport,
        )

    async def __aenter__(self) -> CloudClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"X-Request-ID": request_id} if request_id else {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        resp = await self._http.request(
            method, path, json=json, params=params, headers=headers
        )
        try:
            data = resp.json()
        except ValueError:
            raise ApiError(resp.status_code, "non_json", "non-JSON response") from None
        if not isinstance(data, dict):
            raise ApiError(
                resp.status_code,
                "invalid_response",
                "response body must be a JSON object",
            )
        if not resp.is_success:
            raise ApiError(
                resp.status_code,
                str(data.get("code", "error")),
                str(data.get("message", f"HTTP {resp.status_code}")),
                data.get("request_id"),
            )
        return dict(data)

    async def health(self) -> Health:
        data = await self._call("GET", "/health")
        return Health(
            ok=bool(data["ok"]),
            service=str(data["service"]),
            sdk_pin=data.get("sdk_pin"),
        )

    async def ready(self) -> Ready:
        resp = await self._http.get("/ready")
        data = resp.json()
        return Ready(ready=bool(data["ready"]), checks=dict(data["checks"]))

    async def remember(
        self,
        user_id: str,
        content: str,
        *,
        source: EpistemicSource,
        confidence: float | None = None,
        action_relevant: bool | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: str | None = None,
        space: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> Memory:
        """Store one memory. ``source`` is required provenance."""
        body: dict[str, Any] = {"user_id": user_id, "content": content, "source": source}
        if confidence is not None:
            body["confidence"] = confidence
        if action_relevant is not None:
            body["action_relevant"] = action_relevant
        if entity is not None:
            body["entity"] = entity
        if attribute is not None:
            body["attribute"] = attribute
        if ttl_seconds is not None:
            body["ttl_seconds"] = ttl_seconds
        if expires_at is not None:
            body["expires_at"] = expires_at
        if space is not None:
            body["space"] = _validate_opaque(space, "space", pattern=_SPACE_SLUG)
        data = await self._call(
            "POST",
            "/v1/remember",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return Memory.from_dict(data["memory"], data)

    async def remember_many(
        self,
        user_id: str,
        items: list[dict[str, Any]],
        *,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> list[Memory]:
        """LLM-free batch store. Items without ``source`` take the fast path."""
        data = await self._call(
            "POST",
            "/v1/remember_many",
            json={"user_id": user_id, "items": items},
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return [
            Memory.from_dict(memory, data)
            for memory in data["memories"]
        ]

    async def evolve(
        self,
        user_id: str,
        operation: EvolutionOperation,
        *,
        idempotency_key: str,
        content: str | None = None,
        source: EpistemicSource | None = None,
        confidence: float | None = None,
        action_relevant: bool | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        target_memory_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        noop_reason: str | None = None,
        request_id: str | None = None,
    ) -> EvolutionResult:
        """Apply one explicit, idempotent factual-memory operation."""
        _validate_evolve_input(
            user_id,
            operation,
            idempotency_key=idempotency_key,
            content=content,
            source=source,
            confidence=confidence,
            action_relevant=action_relevant,
            entity=entity,
            attribute=attribute,
            target_memory_id=target_memory_id,
            metadata=metadata,
            noop_reason=noop_reason,
        )
        body: dict[str, Any] = {
            "user_id": user_id,
            "operation": operation,
        }
        optional = {
            "content": content,
            "source": source,
            "confidence": confidence,
            "action_relevant": action_relevant,
            "entity": entity,
            "attribute": attribute,
            "target_memory_id": target_memory_id,
            "metadata": metadata,
            "noop_reason": noop_reason,
        }
        body.update({key: value for key, value in optional.items() if value is not None})
        data = await self._call(
            "POST",
            "/v1/evolve",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return EvolutionResult.from_dict(data)

    async def extract_memories(
        self,
        user_id: str,
        turns: list[dict[str, str]],
        *,
        mode: FormationMode = "propose",
        source_id: str | None = None,
        max_memories: int = 10,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> FormationResponse:
        """Extract sourced memories from a bounded conversation.

        Named provider/timeout/storage failures are returned as
        ``FormationResponse`` even when the HTTP status is non-2xx, so callers
        can route on why formation stopped. Protocol/auth errors still raise
        ``ApiError``.
        """
        _validate_formation_input(
            user_id,
            turns,
            mode=mode,
            source_id=source_id,
            max_memories=max_memories,
        )
        if idempotency_key is not None:
            _validate_opaque(
                idempotency_key,
                "idempotency_key",
                pattern=_IDEMPOTENCY_KEY,
            )
        body: dict[str, Any] = {
            "user_id": user_id,
            "turns": turns,
            "mode": mode,
            "max_memories": max_memories,
        }
        if source_id is not None:
            body["source_id"] = source_id
        headers = {"X-Request-ID": request_id} if request_id else {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        response = await self._http.post(
            "/v1/extract_memories",
            json=body,
            headers=headers,
        )
        try:
            data = response.json()
        except ValueError:
            raise ApiError(
                response.status_code, "non_json", "non-JSON response"
            ) from None
        if not isinstance(data, dict):
            raise ApiError(
                response.status_code,
                "invalid_response",
                "response body must be a JSON object",
            )
        if "run_id" in data and "status" in data:
            return FormationResponse.from_dict(data)
        if not response.is_success:
            raise ApiError(
                response.status_code,
                str(data.get("code", "error")),
                str(data.get("message", f"HTTP {response.status_code}")),
                data.get("request_id"),
            )
        raise ApiError(
            response.status_code,
            "invalid_response",
            "formation response is missing terminal status",
            data.get("request_id"),
        )

    async def submit_formation_job(
        self,
        user_id: str,
        turns: list[dict[str, str]],
        *,
        idempotency_key: str,
        mode: FormationMode = "propose",
        source_id: str | None = None,
        max_memories: int = 10,
        deadline_seconds: float = 25.0,
        request_id: str | None = None,
    ) -> FormationJobSubmission:
        """Durably enqueue bounded structured turns for operated Formation."""
        _validate_formation_input(
            user_id,
            turns,
            mode=mode,
            source_id=source_id,
            max_memories=max_memories,
        )
        _validate_opaque(
            idempotency_key,
            "idempotency_key",
            pattern=_IDEMPOTENCY_KEY,
        )
        if (
            isinstance(deadline_seconds, bool)
            or not isinstance(deadline_seconds, (int, float))
            or not 0 < deadline_seconds <= 300
        ):
            raise ValueError("deadline_seconds must be greater than 0 and at most 300")
        body: dict[str, Any] = {
            "user_id": user_id,
            "turns": turns,
            "mode": mode,
            "max_memories": max_memories,
            "deadline_seconds": deadline_seconds,
        }
        if source_id is not None:
            body["source_id"] = source_id
        data = await self._call(
            "POST",
            "/v1/formation/jobs",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return FormationJobSubmission.from_dict(data)

    async def get_formation_job(
        self,
        job_id: str,
        *,
        request_id: str | None = None,
    ) -> FormationJob:
        """Poll one job; terminal candidates are decrypted only for its project."""
        _validate_opaque(job_id, "job_id", pattern=_FORMATION_JOB_ID)
        data = await self._call(
            "GET",
            f"/v1/formation/jobs/{quote(job_id, safe='')}",
            request_id=request_id,
        )
        return FormationJob.from_dict(data)

    async def recall(
        self,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        entity: str | None = None,
        min_confidence: float | None = None,
        min_memory_version: int | None = None,
        min_primary_wal_lsn: str | None = None,
        read_consistency: ReadConsistency = "default",
        space: str | None = None,
        request_id: str | None = None,
    ) -> RecallResult:
        """Recall memories for grounding, with injection-guarded context."""
        body: dict[str, Any] = {"user_id": user_id, "query": query, "top_k": top_k}
        if entity is not None:
            body["entity"] = entity
        if min_confidence is not None:
            body["min_confidence"] = min_confidence
        if min_memory_version is not None:
            body["min_memory_version"] = min_memory_version
        if min_primary_wal_lsn is not None:
            body["min_primary_wal_lsn"] = min_primary_wal_lsn
        if read_consistency != "default":
            body["read_consistency"] = read_consistency
        if space is not None:
            body["space"] = _validate_opaque(space, "space", pattern=_SPACE_SLUG)
        data = await self._call("POST", "/v1/recall", json=body, request_id=request_id)
        return RecallResult(
            context=str(data["context"]),
            memories=[Memory.from_dict(m) for m in data["memories"]],
        )

    async def recall_for_action(
        self,
        user_id: str,
        query: str,
        *,
        top_k: int = 5,
        space: str | None = None,
        request_id: str | None = None,
    ) -> list[Memory]:
        """Compatibility helper returning trusted memory only.

        Use :meth:`evaluate_action` when the host will report an execution
        receipt.
        """
        body: dict[str, Any] = {"user_id": user_id, "query": query, "top_k": top_k}
        if space is not None:
            body["space"] = _validate_opaque(space, "space", pattern=_SPACE_SLUG)
        data = await self._call(
            "POST",
            "/v1/recall_for_action",
            json=body,
            request_id=request_id,
        )
        return [Memory.from_dict(memory) for memory in data["memories"]]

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
        request_id: str | None = None,
    ) -> ActionDecision:
        """Return the durable action decision and its receipt target."""
        body: dict[str, Any] = {"user_id": user_id, "query": query, "top_k": top_k}
        if entity is not None:
            body["entity"] = entity
        if attribute is not None:
            body["attribute"] = attribute
        if require_slot:
            body["require_slot"] = True
        if space is not None:
            body["space"] = _validate_opaque(space, "space", pattern=_SPACE_SLUG)
        data = await self._call(
            "POST",
            "/v1/recall_for_action",
            json=body,
            request_id=request_id,
        )
        return ActionDecision.from_dict(data)

    async def pending_confirmations(self, user_id: str) -> list[Memory]:
        """Facts waiting on a human yes for this partition."""
        data = await self._call(
            "GET", "/v1/pending_confirmations", params={"user_id": user_id}
        )
        return [Memory.from_dict(m) for m in data["memories"]]

    async def confirm(
        self,
        user_id: str,
        memory_id: str,
        *,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> Memory:
        """Record an explicit user confirmation for a pending memory.

        Closes the ask -> confirm -> act loop: the fact becomes confirmed
        and passes ``recall_for_action``. A memory outside this project's
        partition raises ``ApiError`` with status 404 — indistinguishable
        from a missing one.
        """
        data = await self._call(
            "POST",
            "/v1/confirm",
            json={"user_id": user_id, "memory_id": memory_id},
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return Memory.from_dict(data["memory"], data)

    async def forget(
        self,
        user_id: str,
        *,
        memory_id: str | None = None,
        entity: str | None = None,
        attribute: str | None = None,
        erase_partition: bool = False,
        confirmation: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> ForgetResponse:
        """Delete one memory, one slot, or a verified user partition."""
        if (entity is None) != (attribute is None):
            raise ValueError("entity and attribute must be set together")
        modes = int(memory_id is not None) + int(entity is not None)
        modes += int(erase_partition)
        if modes != 1:
            raise ValueError(
                "choose memory_id, entity+attribute, or erase_partition"
            )
        if erase_partition and (
            confirmation != user_id or idempotency_key is None
        ):
            raise ValueError(
                "partition erasure requires confirmation=user_id and "
                "idempotency_key"
            )
        body: dict[str, Any] = {
            "user_id": user_id,
            "erase_partition": erase_partition,
        }
        if memory_id is not None:
            body["memory_id"] = memory_id
        if entity is not None:
            body["entity"] = entity
            body["attribute"] = attribute
        if confirmation is not None:
            body["confirmation"] = confirmation
        data = await self._call(
            "POST",
            "/v1/forget",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return ForgetResponse.from_dict(data)

    async def report_execution(
        self,
        user_id: str,
        decision_id: str,
        action_name: str,
        status: ReceiptStatus,
        *,
        idempotency_key: str,
        external_ref: str | None = None,
        error_code: str | None = None,
        request_id: str | None = None,
    ) -> ExecutionReceiptResponse:
        """Attach one terminal, host-reported outcome to an action decision."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "decision_id": decision_id,
            "action_name": action_name,
            "status": status,
        }
        if external_ref is not None:
            body["external_ref"] = external_ref
        if error_code is not None:
            body["error_code"] = error_code
        data = await self._call(
            "POST",
            "/v1/receipts",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return ExecutionReceiptResponse.from_dict(data)

    async def get_context(
        self,
        user_id: str,
        *,
        query: str | None = None,
        session_id: str | None = None,
        top_k: int = 10,
        max_context_tokens: int = 1024,
        include_working: bool = True,
        include_pending: bool = True,
        include_experiential: bool = False,
        include_relations: bool = True,
        include_timestamps: bool = True,
        chronological: bool = True,
        as_of: str | None = None,
        entity: str | None = None,
        min_confidence: float | None = None,
        working_max_tokens: int = 4000,
        min_memory_version: int | None = None,
        min_primary_wal_lsn: str | None = None,
        read_consistency: ReadConsistency = "default",
        space: str | None = None,
        request_id: str | None = None,
    ) -> ContextPack:
        """Assemble one turn-start context continuity bundle for a user."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "top_k": top_k,
            "max_context_tokens": max_context_tokens,
            "include_working": include_working,
            "include_pending": include_pending,
            "include_experiential": include_experiential,
            "include_relations": include_relations,
            "include_timestamps": include_timestamps,
            "chronological": chronological,
            "working_max_tokens": working_max_tokens,
        }
        optional = {
            "query": query,
            "session_id": session_id,
            "as_of": as_of,
            "entity": entity,
            "min_confidence": min_confidence,
            "min_memory_version": min_memory_version,
            "min_primary_wal_lsn": min_primary_wal_lsn,
        }
        body.update({k: v for k, v in optional.items() if v is not None})
        if read_consistency != "default":
            body["read_consistency"] = read_consistency
        if space is not None:
            body["space"] = _validate_opaque(space, "space", pattern=_SPACE_SLUG)
        data = await self._call("POST", "/v1/context", json=body, request_id=request_id)
        return ContextPack.from_dict(data)

    async def working_push(
        self,
        user_id: str,
        session_id: str,
        content: str,
        *,
        max_tokens: int = 4000,
        pressure_threshold: float = 0.8,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> WorkingPushResult:
        """Append one token-budgeted working-memory note to a session."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "session_id": session_id,
            "content": content,
            "max_tokens": max_tokens,
            "pressure_threshold": pressure_threshold,
        }
        if metadata is not None:
            body["metadata"] = metadata
        data = await self._call(
            "POST",
            "/v1/working/push",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return WorkingPushResult.from_dict(data)

    async def working_replace(
        self,
        user_id: str,
        session_id: str,
        block_key: str,
        new_text: str,
        *,
        old_text: str | None = None,
        source: EpistemicSource = "user_stated",
        create_if_missing: bool = True,
        max_tokens: int = 4000,
        pressure_threshold: float = 0.8,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> WorkingReplaceResult:
        """Create or perform an audited in-place edit on a pinned working block."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "session_id": session_id,
            "block_key": block_key,
            "new_text": new_text,
            "source": source,
            "create_if_missing": create_if_missing,
            "max_tokens": max_tokens,
            "pressure_threshold": pressure_threshold,
        }
        if old_text is not None:
            body["old_text"] = old_text
        if metadata is not None:
            body["metadata"] = metadata
        data = await self._call(
            "POST",
            "/v1/working/replace",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return WorkingReplaceResult.from_dict(data)

    async def working_list(
        self,
        user_id: str,
        session_id: str,
        *,
        max_context_tokens: int = 4000,
        max_tokens: int = 4000,
        pressure_threshold: float = 0.8,
        request_id: str | None = None,
    ) -> WorkingListResult:
        """List active session working-memory notes and rendered window."""
        data = await self._call(
            "POST",
            "/v1/working/list",
            json={
                "user_id": user_id,
                "session_id": session_id,
                "max_context_tokens": max_context_tokens,
                "max_tokens": max_tokens,
                "pressure_threshold": pressure_threshold,
            },
            request_id=request_id,
        )
        return WorkingListResult.from_dict(data)

    async def working_clear(
        self,
        user_id: str,
        session_id: str,
        *,
        include_pinned: bool = True,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> WorkingClearResult:
        """Clear one session's working memory for this user."""
        data = await self._call(
            "POST",
            "/v1/working/clear",
            json={
                "user_id": user_id,
                "session_id": session_id,
                "include_pinned": include_pinned,
            },
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return WorkingClearResult.from_dict(data)

    async def upsert_relation(
        self,
        user_id: str,
        subject_entity: str,
        relation: str,
        object_entity: str,
        *,
        source: EpistemicSource = "user_stated",
        confidence: float | None = None,
        supersede_relations: Sequence[str] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> RelationUpsertResult:
        """Store a sourced 1-hop entity relation, optionally superseding prior edges."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "subject_entity": subject_entity,
            "relation": relation,
            "object_entity": object_entity,
            "source": source,
        }
        if confidence is not None:
            body["confidence"] = confidence
        if supersede_relations:
            body["supersede_relations"] = list(supersede_relations)
        if metadata is not None:
            body["metadata"] = metadata
        data = await self._call(
            "POST",
            "/v1/relations",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return RelationUpsertResult.from_dict(data)

    async def list_relations(
        self,
        user_id: str,
        *,
        entity: str | None = None,
        relation: str | None = None,
        as_of: str | None = None,
        limit: int = 50,
        request_id: str | None = None,
    ) -> list[EntityRelation]:
        """List active 1-hop entity relations for this user partition."""
        body: dict[str, Any] = {"user_id": user_id, "limit": limit}
        if entity is not None:
            body["entity"] = entity
        if relation is not None:
            body["relation"] = relation
        if as_of is not None:
            body["as_of"] = as_of
        data = await self._call(
            "POST",
            "/v1/relations/list",
            json=body,
            request_id=request_id,
        )
        return [EntityRelation.from_dict(item) for item in data["relations"]]

    async def record_trajectory(
        self,
        user_id: str,
        action: str,
        outcome: str,
        *,
        success: bool | None = None,
        session_id: str | None = None,
        context: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> ExperienceItem:
        """Record an agent action and outcome trajectory."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "action": action,
            "outcome": outcome,
        }
        if success is not None:
            body["success"] = success
        if session_id is not None:
            body["session_id"] = session_id
        if context is not None:
            body["context"] = context
        data = await self._call(
            "POST",
            "/v1/experience/trajectory",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return ExperienceItem.from_dict(data["experience"], data)

    async def record_reflection(
        self,
        user_id: str,
        trajectory_id: str,
        insight: str,
        *,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> ExperienceItem:
        """Attach a post-hoc reflection to an existing trajectory."""
        body: dict[str, Any] = {
            "user_id": user_id,
            "trajectory_id": trajectory_id,
            "insight": insight,
        }
        if metadata is not None:
            body["metadata"] = metadata
        data = await self._call(
            "POST",
            "/v1/experience/reflection",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return ExperienceItem.from_dict(data["experience"], data)

    async def recall_experience(
        self,
        user_id: str,
        *,
        query: str | None = None,
        top_k: int = 5,
        kind: str | None = None,
        request_id: str | None = None,
    ) -> list[ExperienceItem]:
        """Recall similar or recent trajectories and reflections."""
        body: dict[str, Any] = {"user_id": user_id, "top_k": top_k}
        if query is not None:
            body["query"] = query
        if kind is not None:
            body["kind"] = kind
        data = await self._call(
            "POST",
            "/v1/experience/recall",
            json=body,
            request_id=request_id,
        )
        return [ExperienceItem.from_dict(item) for item in data["experiences"]]

    async def list_memories(
        self,
        user_id: str,
        *,
        entity: str | None = None,
        attribute: str | None = None,
        as_of: str | None = None,
        limit: int = 50,
        request_id: str | None = None,
    ) -> list[Memory]:
        """List active factual memories for a user partition."""
        body: dict[str, Any] = {"user_id": user_id, "limit": limit}
        if entity is not None:
            body["entity"] = entity
        if attribute is not None:
            body["attribute"] = attribute
        if as_of is not None:
            body["as_of"] = as_of
        data = await self._call(
            "POST",
            "/v1/memories/list",
            json=body,
            request_id=request_id,
        )
        return [Memory.from_dict(m) for m in data["memories"]]

    async def timeline(
        self,
        user_id: str,
        *,
        entity: str | None = None,
        start: str | None = None,
        end: str | None = None,
        memory_types: list[str] | None = None,
        limit: int = 50,
        request_id: str | None = None,
    ) -> list[TimelineEvent]:
        """Return a chronological customer timeline across memory types."""
        body: dict[str, Any] = {"user_id": user_id, "limit": limit}
        if entity is not None:
            body["entity"] = entity
        if start is not None:
            body["start"] = start
        if end is not None:
            body["end"] = end
        if memory_types is not None:
            body["memory_types"] = memory_types
        data = await self._call(
            "POST",
            "/v1/timeline",
            json=body,
            request_id=request_id,
        )
        return [TimelineEvent.from_dict(event) for event in data["events"]]

    async def import_memories(
        self,
        user_id: str,
        payload: str | dict[str, Any] | list[Any],
        *,
        format: PortableImportFormat = "auto",
        default_source: EpistemicSource = "user_stated",
        ttl_seconds: int | None = None,
        dry_run: bool = False,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> MemoriesImportResponse:
        """Import portable memories (cmf/v1, ChatGPT, Claude, Mem0, or Markdown)."""
        _validate_opaque(user_id, "user_id", pattern=_USER_ID)
        _validate_choice(format, "format", _PORTABLE_IMPORT_FORMATS)
        _validate_choice(default_source, "default_source", _EPISTEMIC_SOURCES)
        if ttl_seconds is not None:
            _validate_integer(ttl_seconds, "ttl_seconds", minimum=60, maximum=315_360_000)
        body: dict[str, Any] = {
            "user_id": user_id,
            "format": format,
            "payload": payload,
            "default_source": default_source,
            "dry_run": bool(dry_run),
        }
        if ttl_seconds is not None:
            body["ttl_seconds"] = ttl_seconds
        data = await self._call(
            "POST",
            "/v1/memories/import",
            json=body,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return MemoriesImportResponse.from_dict(data)

    async def export_memories(
        self,
        user_id: str,
        *,
        format: PortableExportFormat = "cmf_v1",
        include_working: bool = True,
        include_archived: bool = False,
        request_id: str | None = None,
    ) -> MemoriesExportResponse:
        """Export a scoped user memory partition as cmf/v1 JSONL or Markdown."""
        _validate_opaque(user_id, "user_id", pattern=_USER_ID)
        _validate_choice(format, "format", _PORTABLE_EXPORT_FORMATS)
        body: dict[str, Any] = {
            "user_id": user_id,
            "format": format,
            "include_working": bool(include_working),
            "include_archived": bool(include_archived),
        }
        data = await self._call(
            "POST",
            "/v1/memories/export",
            json=body,
            request_id=request_id,
        )
        return MemoriesExportResponse.from_dict(data)


ContextDBCloudClient = CloudClient
