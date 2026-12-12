"""Typed contracts for the data-plane API, mirroring openapi/v1alpha.yaml.

Keep these in sync with the contract in the same PR that changes either.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, cast

EpistemicSource = Literal["user_stated", "agent_inferred", "third_party"]
PortableImportFormat = Literal[
    "auto", "cmf_v1", "chatgpt", "claude", "mem0", "markdown"
]
PortableDetectedFormat = Literal[
    "cmf_v1", "chatgpt", "claude", "mem0", "markdown"
]
PortableExportFormat = Literal["cmf_v1", "markdown"]
EvolutionOperation = Literal["add", "update", "delete", "noop"]
EvolutionOutcome = Literal["added", "updated", "deleted", "noop", "contested"]
FormationMode = Literal["propose", "commit"]
ActionOutcome = Literal["act", "ask", "abstain"]
ReceiptStatus = Literal["succeeded", "failed", "skipped"]
PolicyAlignment = Literal["aligned", "violated"]
ForgetMode = Literal["memory", "slot", "partition"]
ReadConsistency = Literal["default", "primary", "replica_fallback"]
FormationStatus = Literal[
    "completed",
    "no_memories",
    "provider_unavailable",
    "provider_error",
    "invalid_output",
    "timed_out",
    "budget_exhausted",
    "storage_error",
    "internal_error",
    "interrupted",
]
FormationJobStatus = Literal[
    "queued",
    "running",
    "retry_wait",
    "succeeded",
    "failed",
]
FormationTerminalReason = Literal[
    "completed",
    "no_memories",
    "input_rejected",
    "pii_rejected",
    "scope_rejected",
    "result_rejected",
    "provider_unavailable",
    "provider_error",
    "deadline_exceeded",
    "max_attempts",
    "worker_lost",
    "commit_rejected",
    "storage_error",
    "internal_error",
    "configuration_changed",
]
FormationAttemptStatus = Literal[
    "running",
    "succeeded",
    "retry",
    "failed",
    "worker_lost",
    "deadline_exceeded",
]

_EPISTEMIC_SOURCES = frozenset(("user_stated", "agent_inferred", "third_party"))
_EVOLUTION_OPERATIONS = frozenset(("add", "update", "delete", "noop"))
_EVOLUTION_OUTCOMES = frozenset(
    ("added", "updated", "deleted", "noop", "contested")
)
_FORMATION_MODES = frozenset(("propose", "commit"))
_FORMATION_STATUSES = frozenset(
    (
        "completed",
        "no_memories",
        "provider_unavailable",
        "provider_error",
        "invalid_output",
        "timed_out",
        "budget_exhausted",
        "storage_error",
        "internal_error",
        "interrupted",
    )
)
_FORMATION_JOB_STATUSES = frozenset(
    ("queued", "running", "retry_wait", "succeeded", "failed")
)
_FORMATION_TERMINAL_REASONS = frozenset(
    (
        "completed",
        "no_memories",
        "input_rejected",
        "pii_rejected",
        "scope_rejected",
        "result_rejected",
        "provider_unavailable",
        "provider_error",
        "deadline_exceeded",
        "max_attempts",
        "worker_lost",
        "commit_rejected",
        "storage_error",
        "internal_error",
        "configuration_changed",
    )
)
_FORMATION_ATTEMPT_STATUSES = frozenset(
    ("running", "succeeded", "retry", "failed", "worker_lost", "deadline_exceeded")
)
_FORMATION_OPERATION_COUNT_KEYS = frozenset(
    ("added", "updated", "deleted", "noop")
)
_CANDIDATE_KEY = re.compile(r"^fmc_[a-f0-9]{40}$")
_OPERATION_RESULT_KEY = re.compile(
    r"^(?:fmc_[a-f0-9]{40}|legacy_v1_[0-9]+)$"
)
_FORMATION_JOB_ID = re.compile(r"^frm_[a-f0-9]{32}$")
_PRIMARY_WAL_LSN = re.compile(r"^[0-9A-F]+/[0-9A-F]+$")
_FORMATION_PRIMARY_WAL_LSN = re.compile(r"^[0-9A-Fa-f]+/[0-9A-Fa-f]+$")


def _required_string(
    value: Any,
    name: str,
    *,
    max_length: int | None = None,
    pattern: re.Pattern[str] | None = None,
) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    if max_length is not None and len(value) > max_length:
        raise ValueError(f"{name} exceeds {max_length} characters")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ValueError(f"{name} has an invalid format")
    return value


def _optional_string(
    value: Any,
    name: str,
    *,
    max_length: int | None = None,
    pattern: re.Pattern[str] | None = None,
    allow_empty: bool = False,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or (not allow_empty and not value):
        raise ValueError(f"{name} must be a string or null")
    if max_length is not None and len(value) > max_length:
        raise ValueError(f"{name} exceeds {max_length} characters")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ValueError(f"{name} has an invalid format")
    return value


def _enum_string(value: Any, name: str, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ValueError(f"{name} must be one of: {choices}")
    return value


def _bounded_integer(
    value: Any,
    name: str,
    *,
    minimum: int = 0,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{name} is outside its allowed bounds")
    return value


def _bounded_number(
    value: Any,
    name: str,
    *,
    minimum: float,
    maximum: float,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    parsed = float(value)
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{name} is outside its allowed bounds")
    return parsed


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a boolean")
    return value


def _string_list(
    value: Any,
    name: str,
    *,
    max_items: int,
    item_max_length: int = 256,
) -> list[str]:
    if not isinstance(value, list) or len(value) > max_items:
        raise ValueError(f"{name} must be an array with at most {max_items} items")
    return [
        _required_string(item, f"{name}[{index}]", max_length=item_max_length)
        for index, item in enumerate(value)
    ]


def _object_list(
    value: Any,
    name: str,
    *,
    max_items: int | None = None,
) -> list[dict[str, Any]]:
    if (
        not isinstance(value, list)
        or (max_items is not None and len(value) > max_items)
        or any(not isinstance(item, dict) for item in value)
    ):
        suffix = (
            ""
            if max_items is None
            else f" with at most {max_items} items"
        )
        raise ValueError(f"{name} must be an array of objects{suffix}")
    return value


def _operation_counts(value: Any, name: str) -> dict[str, int]:
    if not isinstance(value, dict) or set(value) != _FORMATION_OPERATION_COUNT_KEYS:
        raise ValueError(
            f"{name} must contain exactly added, updated, deleted, and noop"
        )
    return {
        key: _bounded_integer(value[key], f"{name}.{key}", maximum=20)
        for key in ("added", "updated", "deleted", "noop")
    }


def _nullable_memory_version(value: Any, name: str) -> int | None:
    if value is None:
        return None
    return _bounded_integer(value, name)


def _nullable_wal_lsn(
    value: Any,
    name: str,
    *,
    pattern: re.Pattern[str] = _PRIMARY_WAL_LSN,
) -> str | None:
    return _optional_string(value, name, pattern=pattern)


class ApiError(Exception):
    """A data-plane error response: machine code, human message, request id."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        request_id: str | None = None,
    ) -> None:
        self.status = status
        self.code = code
        self.request_id = request_id
        super().__init__(f"[{status}] {code}: {message}")


@dataclass(frozen=True)
class ConsistencyToken:
    memory_version: int
    primary_wal_lsn: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ConsistencyToken:
        return cls(
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class Memory:
    id: str
    content: str
    user_id: str | None
    epistemic_source: str
    confidence: float
    corroboration_count: int
    action_relevant: bool
    requires_confirmation: bool
    confirmed: bool
    independent_corroboration: int
    injection_suspect: bool
    entity_key: str | None
    attribute_key: str | None
    valid_until: str | None
    superseded_by: str | None
    memory_version: int | None = None
    primary_wal_lsn: str | None = None
    expires_at: str | None = None

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        consistency: dict[str, Any] | None = None,
    ) -> Memory:
        token = consistency or {}
        return cls(
            id=str(data["id"]),
            content=str(data["content"]),
            user_id=data.get("user_id"),
            epistemic_source=str(data["epistemic_source"]),
            confidence=float(data["confidence"]),
            corroboration_count=int(data["corroboration_count"]),
            action_relevant=bool(data["action_relevant"]),
            requires_confirmation=bool(data["requires_confirmation"]),
            confirmed=bool(data["confirmed"]),
            independent_corroboration=int(data["independent_corroboration"]),
            injection_suspect=bool(data["injection_suspect"]),
            entity_key=data.get("entity_key"),
            attribute_key=data.get("attribute_key"),
            valid_until=data.get("valid_until"),
            superseded_by=data.get("superseded_by"),
            memory_version=(
                int(token["memory_version"])
                if token.get("memory_version") is not None
                else None
            ),
            primary_wal_lsn=token.get("primary_wal_lsn"),
            expires_at=data.get("expires_at") or token.get("expires_at"),
        )


@dataclass(frozen=True)
class EvolutionResult:
    requested_operation: EvolutionOperation
    applied_operation: EvolutionOperation
    outcome: EvolutionOutcome
    memory: Memory | None
    previous_memory_ids: list[str]
    deleted_memory_ids: list[str]
    noop_reason: str | None
    memory_version: int
    primary_wal_lsn: str | None
    request_id: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvolutionResult:
        raw_memory = data["memory"]
        if raw_memory is not None and not isinstance(raw_memory, dict):
            raise ValueError("memory must be an object or null")
        return cls(
            requested_operation=cast(
                EvolutionOperation,
                _enum_string(
                    data["requested_operation"],
                    "requested_operation",
                    _EVOLUTION_OPERATIONS,
                ),
            ),
            applied_operation=cast(
                EvolutionOperation,
                _enum_string(
                    data["applied_operation"],
                    "applied_operation",
                    _EVOLUTION_OPERATIONS,
                ),
            ),
            outcome=cast(
                EvolutionOutcome,
                _enum_string(data["outcome"], "outcome", _EVOLUTION_OUTCOMES),
            ),
            memory=(
                Memory.from_dict(raw_memory, data)
                if isinstance(raw_memory, dict)
                else None
            ),
            previous_memory_ids=_string_list(
                data["previous_memory_ids"],
                "previous_memory_ids",
                max_items=100,
            ),
            deleted_memory_ids=_string_list(
                data["deleted_memory_ids"],
                "deleted_memory_ids",
                max_items=100,
            ),
            noop_reason=_optional_string(
                data["noop_reason"],
                "noop_reason",
                max_length=256,
            ),
            memory_version=_bounded_integer(
                data["memory_version"],
                "memory_version",
            ),
            primary_wal_lsn=_nullable_wal_lsn(
                data["primary_wal_lsn"],
                "primary_wal_lsn",
            ),
            request_id=_required_string(data["request_id"], "request_id"),
        )


@dataclass(frozen=True)
class RecallResult:
    context: str
    memories: list[Memory]


@dataclass(frozen=True)
class ActionDecision:
    decision_id: str
    outcome: ActionOutcome
    memories: list[Memory]
    pending_confirmation_ids: list[str]
    slot_scoped: bool | None = None
    warning: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionDecision:
        raw_scoped = data.get("slot_scoped")
        return cls(
            decision_id=str(data["decision_id"]),
            outcome=data["outcome"],
            memories=[Memory.from_dict(memory) for memory in data["memories"]],
            pending_confirmation_ids=[
                str(memory_id)
                for memory_id in data["pending_confirmation_ids"]
            ],
            slot_scoped=bool(raw_scoped) if raw_scoped is not None else None,
            warning=str(data["warning"]) if data.get("warning") is not None else None,
        )


@dataclass(frozen=True)
class ExecutionReceipt:
    id: str
    decision_id: str
    action_name: str
    status: ReceiptStatus
    policy_alignment: PolicyAlignment
    external_ref: str | None
    error_code: str | None
    request_id: str
    created_at: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExecutionReceipt:
        return cls(
            id=str(data["id"]),
            decision_id=str(data["decision_id"]),
            action_name=str(data["action_name"]),
            status=data["status"],
            policy_alignment=data["policy_alignment"],
            external_ref=data.get("external_ref"),
            error_code=data.get("error_code"),
            request_id=str(data["request_id"]),
            created_at=str(data["created_at"]),
        )


@dataclass(frozen=True)
class ExecutionReceiptResponse:
    decision_id: str
    outcome: ActionOutcome
    receipt: ExecutionReceipt

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> ExecutionReceiptResponse:
        return cls(
            decision_id=str(data["decision_id"]),
            outcome=data["outcome"],
            receipt=ExecutionReceipt.from_dict(data["receipt"]),
        )


@dataclass(frozen=True)
class ForgetResponse:
    mode: ForgetMode
    deleted: int
    verified: bool | None
    request_id: str
    memory_version: int
    primary_wal_lsn: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ForgetResponse:
        return cls(
            mode=data["mode"],
            deleted=int(data["deleted"]),
            verified=data.get("verified"),
            request_id=str(data["request_id"]),
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class Health:
    ok: bool
    service: str
    sdk_pin: str | None


@dataclass(frozen=True)
class Ready:
    ready: bool
    checks: dict[str, bool]


@dataclass(frozen=True)
class FormationCandidate:
    content: str | None
    quote: str | None
    turn_indexes: list[int]
    source: EpistemicSource
    confidence: float
    action_relevant: bool
    entity: str | None
    attribute: str | None
    operation: EvolutionOperation = "add"
    target_memory_id: str | None = None
    noop_reason: str | None = None
    candidate_key: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationCandidate:
        operation = data.get("operation", "add")
        raw_indexes = data["turn_indexes"]
        if not isinstance(raw_indexes, list):
            raise ValueError("turn_indexes must be an array")
        candidate_key = data.get("candidate_key")
        return cls(
            content=_optional_string(
                data["content"],
                "content",
                allow_empty=True,
            ),
            quote=_optional_string(
                data["quote"],
                "quote",
                allow_empty=True,
            ),
            turn_indexes=[
                _bounded_integer(index, f"turn_indexes[{position}]")
                for position, index in enumerate(raw_indexes)
            ],
            source=cast(
                EpistemicSource,
                _enum_string(data["source"], "source", _EPISTEMIC_SOURCES),
            ),
            confidence=_bounded_number(
                data["confidence"],
                "confidence",
                minimum=0,
                maximum=1,
            ),
            action_relevant=_boolean(
                data["action_relevant"],
                "action_relevant",
            ),
            entity=_optional_string(
                data["entity"],
                "entity",
                allow_empty=True,
            ),
            attribute=_optional_string(
                data["attribute"],
                "attribute",
                allow_empty=True,
            ),
            operation=cast(
                EvolutionOperation,
                _enum_string(operation, "operation", _EVOLUTION_OPERATIONS),
            ),
            target_memory_id=_optional_string(
                data.get("target_memory_id"),
                "target_memory_id",
                max_length=256,
            ),
            noop_reason=_optional_string(
                data.get("noop_reason"),
                "noop_reason",
                max_length=64,
                allow_empty=True,
            ),
            candidate_key=(
                _required_string(
                    candidate_key,
                    "candidate_key",
                    pattern=_CANDIDATE_KEY,
                )
                if "candidate_key" in data
                else None
            ),
        )


@dataclass(frozen=True)
class FormationOperationResult:
    candidate_key: str
    requested_operation: EvolutionOperation
    applied_operation: EvolutionOperation
    outcome: EvolutionOutcome
    memory_id: str | None
    previous_memory_ids: list[str]
    deleted_memory_ids: list[str]
    target_memory_id: str | None
    noop_reason: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationOperationResult:
        return cls(
            candidate_key=_required_string(
                data["candidate_key"],
                "candidate_key",
                pattern=_OPERATION_RESULT_KEY,
            ),
            requested_operation=cast(
                EvolutionOperation,
                _enum_string(
                    data["requested_operation"],
                    "requested_operation",
                    _EVOLUTION_OPERATIONS,
                ),
            ),
            applied_operation=cast(
                EvolutionOperation,
                _enum_string(
                    data["applied_operation"],
                    "applied_operation",
                    _EVOLUTION_OPERATIONS,
                ),
            ),
            outcome=cast(
                EvolutionOutcome,
                _enum_string(data["outcome"], "outcome", _EVOLUTION_OUTCOMES),
            ),
            memory_id=_optional_string(
                data["memory_id"],
                "memory_id",
                max_length=256,
            ),
            previous_memory_ids=_string_list(
                data["previous_memory_ids"],
                "previous_memory_ids",
                max_items=100,
            ),
            deleted_memory_ids=_string_list(
                data["deleted_memory_ids"],
                "deleted_memory_ids",
                max_items=100,
            ),
            target_memory_id=_optional_string(
                data["target_memory_id"],
                "target_memory_id",
                max_length=256,
            ),
            noop_reason=_optional_string(
                data["noop_reason"],
                "noop_reason",
                max_length=256,
                allow_empty=True,
            ),
        )


@dataclass(frozen=True)
class FormationResponse:
    run_id: str
    status: FormationStatus
    mode: FormationMode
    attempts: int
    candidates: list[FormationCandidate]
    memories: list[Memory]
    error_code: str | None
    request_id: str
    memory_ids: list[str] = field(default_factory=list)
    operation_results: list[FormationOperationResult] = field(default_factory=list)
    operation_counts: dict[str, int] = field(default_factory=dict)
    memory_version: int | None = None
    primary_wal_lsn: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationResponse:
        envelope_fields = {
            "memory_ids",
            "operation_results",
            "operation_counts",
            "memory_version",
            "primary_wal_lsn",
        }
        present_envelope_fields = envelope_fields.intersection(data)
        if present_envelope_fields and present_envelope_fields != envelope_fields:
            missing = ", ".join(sorted(envelope_fields - present_envelope_fields))
            raise ValueError(
                f"formation evolution envelope is incomplete; missing {missing}"
            )
        has_evolution_envelope = present_envelope_fields == envelope_fields
        return cls(
            run_id=_required_string(data["run_id"], "run_id"),
            status=cast(
                FormationStatus,
                _enum_string(data["status"], "status", _FORMATION_STATUSES),
            ),
            mode=cast(
                FormationMode,
                _enum_string(data["mode"], "mode", _FORMATION_MODES),
            ),
            attempts=_bounded_integer(data["attempts"], "attempts", maximum=3),
            candidates=[
                FormationCandidate.from_dict(candidate)
                for candidate in _object_list(
                    data["candidates"],
                    "candidates",
                )
            ],
            memories=[
                Memory.from_dict(memory)
                for memory in _object_list(data["memories"], "memories")
            ],
            error_code=data.get("error_code"),
            request_id=_required_string(data["request_id"], "request_id"),
            memory_ids=(
                _string_list(data["memory_ids"], "memory_ids", max_items=20)
                if has_evolution_envelope
                else []
            ),
            operation_results=(
                [
                    FormationOperationResult.from_dict(operation_result)
                    for operation_result in _object_list(
                        data["operation_results"],
                        "operation_results",
                        max_items=20,
                    )
                ]
                if has_evolution_envelope
                else []
            ),
            operation_counts=(
                _operation_counts(data["operation_counts"], "operation_counts")
                if has_evolution_envelope
                else {}
            ),
            memory_version=(
                _nullable_memory_version(
                    data["memory_version"],
                    "memory_version",
                )
                if has_evolution_envelope
                else None
            ),
            primary_wal_lsn=(
                _nullable_wal_lsn(
                    data["primary_wal_lsn"],
                    "primary_wal_lsn",
                    pattern=_FORMATION_PRIMARY_WAL_LSN,
                )
                if has_evolution_envelope
                else None
            ),
        )


@dataclass(frozen=True)
class FormationJobSubmission:
    job_id: str
    status: FormationJobStatus
    request_id: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationJobSubmission:
        return cls(
            job_id=_required_string(
                data["job_id"],
                "job_id",
                pattern=_FORMATION_JOB_ID,
            ),
            status=cast(
                FormationJobStatus,
                _enum_string(
                    data["status"],
                    "status",
                    _FORMATION_JOB_STATUSES,
                ),
            ),
            request_id=_required_string(data["request_id"], "request_id"),
        )


@dataclass(frozen=True)
class FormationCandidateReview:
    content: str | None
    quote: str | None
    turn_indexes: list[int]
    source: EpistemicSource | None
    confidence: float | None
    action_relevant: bool | None
    entity: str | None
    attribute: str | None
    accepted: bool
    candidate_index: int | None
    rejection_reason: str | None
    operation: EvolutionOperation | None = None
    target_memory_id: str | None = None
    noop_reason: str | None = None
    candidate_key: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationCandidateReview:
        raw_indexes = data["turn_indexes"]
        if not isinstance(raw_indexes, list):
            raise ValueError("turn_indexes must be an array")
        raw_source = data["source"]
        raw_confidence = data["confidence"]
        raw_action_relevant = data["action_relevant"]
        raw_operation = data.get("operation")
        if "operation" not in data and raw_source is not None:
            # Pre-evolution v1 candidates were implicitly ADD. Do not infer an
            # operation for rejected candidates that never parsed a source.
            raw_operation = "add"
        return cls(
            content=_optional_string(
                data["content"],
                "content",
                allow_empty=True,
            ),
            quote=_optional_string(
                data["quote"],
                "quote",
                allow_empty=True,
            ),
            turn_indexes=[
                _bounded_integer(index, f"turn_indexes[{position}]")
                for position, index in enumerate(raw_indexes)
            ],
            source=(
                cast(
                    EpistemicSource,
                    _enum_string(raw_source, "source", _EPISTEMIC_SOURCES),
                )
                if raw_source is not None
                else None
            ),
            confidence=(
                _bounded_number(
                    raw_confidence,
                    "confidence",
                    minimum=0,
                    maximum=1,
                )
                if raw_confidence is not None
                else None
            ),
            action_relevant=(
                _boolean(raw_action_relevant, "action_relevant")
                if raw_action_relevant is not None
                else None
            ),
            entity=_optional_string(
                data["entity"],
                "entity",
                allow_empty=True,
            ),
            attribute=_optional_string(
                data["attribute"],
                "attribute",
                allow_empty=True,
            ),
            accepted=_boolean(data["accepted"], "accepted"),
            candidate_index=(
                _bounded_integer(
                    data["candidate_index"],
                    "candidate_index",
                    minimum=-1,
                )
                if data.get("candidate_index") is not None
                else None
            ),
            rejection_reason=_optional_string(
                data["rejection_reason"],
                "rejection_reason",
                allow_empty=True,
            ),
            operation=(
                cast(
                    EvolutionOperation,
                    _enum_string(
                        raw_operation,
                        "operation",
                        _EVOLUTION_OPERATIONS,
                    ),
                )
                if raw_operation is not None
                else None
            ),
            target_memory_id=_optional_string(
                data.get("target_memory_id"),
                "target_memory_id",
                max_length=256,
            ),
            noop_reason=_optional_string(
                data.get("noop_reason"),
                "noop_reason",
                max_length=64,
                allow_empty=True,
            ),
            candidate_key=(
                _optional_string(
                    data.get("candidate_key"),
                    "candidate_key",
                    pattern=_CANDIDATE_KEY,
                )
                if "candidate_key" in data
                else None
            ),
        )


@dataclass(frozen=True)
class FormationJobAttempt:
    attempt: int
    status: FormationAttemptStatus
    provider_called: bool
    provider: str
    model: str
    latency_ms: int
    accepted_count: int
    rejected_count: int
    provider_cost_usd: float | None
    error_code: str | None
    failure_reason: str | None
    started_at: str
    finished_at: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationJobAttempt:
        return cls(
            attempt=_bounded_integer(
                data["attempt"],
                "attempt",
                minimum=1,
                maximum=4,
            ),
            status=cast(
                FormationAttemptStatus,
                _enum_string(
                    data["status"],
                    "status",
                    _FORMATION_ATTEMPT_STATUSES,
                ),
            ),
            provider_called=_boolean(data["provider_called"], "provider_called"),
            provider=str(data["provider"]),
            model=str(data["model"]),
            latency_ms=_bounded_integer(data["latency_ms"], "latency_ms"),
            accepted_count=_bounded_integer(
                data["accepted_count"],
                "accepted_count",
                maximum=20,
            ),
            rejected_count=_bounded_integer(
                data["rejected_count"],
                "rejected_count",
                maximum=40,
            ),
            provider_cost_usd=(
                float(data["provider_cost_usd"])
                if data.get("provider_cost_usd") is not None
                else None
            ),
            error_code=data.get("error_code"),
            failure_reason=data.get("failure_reason"),
            started_at=str(data["started_at"]),
            finished_at=data.get("finished_at"),
        )


@dataclass(frozen=True)
class FormationJobResult:
    mode: FormationMode
    terminal_reason: FormationTerminalReason
    candidates: list[FormationCandidateReview]
    memory_ids: list[str]
    memory_version: int | None
    primary_wal_lsn: str | None
    accepted_count: int
    rejected_count: int
    provider: str
    model: str
    turns: int
    provider_attempts: int
    provider_latency_ms: int
    provider_cost_usd: float | None
    error_code: str | None
    operation_results: list[FormationOperationResult] = field(default_factory=list)
    operation_counts: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationJobResult:
        result_fields = {"operation_results", "operation_counts"}
        present_result_fields = result_fields.intersection(data)
        if present_result_fields and present_result_fields != result_fields:
            missing = ", ".join(sorted(result_fields - present_result_fields))
            raise ValueError(
                f"formation operation result is incomplete; missing {missing}"
            )
        has_operation_results = present_result_fields == result_fields
        return cls(
            mode=cast(
                FormationMode,
                _enum_string(data["mode"], "mode", _FORMATION_MODES),
            ),
            terminal_reason=cast(
                FormationTerminalReason,
                _enum_string(
                    data["terminal_reason"],
                    "terminal_reason",
                    _FORMATION_TERMINAL_REASONS,
                ),
            ),
            candidates=[
                FormationCandidateReview.from_dict(candidate)
                for candidate in _object_list(
                    data["candidates"],
                    "candidates",
                    max_items=60,
                )
            ],
            memory_ids=_string_list(
                data["memory_ids"],
                "memory_ids",
                max_items=20,
            ),
            memory_version=_nullable_memory_version(
                data["memory_version"],
                "memory_version",
            ),
            primary_wal_lsn=_nullable_wal_lsn(
                data["primary_wal_lsn"],
                "primary_wal_lsn",
                pattern=_FORMATION_PRIMARY_WAL_LSN,
            ),
            accepted_count=_bounded_integer(
                data["accepted_count"],
                "accepted_count",
                maximum=20,
            ),
            rejected_count=_bounded_integer(
                data["rejected_count"],
                "rejected_count",
                maximum=40,
            ),
            provider=str(data["provider"]),
            model=str(data["model"]),
            turns=_bounded_integer(
                data["turns"],
                "turns",
                minimum=1,
                maximum=100,
            ),
            provider_attempts=_bounded_integer(
                data["provider_attempts"],
                "provider_attempts",
                maximum=3,
            ),
            provider_latency_ms=_bounded_integer(
                data["provider_latency_ms"],
                "provider_latency_ms",
            ),
            provider_cost_usd=(
                float(data["provider_cost_usd"])
                if data.get("provider_cost_usd") is not None
                else None
            ),
            error_code=data.get("error_code"),
            operation_results=(
                [
                    FormationOperationResult.from_dict(operation_result)
                    for operation_result in _object_list(
                        data["operation_results"],
                        "operation_results",
                        max_items=20,
                    )
                ]
                if has_operation_results
                else []
            ),
            operation_counts=(
                _operation_counts(data["operation_counts"], "operation_counts")
                if has_operation_results
                else {}
            ),
        )


@dataclass(frozen=True)
class FormationJob:
    job_id: str
    status: FormationJobStatus
    mode: FormationMode
    attempt_count: int
    provider_attempts: int
    max_attempts: int
    max_provider_attempts: int
    terminal_reason: FormationTerminalReason | None
    error_code: str | None
    accepted_count: int
    rejected_count: int
    provider: str
    model: str
    provider_latency_ms: int
    provider_cost_usd: float | None
    elapsed_ms: int
    created_at: str
    started_at: str | None
    completed_at: str | None
    attempts: list[FormationJobAttempt]
    result: FormationJobResult | None
    request_id: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FormationJob:
        raw_result = data.get("result")
        if raw_result is not None and not isinstance(raw_result, dict):
            raise ValueError("result must be an object or null")
        terminal_reason = data.get("terminal_reason")
        return cls(
            job_id=_required_string(
                data["job_id"],
                "job_id",
                pattern=_FORMATION_JOB_ID,
            ),
            status=cast(
                FormationJobStatus,
                _enum_string(
                    data["status"],
                    "status",
                    _FORMATION_JOB_STATUSES,
                ),
            ),
            mode=cast(
                FormationMode,
                _enum_string(data["mode"], "mode", _FORMATION_MODES),
            ),
            attempt_count=_bounded_integer(
                data["attempt_count"],
                "attempt_count",
                maximum=4,
            ),
            provider_attempts=_bounded_integer(
                data["provider_attempts"],
                "provider_attempts",
                maximum=3,
            ),
            max_attempts=_bounded_integer(
                data["max_attempts"],
                "max_attempts",
                minimum=1,
                maximum=4,
            ),
            max_provider_attempts=_bounded_integer(
                data["max_provider_attempts"],
                "max_provider_attempts",
                minimum=1,
                maximum=3,
            ),
            terminal_reason=(
                cast(
                    FormationTerminalReason,
                    _enum_string(
                        terminal_reason,
                        "terminal_reason",
                        _FORMATION_TERMINAL_REASONS,
                    ),
                )
                if terminal_reason is not None
                else None
            ),
            error_code=data.get("error_code"),
            accepted_count=_bounded_integer(
                data["accepted_count"],
                "accepted_count",
                maximum=20,
            ),
            rejected_count=_bounded_integer(
                data["rejected_count"],
                "rejected_count",
                maximum=40,
            ),
            provider=str(data["provider"]),
            model=str(data["model"]),
            provider_latency_ms=_bounded_integer(
                data["provider_latency_ms"],
                "provider_latency_ms",
            ),
            provider_cost_usd=(
                float(data["provider_cost_usd"])
                if data.get("provider_cost_usd") is not None
                else None
            ),
            elapsed_ms=_bounded_integer(data["elapsed_ms"], "elapsed_ms"),
            created_at=str(data["created_at"]),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            attempts=[
                FormationJobAttempt.from_dict(attempt)
                for attempt in _object_list(
                    data["attempts"],
                    "attempts",
                    max_items=4,
                )
            ],
            result=(
                FormationJobResult.from_dict(raw_result)
                if isinstance(raw_result, dict)
                else None
            ),
            request_id=_required_string(data["request_id"], "request_id"),
        )


@dataclass(frozen=True)
class WorkingItem:
    id: str
    user_id: str | None
    session_id: str
    content: str
    metadata: dict[str, Any]
    injection_suspect: bool
    created_at: str
    block_key: str | None = None
    pinned: bool = False
    source: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingItem:
        return cls(
            id=str(data["id"]),
            user_id=data.get("user_id"),
            session_id=str(data["session_id"]),
            content=str(data["content"]),
            metadata=dict(data.get("metadata") or {}),
            injection_suspect=bool(data["injection_suspect"]),
            created_at=str(data["created_at"]),
            block_key=data.get("block_key"),
            pinned=bool(data.get("pinned", False)),
            source=data.get("source"),
        )


@dataclass(frozen=True)
class WorkingPushResult:
    item: WorkingItem
    evicted_ids: list[str]
    token_count: int
    memory_version: int
    primary_wal_lsn: str | None
    budget_utilization: float = 0.0
    memory_pressure: bool = False
    eviction_candidates: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingPushResult:
        return cls(
            item=WorkingItem.from_dict(data["item"]),
            evicted_ids=[str(item_id) for item_id in data["evicted_ids"]],
            token_count=int(data["token_count"]),
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
            budget_utilization=float(data.get("budget_utilization", 0.0)),
            memory_pressure=bool(data.get("memory_pressure", False)),
            eviction_candidates=[
                str(item_id) for item_id in data.get("eviction_candidates") or []
            ],
        )


@dataclass(frozen=True)
class WorkingReplaceResult:
    item: WorkingItem
    replaced_id: str | None
    token_count: int
    memory_version: int
    primary_wal_lsn: str | None
    budget_utilization: float = 0.0
    memory_pressure: bool = False
    eviction_candidates: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingReplaceResult:
        return cls(
            item=WorkingItem.from_dict(data["item"]),
            replaced_id=data.get("replaced_id"),
            token_count=int(data["token_count"]),
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
            budget_utilization=float(data.get("budget_utilization", 0.0)),
            memory_pressure=bool(data.get("memory_pressure", False)),
            eviction_candidates=[
                str(item_id) for item_id in data.get("eviction_candidates") or []
            ],
        )


@dataclass(frozen=True)
class WorkingListResult:
    session_id: str
    context: str
    items: list[WorkingItem]
    token_count: int = 0
    budget_utilization: float = 0.0
    memory_pressure: bool = False
    eviction_candidates: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingListResult:
        return cls(
            session_id=str(data["session_id"]),
            context=str(data["context"]),
            items=[WorkingItem.from_dict(item) for item in data["items"]],
            token_count=int(data.get("token_count", 0)),
            budget_utilization=float(data.get("budget_utilization", 0.0)),
            memory_pressure=bool(data.get("memory_pressure", False)),
            eviction_candidates=[
                str(item_id) for item_id in data.get("eviction_candidates") or []
            ],
        )


@dataclass(frozen=True)
class WorkingClearResult:
    session_id: str
    deleted: int
    memory_version: int
    primary_wal_lsn: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkingClearResult:
        return cls(
            session_id=str(data["session_id"]),
            deleted=int(data["deleted"]),
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class EntityRelation:
    id: str
    user_id: str | None
    subject_entity: str
    relation: str
    object_entity: str
    content: str
    source: str
    confidence: float
    valid_from: str | None
    valid_to: str | None
    superseded_by: str | None
    created_at: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EntityRelation:
        return cls(
            id=str(data["id"]),
            user_id=data.get("user_id"),
            subject_entity=str(data["subject_entity"]),
            relation=str(data["relation"]),
            object_entity=str(data["object_entity"]),
            content=str(data["content"]),
            source=str(data["source"]),
            confidence=float(data["confidence"]),
            valid_from=data.get("valid_from"),
            valid_to=data.get("valid_to"),
            superseded_by=data.get("superseded_by"),
            created_at=str(data["created_at"]),
        )


@dataclass(frozen=True)
class RelationUpsertResult:
    relation: EntityRelation
    superseded_ids: list[str]
    memory_version: int
    primary_wal_lsn: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RelationUpsertResult:
        return cls(
            relation=EntityRelation.from_dict(data["relation"]),
            superseded_ids=[str(item_id) for item_id in data.get("superseded_ids") or []],
            memory_version=int(data["memory_version"]),
            primary_wal_lsn=data.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class ExperienceItem:
    id: str
    user_id: str | None
    kind: Literal["trajectory", "reflection"]
    content: str
    action: str | None
    outcome: str | None
    success: bool | None
    reflection_on: str | None
    session_id: str | None
    context: dict[str, Any]
    injection_suspect: bool
    event_time: str | None
    created_at: str
    memory_version: int | None = None
    primary_wal_lsn: str | None = None

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        consistency: dict[str, Any] | None = None,
    ) -> ExperienceItem:
        token = consistency or {}
        return cls(
            id=str(data["id"]),
            user_id=data.get("user_id"),
            kind=data["kind"],
            content=str(data["content"]),
            action=data.get("action"),
            outcome=data.get("outcome"),
            success=data.get("success"),
            reflection_on=data.get("reflection_on"),
            session_id=data.get("session_id"),
            context=dict(data.get("context") or {}),
            injection_suspect=bool(data["injection_suspect"]),
            event_time=data.get("event_time"),
            created_at=str(data["created_at"]),
            memory_version=(
                int(token["memory_version"])
                if token.get("memory_version") is not None
                else None
            ),
            primary_wal_lsn=token.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class TimelineEvent:
    memory: Memory
    memory_type: str
    session_id: str | None
    event_time: str | None
    created_at: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TimelineEvent:
        return cls(
            memory=Memory.from_dict(data),
            memory_type=str(data["memory_type"]),
            session_id=data.get("session_id"),
            event_time=data.get("event_time"),
            created_at=str(data["created_at"]),
        )


@dataclass(frozen=True)
class ContextPack:
    context: str
    memories: list[Memory]
    working_memories: list[WorkingItem]
    pending_confirmations: list[Memory]
    experiential_memories: list[ExperienceItem]
    counts: dict[str, int]
    relations: list[EntityRelation] = field(default_factory=list)
    truncated: bool = False
    omitted_counts: dict[str, int] = field(default_factory=dict)
    memory_pressure: bool = False
    eviction_candidates: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextPack:
        return cls(
            context=str(data["context"]),
            memories=[Memory.from_dict(m) for m in data["memories"]],
            working_memories=[
                WorkingItem.from_dict(item) for item in data["working_memories"]
            ],
            pending_confirmations=[
                Memory.from_dict(m) for m in data["pending_confirmations"]
            ],
            experiential_memories=[
                ExperienceItem.from_dict(item)
                for item in data["experiential_memories"]
            ],
            counts={str(k): int(v) for k, v in data["counts"].items()},
            relations=[
                EntityRelation.from_dict(item)
                for item in data.get("relations") or []
            ],
            truncated=bool(data.get("truncated", False)),
            omitted_counts={
                str(k): int(v) for k, v in (data.get("omitted_counts") or {}).items()
            },
            memory_pressure=bool(data.get("memory_pressure", False)),
            eviction_candidates=[
                str(item_id) for item_id in data.get("eviction_candidates") or []
            ],
        )


@dataclass(frozen=True)
class MemoriesImportPreviewItem:
    content: str
    epistemic_source: EpistemicSource
    confidence: float
    entity: str | None
    attribute: str | None
    action_relevant: bool | None
    confirmed: bool
    expires_at: str | None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoriesImportPreviewItem:
        return cls(
            content=str(data["content"]),
            epistemic_source=cast(
                EpistemicSource,
                _enum_string(
                    data["epistemic_source"],
                    "epistemic_source",
                    _EPISTEMIC_SOURCES,
                ),
            ),
            confidence=float(data["confidence"]),
            entity=data.get("entity"),
            attribute=data.get("attribute"),
            action_relevant=data.get("action_relevant"),
            confirmed=bool(data["confirmed"]),
            expires_at=data.get("expires_at"),
        )


@dataclass(frozen=True)
class MemoriesImportResponse:
    format_detected: PortableDetectedFormat
    imported: int
    skipped: int
    dry_run: bool
    memory_ids: list[str]
    items_preview: list[MemoriesImportPreviewItem]
    memory_version: int | None = None
    primary_wal_lsn: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoriesImportResponse:
        return cls(
            format_detected=cast(PortableDetectedFormat, str(data["format_detected"])),
            imported=int(data["imported"]),
            skipped=int(data["skipped"]),
            dry_run=bool(data["dry_run"]),
            memory_ids=[str(mid) for mid in data.get("memory_ids") or []],
            items_preview=[
                MemoriesImportPreviewItem.from_dict(item)
                for item in data.get("items_preview") or []
            ],
            memory_version=(
                int(data["memory_version"])
                if data.get("memory_version") is not None
                else None
            ),
            primary_wal_lsn=data.get("primary_wal_lsn"),
        )


@dataclass(frozen=True)
class CmfV1Record:
    schema: str
    kind: Literal["factual", "working", "relation"]
    id: str
    content: str
    epistemic_source: str
    confidence: float
    entity: str | None
    attribute: str | None
    action_relevant: bool
    confirmed: bool
    created_at: str
    expires_at: str | None
    session_id: str | None = None
    block_key: str | None = None
    pinned: bool | None = None
    subject_entity: str | None = None
    relation: str | None = None
    object_entity: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CmfV1Record:
        return cls(
            schema=str(data["schema"]),
            kind=cast(Literal["factual", "working", "relation"], str(data["kind"])),
            id=str(data["id"]),
            content=str(data["content"]),
            epistemic_source=str(data["epistemic_source"]),
            confidence=float(data["confidence"]),
            entity=data.get("entity"),
            attribute=data.get("attribute"),
            action_relevant=bool(data["action_relevant"]),
            confirmed=bool(data["confirmed"]),
            created_at=str(data["created_at"]),
            expires_at=data.get("expires_at"),
            session_id=data.get("session_id"),
            block_key=data.get("block_key"),
            pinned=data.get("pinned"),
            subject_entity=data.get("subject_entity"),
            relation=data.get("relation"),
            object_entity=data.get("object_entity"),
        )


@dataclass(frozen=True)
class MemoriesExportResponse:
    schema: str
    format: PortableExportFormat
    user_id: str
    exported_at: str
    count: int
    counts: dict[str, int]
    jsonl: str | None = None
    records: list[CmfV1Record] = field(default_factory=list)
    markdown: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MemoriesExportResponse:
        return cls(
            schema=str(data["schema"]),
            format=cast(PortableExportFormat, str(data["format"])),
            user_id=str(data["user_id"]),
            exported_at=str(data["exported_at"]),
            count=int(data["count"]),
            counts={str(k): int(v) for k, v in (data.get("counts") or {}).items()},
            jsonl=data.get("jsonl"),
            records=[
                CmfV1Record.from_dict(record)
                for record in data.get("records") or []
            ],
            markdown=data.get("markdown"),
        )
