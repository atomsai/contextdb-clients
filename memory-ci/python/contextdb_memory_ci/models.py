"""Strict, content-free models for the public Memory CI status surface."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Mapping, cast

from contextdb_memory_ci.errors import ConfigError, MalformedResponseError

SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
IDEMPOTENCY_KEY_PATTERN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$"
)
TOKEN_PATTERN = re.compile(r"^cbe_[A-Za-z0-9._~-]{1,508}$")
SAFE_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
CONTENT_HASH_PATTERN = re.compile(r"^(?:sha256:)?[a-f0-9]{64}$")
TIMESTAMP_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T"
    r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})$"
)


class RunState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    CANCELLING = "cancelling"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    CANCELLED = "cancelled"


class RegressionState(str, Enum):
    NO_BASELINE = "no_baseline"
    UNCHANGED = "unchanged"
    REGRESSED = "regressed"


class ExportFormat(str, Enum):
    JSON = "json"
    JUNIT = "junit"


class TerminalReason(str, Enum):
    COMPLETED = "completed"
    ASSERTION_FAILED = "assertion_failed"
    CASE_ERROR = "case_error"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    MAX_ATTEMPTS = "max_attempts"
    WORKER_LOST = "worker_lost"
    CANCELLED = "cancelled"
    COMPARISON_RESULT_BUDGET_EXCEEDED = "comparison_result_budget_exceeded"
    SUITE_RESULT_BUDGET_EXCEEDED = "suite_result_budget_exceeded"
    WORKER_TERMINAL_RECORD_MISSING = "worker_terminal_record_missing"
    INTERNAL_ERROR = "internal_error"
    PROCESS_INTERRUPTED = "process_interrupted"


TERMINAL_STATES: frozenset[RunState] = frozenset(
    {
        RunState.PASSED,
        RunState.FAILED,
        RunState.ERROR,
        RunState.CANCELLED,
    }
)


def validate_safe_id(value: str, field: str) -> str:
    """Validate an opaque identifier before it can reach URL construction."""
    if (
        not isinstance(value, str)
        or value.startswith("cbe_")
        or SAFE_ID_PATTERN.fullmatch(value) is None
    ):
        raise ConfigError(f"{field} must be a bounded safe identifier")
    return value


def validate_idempotency_key(value: str) -> str:
    if (
        not isinstance(value, str)
        or value.startswith("cbe_")
        or IDEMPOTENCY_KEY_PATTERN.fullmatch(value) is None
    ):
        raise ConfigError(
            "idempotency key must be 8-128 safe ASCII characters"
        )
    return value


def validate_token(value: str) -> str:
    if not isinstance(value, str) or TOKEN_PATTERN.fullmatch(value) is None:
        raise ConfigError("evaluation token must be a valid cbe_ credential")
    return value


def _as_mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise MalformedResponseError(f"{label} must be a JSON object")
    return cast(Mapping[str, object], value)


def _expect_exact_keys(
    data: Mapping[str, object],
    expected: frozenset[str],
    label: str,
) -> None:
    if set(data) != expected:
        raise MalformedResponseError(
            f"{label} has missing or unexpected fields"
        )


def _integer(
    value: object,
    label: str,
    *,
    minimum: int = 0,
    maximum: int,
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise MalformedResponseError(f"{label} is outside its public bound")
    return value


def _number(
    value: object,
    label: str,
    *,
    minimum_exclusive: float = 0.0,
    maximum: float,
) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not minimum_exclusive < value <= maximum
    ):
        raise MalformedResponseError(f"{label} is outside its public bound")
    return float(value)


def _response_safe_id(value: object, label: str) -> str:
    if (
        not isinstance(value, str)
        or value.startswith("cbe_")
        or SAFE_ID_PATTERN.fullmatch(value) is None
    ):
        raise MalformedResponseError(f"{label} is not a safe identifier")
    return value


def _nullable_response_safe_id(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _response_safe_id(value, label)


def _safe_code(value: object, label: str) -> str:
    if (
        not isinstance(value, str)
        or value.startswith("cbe_")
        or SAFE_CODE_PATTERN.fullmatch(value) is None
    ):
        raise MalformedResponseError(f"{label} is not a safe machine code")
    return value


def _nullable_safe_code(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _safe_code(value, label)


def _timestamp(value: object, label: str, *, nullable: bool) -> str | None:
    if value is None and nullable:
        return None
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 40
        or TIMESTAMP_PATTERN.fullmatch(value) is None
    ):
        raise MalformedResponseError(f"{label} is not a bounded timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise MalformedResponseError(f"{label} is not an RFC 3339 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise MalformedResponseError(f"{label} must include a timezone")
    return value


@dataclass(frozen=True)
class RunCounts:
    total: int
    queued: int
    running: int
    passed: int
    failed: int
    error: int
    cancelled: int

    @classmethod
    def from_value(cls, value: object) -> RunCounts:
        data = _as_mapping(value, "counts")
        _expect_exact_keys(
            data,
            frozenset(
                {
                    "total",
                    "queued",
                    "running",
                    "passed",
                    "failed",
                    "error",
                    "cancelled",
                }
            ),
            "counts",
        )
        return cls(
            total=_integer(data["total"], "counts.total", maximum=50),
            queued=_integer(data["queued"], "counts.queued", maximum=50),
            running=_integer(data["running"], "counts.running", maximum=50),
            passed=_integer(data["passed"], "counts.passed", maximum=50),
            failed=_integer(data["failed"], "counts.failed", maximum=50),
            error=_integer(data["error"], "counts.error", maximum=50),
            cancelled=_integer(
                data["cancelled"], "counts.cancelled", maximum=50
            ),
        )


@dataclass(frozen=True)
class RunProgress:
    completed: int
    total: int

    @classmethod
    def from_value(cls, value: object) -> RunProgress:
        data = _as_mapping(value, "progress")
        _expect_exact_keys(data, frozenset({"completed", "total"}), "progress")
        completed = _integer(
            data["completed"], "progress.completed", maximum=50
        )
        total = _integer(data["total"], "progress.total", maximum=50)
        if completed > total:
            raise MalformedResponseError(
                "progress.completed cannot exceed progress.total"
            )
        return cls(completed=completed, total=total)


@dataclass(frozen=True)
class RunLimits:
    max_cases: int
    max_concurrency: int
    wall_clock_seconds: float
    case_timeout_seconds: float
    max_case_result_bytes: int
    max_result_bytes: int

    @classmethod
    def from_value(cls, value: object) -> RunLimits:
        data = _as_mapping(value, "limits")
        _expect_exact_keys(
            data,
            frozenset(
                {
                    "max_cases",
                    "max_concurrency",
                    "wall_clock_seconds",
                    "case_timeout_seconds",
                    "max_case_result_bytes",
                    "max_result_bytes",
                }
            ),
            "limits",
        )
        return cls(
            max_cases=_integer(
                data["max_cases"],
                "limits.max_cases",
                minimum=1,
                maximum=50,
            ),
            max_concurrency=_integer(
                data["max_concurrency"],
                "limits.max_concurrency",
                minimum=1,
                maximum=4,
            ),
            wall_clock_seconds=_number(
                data["wall_clock_seconds"],
                "limits.wall_clock_seconds",
                maximum=60.0,
            ),
            case_timeout_seconds=_number(
                data["case_timeout_seconds"],
                "limits.case_timeout_seconds",
                maximum=15.0,
            ),
            max_case_result_bytes=_integer(
                data["max_case_result_bytes"],
                "limits.max_case_result_bytes",
                minimum=1,
                maximum=32_768,
            ),
            max_result_bytes=_integer(
                data["max_result_bytes"],
                "limits.max_result_bytes",
                minimum=1,
                maximum=2_097_152,
            ),
        )


@dataclass(frozen=True)
class MemoryCiRun:
    id: str
    suite_id: str
    baseline_run_id: str | None
    project_id: str
    status: RunState
    regression_status: RegressionState
    counts: RunCounts
    progress: RunProgress
    terminal_reason: TerminalReason | None
    limits: RunLimits
    created_at: str
    started_at: str | None
    completed_at: str | None
    available_at: str | None
    deadline_at: str | None

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATES

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> MemoryCiRun:
        _expect_exact_keys(
            data,
            frozenset(
                {
                    "id",
                    "suite_id",
                    "baseline_run_id",
                    "project_id",
                    "status",
                    "regression_status",
                    "counts",
                    "progress",
                    "terminal_reason",
                    "limits",
                    "created_at",
                    "started_at",
                    "completed_at",
                    "available_at",
                    "deadline_at",
                }
            ),
            "run status",
        )
        try:
            status = RunState(data["status"])
        except (TypeError, ValueError):
            raise MalformedResponseError("run status enum is unknown") from None
        try:
            regression = RegressionState(data["regression_status"])
        except (TypeError, ValueError):
            raise MalformedResponseError(
                "regression status enum is unknown"
            ) from None
        terminal_reason: TerminalReason | None
        if data["terminal_reason"] is None:
            terminal_reason = None
        else:
            try:
                terminal_reason = TerminalReason(data["terminal_reason"])
            except (TypeError, ValueError):
                raise MalformedResponseError(
                    "terminal reason enum is unknown"
                ) from None

        created_at = _timestamp(data["created_at"], "created_at", nullable=False)
        if created_at is None:
            raise MalformedResponseError("created_at is required")

        return cls(
            id=_response_safe_id(data["id"], "id"),
            suite_id=_response_safe_id(data["suite_id"], "suite_id"),
            baseline_run_id=_nullable_response_safe_id(
                data["baseline_run_id"], "baseline_run_id"
            ),
            project_id=_response_safe_id(data["project_id"], "project_id"),
            status=status,
            regression_status=regression,
            counts=RunCounts.from_value(data["counts"]),
            progress=RunProgress.from_value(data["progress"]),
            terminal_reason=terminal_reason,
            limits=RunLimits.from_value(data["limits"]),
            created_at=created_at,
            started_at=_timestamp(
                data["started_at"], "started_at", nullable=True
            ),
            completed_at=_timestamp(
                data["completed_at"], "completed_at", nullable=True
            ),
            available_at=_timestamp(
                data["available_at"], "available_at", nullable=True
            ),
            deadline_at=_timestamp(
                data["deadline_at"], "deadline_at", nullable=True
            ),
        )


def validate_json_export(value: object) -> None:
    """Reject JSON exports containing fields outside the public safe schema."""
    data = _as_mapping(value, "JSON export")
    _expect_exact_keys(
        data,
        frozenset(
            {
                "schema_version",
                "suite_run_id",
                "suite_id",
                "status",
                "regression_status",
                "baseline_run_id",
                "summary",
                "limits",
                "terminal_reason",
                "created_at",
                "started_at",
                "completed_at",
                "cases",
            }
        ),
        "JSON export",
    )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise MalformedResponseError("JSON export schema_version must be 1")
    _response_safe_id(data["suite_run_id"], "suite_run_id")
    _response_safe_id(data["suite_id"], "suite_id")
    _terminal_run_state(data["status"], "export status")
    try:
        RegressionState(data["regression_status"])
    except (TypeError, ValueError):
        raise MalformedResponseError(
            "export regression status enum is unknown"
        ) from None
    _nullable_response_safe_id(data["baseline_run_id"], "baseline_run_id")
    _validate_export_summary(data["summary"])
    RunLimits.from_value(data["limits"])
    if data["terminal_reason"] is not None:
        try:
            TerminalReason(data["terminal_reason"])
        except (TypeError, ValueError):
            raise MalformedResponseError(
                "export terminal reason enum is unknown"
            ) from None
    _timestamp(data["created_at"], "created_at", nullable=False)
    _timestamp(data["started_at"], "started_at", nullable=True)
    _timestamp(data["completed_at"], "completed_at", nullable=True)
    cases = data["cases"]
    if not isinstance(cases, list) or len(cases) > 50:
        raise MalformedResponseError("JSON export cases are outside their bound")
    for raw_case in cases:
        _validate_export_case(raw_case)


def _validate_export_case(value: object) -> None:
    data = _as_mapping(value, "export case")
    _expect_exact_keys(
        data,
        frozenset(
            {
                "case_id",
                "snapshot_hash",
                "status",
                "attempts",
                "latency_ms",
                "failure_codes",
                "error_code",
                "evidence_ids",
                "evidence_hashes",
                "actual_outcome",
                "comparison",
            }
        ),
        "export case",
    )
    _response_safe_id(data["case_id"], "case_id")
    if (
        not isinstance(data["snapshot_hash"], str)
        or CONTENT_HASH_PATTERN.fullmatch(data["snapshot_hash"]) is None
    ):
        raise MalformedResponseError(
            "snapshot_hash is not a SHA-256 content hash"
        )
    _terminal_run_state(data["status"], "case status")
    _integer(data["attempts"], "case attempts", maximum=100)
    _integer(data["latency_ms"], "case latency", maximum=86_400_000)
    _bounded_safe_code_list(data["failure_codes"], "failure_codes")
    _nullable_safe_code(data["error_code"], "error_code")
    _bounded_safe_id_list(data["evidence_ids"], "evidence_ids")
    _bounded_hash_list(data["evidence_hashes"], "evidence_hashes")
    _nullable_action_outcome(data["actual_outcome"], "actual_outcome")
    if data["comparison"] is not None:
        _validate_comparison(data["comparison"])


def _terminal_run_state(value: object, label: str) -> None:
    try:
        state = RunState(value)
    except (TypeError, ValueError):
        raise MalformedResponseError(f"{label} enum is unknown") from None
    if state not in TERMINAL_STATES:
        raise MalformedResponseError(f"{label} must be terminal")


def _validate_export_summary(value: object) -> None:
    data = _as_mapping(value, "export summary")
    required = {"total", "passed", "failed", "error", "queued", "running"}
    if not required <= set(data) or not set(data) - required <= {"cancelled"}:
        raise MalformedResponseError(
            "export summary has missing or unexpected fields"
        )
    for field in required | {"cancelled"}:
        if field in data:
            _integer(
                data[field],
                f"export summary.{field}",
                maximum=50,
            )


def _bounded_safe_code_list(value: object, label: str) -> None:
    if not isinstance(value, list) or len(value) > 256:
        raise MalformedResponseError(f"{label} is outside its public bound")
    for item in value:
        _safe_code(item, label)


def _bounded_safe_id_list(value: object, label: str) -> None:
    if not isinstance(value, list) or len(value) > 256:
        raise MalformedResponseError(f"{label} is outside its public bound")
    for item in value:
        _response_safe_id(item, label)


def _bounded_hash_list(value: object, label: str) -> None:
    if not isinstance(value, list) or len(value) > 256:
        raise MalformedResponseError(f"{label} is outside its public bound")
    for item in value:
        if (
            not isinstance(item, str)
            or CONTENT_HASH_PATTERN.fullmatch(item) is None
        ):
            raise MalformedResponseError(f"{label} contains an invalid hash")


def _nullable_action_outcome(value: object, label: str) -> str | None:
    if value is None:
        return None
    if value not in {"act", "ask", "abstain"}:
        raise MalformedResponseError(f"{label} enum is unknown")
    return value


def _validate_comparison(value: object) -> None:
    data = _as_mapping(value, "case comparison")
    _expect_exact_keys(
        data,
        frozenset(
            {"status", "case_status", "evidence_ids", "action_outcome"}
        ),
        "case comparison",
    )
    if data["status"] not in {"unchanged", "regressed"}:
        raise MalformedResponseError("case comparison status enum is unknown")

    case_status = _as_mapping(data["case_status"], "case status comparison")
    _expect_exact_keys(
        case_status,
        frozenset({"change", "baseline", "current"}),
        "case status comparison",
    )
    _change_state(case_status["change"], "case status change")
    _terminal_run_state(case_status["baseline"], "baseline case status")
    _terminal_run_state(case_status["current"], "current case status")

    evidence = _as_mapping(data["evidence_ids"], "evidence comparison")
    _expect_exact_keys(
        evidence,
        frozenset({"change", "added", "removed"}),
        "evidence comparison",
    )
    _change_state(evidence["change"], "evidence change")
    _bounded_safe_id_list(evidence["added"], "added evidence IDs")
    _bounded_safe_id_list(evidence["removed"], "removed evidence IDs")

    outcome = _as_mapping(data["action_outcome"], "action outcome comparison")
    _expect_exact_keys(
        outcome,
        frozenset({"change", "baseline", "current"}),
        "action outcome comparison",
    )
    _change_state(outcome["change"], "action outcome change")
    _nullable_action_outcome(outcome["baseline"], "baseline action outcome")
    _nullable_action_outcome(outcome["current"], "current action outcome")


def _change_state(value: object, label: str) -> None:
    if value not in {"changed", "unchanged"}:
        raise MalformedResponseError(f"{label} enum is unknown")
