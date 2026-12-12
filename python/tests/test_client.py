"""Python remote client — unit tests with a mock transport (no server)."""

from __future__ import annotations

import json
from copy import deepcopy

import httpx
import pytest
from contextdb_cloud_client import (
    ApiError,
    CloudClient,
    EvolutionResult,
    FormationJob,
    FormationJobSubmission,
    FormationResponse,
    Memory,
)

MEMORY = {
    "id": "m1",
    "content": "I'd like to come in Thursday afternoon.",
    "user_id": "caller-1",
    "epistemic_source": "user_stated",
    "confidence": 0.95,
    "corroboration_count": 1,
    "action_relevant": True,
    "requires_confirmation": False,
    "confirmed": False,
    "independent_corroboration": 1,
    "injection_suspect": False,
    "entity_key": "caller",
    "attribute_key": "preferred_visit_day",
    "valid_until": None,
}

FORMATION_JOB = {
    "job_id": "frm_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "status": "succeeded",
    "mode": "propose",
    "attempt_count": 1,
    "provider_attempts": 1,
    "max_attempts": 3,
    "max_provider_attempts": 2,
    "terminal_reason": "completed",
    "error_code": None,
    "accepted_count": 1,
    "rejected_count": 0,
    "provider": "mock",
    "model": "injected",
    "provider_latency_ms": 5,
    "provider_cost_usd": 0,
    "elapsed_ms": 8,
    "created_at": "2026-08-21T00:00:00+00:00",
    "started_at": "2026-08-21T00:00:00+00:00",
    "completed_at": "2026-08-21T00:00:00+00:00",
    "attempts": [
        {
            "attempt": 1,
            "status": "succeeded",
            "provider_called": True,
            "provider": "mock",
            "model": "injected",
            "latency_ms": 5,
            "accepted_count": 1,
            "rejected_count": 0,
            "provider_cost_usd": 0,
            "error_code": None,
            "failure_reason": None,
            "started_at": "2026-08-21T00:00:00+00:00",
            "finished_at": "2026-08-21T00:00:00+00:00",
        }
    ],
    "result": {
        "mode": "propose",
        "terminal_reason": "completed",
        "candidates": [
            {
                "content": "Customer prefers Saturday",
                "quote": "I prefer Saturday",
                "turn_indexes": [0],
                "source": "user_stated",
                "confidence": 0.9,
                "action_relevant": True,
                "entity": None,
                "attribute": None,
                "accepted": True,
                "rejection_reason": None,
            }
        ],
        "memory_ids": [],
        "memory_version": None,
        "primary_wal_lsn": None,
        "accepted_count": 1,
        "rejected_count": 0,
        "provider": "mock",
        "model": "injected",
        "turns": 1,
        "provider_attempts": 1,
        "provider_latency_ms": 5,
        "provider_cost_usd": 0,
        "error_code": None,
    },
    "request_id": "req-job",
}


def mock_client(status: int, body: dict) -> CloudClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )


def test_constructor_requires_project_key() -> None:
    with pytest.raises(ValueError, match="cdb_"):
        CloudClient("http://x", api_key="not-a-key")


async def test_remember_sends_provenance_and_auth() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["authorization"] = request.headers["authorization"]
        seen["idempotency"] = request.headers.get("idempotency-key", "")
        seen["body"] = request.content.decode()
        seen["path"] = request.url.path
        return httpx.Response(
            200,
            json={
                "memory": MEMORY,
                "memory_version": 3,
                "primary_wal_lsn": "1A/2B",
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    memory = await client.remember(
        "caller-1",
        "Thursday works",
        source="user_stated",
        confidence=0.9,
        idempotency_key="remember-request-0001",
    )
    assert isinstance(memory, Memory)
    assert memory.id == "m1"
    assert memory.memory_version == 3
    assert memory.primary_wal_lsn == "1A/2B"
    assert seen["authorization"] == "Bearer cdb_test"
    assert seen["path"] == "/v1/remember"
    sent = json.loads(seen["body"])
    assert sent["source"] == "user_stated"
    assert sent["user_id"] == "caller-1"
    assert seen["idempotency"] == "remember-request-0001"
    await client.close()


async def test_evolve_sends_only_relevant_fields_and_parses_result() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["idempotency"] = request.headers["idempotency-key"]
        seen["body"] = request.content.decode()
        seen["path"] = request.url.path
        return httpx.Response(
            200,
            json={
                "requested_operation": "update",
                "applied_operation": "update",
                "outcome": "updated",
                "memory": MEMORY,
                "previous_memory_ids": ["m0"],
                "deleted_memory_ids": [],
                "noop_reason": None,
                "memory_version": 4,
                "primary_wal_lsn": "1A/2B",
                "request_id": "req-evolve",
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    result = await client.evolve(
        "caller-1",
        "update",
        idempotency_key="evolve-request-0001",
        content="Thursday works",
        source="user_stated",
        target_memory_id="m0",
        metadata={"source": "formation"},
    )

    assert isinstance(result, EvolutionResult)
    assert result.applied_operation == "update"
    assert result.memory is not None
    assert result.memory.memory_version == 4
    assert result.previous_memory_ids == ["m0"]
    assert seen["path"] == "/v1/evolve"
    assert seen["idempotency"] == "evolve-request-0001"
    sent = json.loads(seen["body"])
    assert sent == {
        "user_id": "caller-1",
        "operation": "update",
        "content": "Thursday works",
        "source": "user_stated",
        "target_memory_id": "m0",
        "metadata": {"source": "formation"},
    }
    await client.close()


@pytest.mark.parametrize(
    ("operation", "kwargs", "message"),
    [
        ("invalid", {"noop_reason": "duplicate"}, "operation must be"),
        ("add", {"content": "fact"}, "requires content and source"),
        (
            "update",
            {"content": "fact", "source": "user_stated"},
            "requires target_memory_id",
        ),
        ("delete", {"content": "fact", "target_memory_id": "m1"}, "does not accept"),
        ("noop", {}, "requires noop_reason"),
    ],
)
async def test_evolve_rejects_invalid_operation_shapes_before_transport(
    operation: str,
    kwargs: dict[str, object],
    message: str,
) -> None:
    called = False

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ValueError, match=message):
        await client.evolve(
            "caller-1",
            operation,  # type: ignore[arg-type]
            idempotency_key="evolve-request-0002",
            **kwargs,  # type: ignore[arg-type]
        )
    assert called is False
    await client.close()


async def test_evolve_validates_idempotency_metadata_and_bounds() -> None:
    client = mock_client(200, {})
    with pytest.raises(ValueError, match="idempotency_key"):
        await client.evolve(
            "caller-1",
            "noop",
            idempotency_key="short",
            noop_reason="duplicate",
        )
    with pytest.raises(ValueError, match="metadata"):
        await client.evolve(
            "caller-1",
            "add",
            idempotency_key="evolve-request-0003",
            content="fact",
            source="user_stated",
            metadata={"invalid key": True},
        )
    with pytest.raises(ValueError, match="confidence"):
        await client.evolve(
            "caller-1",
            "add",
            idempotency_key="evolve-request-0004",
            content="fact",
            source="user_stated",
            confidence=1.1,
        )
    await client.close()


async def test_recall_sends_consistency_floor() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content.decode()))
        return httpx.Response(
            200,
            json={"context": "", "memories": [MEMORY]},
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    result = await client.recall(
        "caller-1",
        "appointment preference",
        min_memory_version=3,
        min_primary_wal_lsn="1A/2B",
        read_consistency="replica_fallback",
    )

    assert seen["min_memory_version"] == 3
    assert seen["min_primary_wal_lsn"] == "1A/2B"
    assert seen["read_consistency"] == "replica_fallback"
    assert result.memories[0].id == "m1"
    await client.close()


async def test_error_mapping_carries_code_and_request_id() -> None:
    client = mock_client(
        401,
        {
            "code": "unauthenticated",
            "message": "unknown or revoked API key",
            "request_id": "req-9",
        },
    )
    with pytest.raises(ApiError) as excinfo:
        await client.recall("u", "q")
    err = excinfo.value
    assert err.status == 401
    assert err.code == "unauthenticated"
    assert err.request_id == "req-9"
    await client.close()


async def test_non_json_response_maps_to_non_json_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, content=b"boom")

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ApiError) as excinfo:
        await client.health()
    assert excinfo.value.code == "non_json"
    await client.close()


async def test_request_id_header_sent_when_provided() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["rid"] = request.headers.get("x-request-id", "")
        return httpx.Response(
            200,
            json={
                "decision_id": "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
                "outcome": "abstain",
                "memories": [],
                "pending_confirmation_ids": [],
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    await client.recall_for_action("u", "q", request_id="req-77")
    assert seen["rid"] == "req-77"
    await client.close()


async def test_pending_confirmations_uses_query_param() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["query"] = request.url.query.decode()
        return httpx.Response(200, json={"memories": [MEMORY]})

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    pending = await client.pending_confirmations("caller-1")
    assert pending[0].entity_key == "caller"
    assert "user_id=caller-1" in seen["query"]
    await client.close()


async def test_extract_memories_returns_named_terminal_on_provider_failure() -> None:
    client = mock_client(
        502,
        {
            "run_id": "form_1",
            "status": "provider_error",
            "mode": "propose",
            "attempts": 2,
            "candidates": [],
            "memories": [],
            "error_code": "provider_error",
            "request_id": "req-formation",
        },
    )

    result = await client.extract_memories(
        "caller-1",
        [{"speaker": "user", "content": "I prefer Saturday."}],
    )

    assert isinstance(result, FormationResponse)
    assert result.status == "provider_error"
    assert result.attempts == 2
    await client.close()


async def test_extract_memories_sends_mode_source_and_request_id() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        seen["rid"] = request.headers["x-request-id"]
        seen["idempotency"] = request.headers["idempotency-key"]
        return httpx.Response(
            200,
            json={
                "run_id": "form_1",
                "status": "no_memories",
                "mode": "commit",
                "attempts": 1,
                "candidates": [],
                "memories": [],
                "error_code": None,
                "request_id": "req-formation",
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    result = await client.extract_memories(
        "caller-1",
        [{"speaker": "user", "content": "Thanks."}],
        mode="commit",
        source_id="call-1",
        request_id="req-formation",
        idempotency_key="formation-request-0001",
    )

    sent = json.loads(seen["body"])
    assert sent["source_id"] == "call-1"
    assert sent["mode"] == "commit"
    assert seen["rid"] == "req-formation"
    assert seen["idempotency"] == "formation-request-0001"
    assert result.status == "no_memories"
    await client.close()


def test_formation_response_parses_operation_envelope_without_inference() -> None:
    candidate_key = "fmc_" + ("a" * 40)
    payload = {
        "run_id": "form_1",
        "status": "completed",
        "mode": "commit",
        "attempts": 1,
        "candidates": [
            {
                "content": None,
                "quote": None,
                "turn_indexes": [0],
                "source": "user_stated",
                "confidence": 0.9,
                "action_relevant": False,
                "entity": "profile",
                "attribute": "nickname",
                "operation": "delete",
                "target_memory_id": "memory-1",
                "noop_reason": None,
                "candidate_key": candidate_key,
            }
        ],
        "memories": [],
        "memory_ids": [],
        "operation_results": [
            {
                "candidate_key": candidate_key,
                "requested_operation": "delete",
                "applied_operation": "delete",
                "outcome": "deleted",
                "memory_id": None,
                "previous_memory_ids": [],
                "deleted_memory_ids": ["memory-1"],
                "target_memory_id": "memory-1",
                "noop_reason": None,
            }
        ],
        "operation_counts": {
            "added": 0,
            "updated": 0,
            "deleted": 1,
            "noop": 0,
        },
        "memory_version": 9,
        "primary_wal_lsn": "1A/2B",
        "error_code": None,
        "request_id": "req-form",
    }

    parsed = FormationResponse.from_dict(payload)
    assert parsed.candidates[0].operation == "delete"
    assert parsed.candidates[0].candidate_key == candidate_key
    assert parsed.operation_results[0].deleted_memory_ids == ["memory-1"]
    assert parsed.operation_counts["deleted"] == 1

    incomplete = deepcopy(payload)
    incomplete.pop("operation_results")
    with pytest.raises(ValueError, match="envelope is incomplete"):
        FormationResponse.from_dict(incomplete)


def test_formation_response_accepts_legacy_implicit_add_without_fake_results() -> None:
    payload = {
        "run_id": "form_legacy",
        "status": "completed",
        "mode": "propose",
        "attempts": 1,
        "candidates": [
            {
                "content": "Customer prefers Saturday",
                "quote": "I prefer Saturday",
                "turn_indexes": [0],
                "source": "user_stated",
                "confidence": 0.9,
                "action_relevant": True,
                "entity": None,
                "attribute": None,
            }
        ],
        "memories": [],
        "error_code": None,
        "request_id": "req-legacy",
    }

    parsed = FormationResponse.from_dict(payload)
    assert parsed.candidates[0].operation == "add"
    assert parsed.candidates[0].candidate_key is None
    assert parsed.operation_results == []
    assert parsed.operation_counts == {}


async def test_submit_formation_job_sends_idempotency_and_budgets() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        seen["idempotency"] = request.headers["idempotency-key"]
        seen["path"] = request.url.path
        return httpx.Response(
            202,
            json={
                "job_id": FORMATION_JOB["job_id"],
                "status": "queued",
                "request_id": "req-job",
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    submitted = await client.submit_formation_job(
        "caller-1",
        [{"speaker": "user", "content": "I prefer Saturday."}],
        idempotency_key="formation-job-0001",
        mode="commit",
        max_memories=4,
        deadline_seconds=20,
    )

    assert isinstance(submitted, FormationJobSubmission)
    assert submitted.status == "queued"
    assert seen["path"] == "/v1/formation/jobs"
    assert seen["idempotency"] == "formation-job-0001"
    sent = json.loads(seen["body"])
    assert sent["mode"] == "commit"
    assert sent["max_memories"] == 4
    assert sent["deadline_seconds"] == 20
    await client.close()


async def test_get_formation_job_parses_attempts_and_candidates() -> None:
    client = mock_client(200, FORMATION_JOB)

    job = await client.get_formation_job(str(FORMATION_JOB["job_id"]))

    assert isinstance(job, FormationJob)
    assert job.status == "succeeded"
    assert job.attempts[0].provider_called is True
    assert job.result is not None
    assert job.result.candidates[0].source == "user_stated"
    assert job.result.candidates[0].operation == "add"
    assert job.result.candidates[0].candidate_key is None
    assert job.result.operation_results == []
    await client.close()


async def test_get_formation_job_parses_operation_results_and_counts() -> None:
    payload = deepcopy(FORMATION_JOB)
    candidate_key = "fmc_" + ("b" * 40)
    result = payload["result"]
    assert isinstance(result, dict)
    candidate = result["candidates"][0]
    candidate.update(
        {
            "operation": "update",
            "target_memory_id": "memory-1",
            "noop_reason": None,
            "candidate_key": candidate_key,
        }
    )
    result.update(
        {
            "memory_ids": ["memory-2"],
            "operation_results": [
                {
                    "candidate_key": candidate_key,
                    "requested_operation": "update",
                    "applied_operation": "update",
                    "outcome": "updated",
                    "memory_id": "memory-2",
                    "previous_memory_ids": ["memory-1"],
                    "deleted_memory_ids": [],
                    "target_memory_id": "memory-1",
                    "noop_reason": None,
                }
            ],
            "operation_counts": {
                "added": 0,
                "updated": 1,
                "deleted": 0,
                "noop": 0,
            },
            "memory_version": 10,
            "primary_wal_lsn": "1A/2B",
        }
    )
    client = mock_client(200, payload)

    job = await client.get_formation_job(str(payload["job_id"]))

    assert job.result is not None
    assert job.result.candidates[0].operation == "update"
    assert job.result.candidates[0].candidate_key == candidate_key
    assert job.result.operation_results[0].previous_memory_ids == ["memory-1"]
    assert job.result.operation_counts["updated"] == 1
    await client.close()


async def test_get_formation_job_rejects_non_contract_job_id() -> None:
    client = mock_client(200, FORMATION_JOB)
    with pytest.raises(ValueError, match="job_id"):
        await client.get_formation_job("frm_1")
    await client.close()


async def test_evaluate_action_returns_receipt_target() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/recall_for_action"
        return httpx.Response(
            200,
            json={
                "decision_id": "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
                "outcome": "abstain",
                "memories": [],
                "pending_confirmation_ids": [],
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    decision = await client.evaluate_action("caller-1", "book appointment")

    assert decision.outcome == "abstain"
    assert decision.decision_id == "54a81b8e-52bb-4e57-b4ac-ab78657e89d1"
    assert decision.memories == []
    await client.close()


async def test_report_execution_sends_required_idempotency_key() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["idempotency"] = request.headers["idempotency-key"]
        seen["body"] = request.content.decode()
        return httpx.Response(
            200,
            json={
                "decision_id": "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
                "outcome": "act",
                "receipt": {
                    "id": "7ea64cc8-b53e-47e8-819a-84baf550888a",
                    "decision_id": "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
                    "action_name": "appointment.book",
                    "status": "succeeded",
                    "policy_alignment": "aligned",
                    "external_ref": "appt-42",
                    "error_code": None,
                    "request_id": "req-receipt",
                    "created_at": "2026-08-19T00:00:00+00:00",
                },
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    response = await client.report_execution(
        "caller-1",
        "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
        "appointment.book",
        "succeeded",
        idempotency_key="receipt-request-0001",
        external_ref="appt-42",
        request_id="req-receipt",
    )

    assert seen["idempotency"] == "receipt-request-0001"
    assert json.loads(seen["body"])["external_ref"] == "appt-42"
    assert response.receipt.policy_alignment == "aligned"
    await client.close()


async def test_forget_sends_scoped_selector_and_idempotency_key() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = request.content.decode()
        seen["idempotency"] = request.headers["idempotency-key"]
        return httpx.Response(
            200,
            json={
                "mode": "memory",
                "deleted": 1,
                "verified": None,
                "request_id": "request-forget",
                "memory_version": 7,
                "primary_wal_lsn": "1A/2B",
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    result = await client.forget(
        "caller-1",
        memory_id="memory-1",
        idempotency_key="forget-request-0001",
    )

    assert seen["path"] == "/v1/forget"
    assert seen["idempotency"] == "forget-request-0001"
    assert json.loads(seen["body"])["memory_id"] == "memory-1"
    assert result.deleted == 1
    assert result.memory_version == 7
    await client.close()


async def test_forget_requires_partition_confirmation() -> None:
    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={})),
    )
    with pytest.raises(ValueError, match="confirmation=user_id"):
        await client.forget("caller-1", erase_partition=True)
    await client.close()


async def test_space_parameter_forwarded_on_core_methods() -> None:
    seen: list[tuple[str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        seen.append((request.url.path, body))
        if request.url.path == "/v1/remember":
            return httpx.Response(
                200,
                json={
                    "memory": MEMORY,
                    "memory_version": 1,
                    "primary_wal_lsn": "0/1",
                },
            )
        if request.url.path == "/v1/recall":
            return httpx.Response(
                200, json={"context": "team fact", "memories": [MEMORY]}
            )
        if request.url.path == "/v1/context":
            return httpx.Response(
                200,
                json={
                    "context": "team fact",
                    "memories": [MEMORY],
                    "working_memories": [],
                    "pending_confirmations": [],
                    "relations": [],
                    "experiential_memories": [],
                    "counts": {
                        "factual": 1,
                        "working": 0,
                        "pending_confirmations": 0,
                        "relations": 0,
                        "experiential": 0,
                    },
                    "truncated": False,
                    "omitted_counts": {},
                    "memory_pressure": False,
                    "eviction_candidates": [],
                },
            )
        return httpx.Response(
            200,
            json={
                "decision_id": "54a81b8e-52bb-4e57-b4ac-ab78657e89d1",
                "outcome": "act",
                "memories": [MEMORY],
                "pending_confirmation_ids": [],
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    await client.remember(
        "caller-1", "Use ruff for linting", source="user_stated", space="eng-standards"
    )
    await client.recall("caller-1", "linting", space="eng-standards")
    await client.get_context("caller-1", query="linting", space="eng-standards")
    await client.evaluate_action(
        "caller-1",
        "linting",
        entity="repo",
        attribute="linter",
        require_slot=True,
        space="eng-standards",
    )

    assert [path for path, _ in seen] == [
        "/v1/remember",
        "/v1/recall",
        "/v1/context",
        "/v1/recall_for_action",
    ]
    assert all(body["space"] == "eng-standards" for _, body in seen)

    with pytest.raises(ValueError, match="space"):
        await client.recall("caller-1", "q", space="INVALID SPACE!")
    await client.close()


async def test_import_and_export_memories() -> None:
    seen: list[tuple[str, dict[str, object], dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        seen.append((request.url.path, body, dict(request.headers)))
        if request.url.path == "/v1/memories/import":
            return httpx.Response(
                200,
                json={
                    "format_detected": "chatgpt",
                    "imported": 1,
                    "skipped": 0,
                    "dry_run": False,
                    "memory_ids": ["mem-1"],
                    "items_preview": [
                        {
                            "content": "Prefers Python 3.12",
                            "epistemic_source": "user_stated",
                            "confidence": 1.0,
                            "entity": None,
                            "attribute": None,
                            "action_relevant": False,
                            "confirmed": False,
                            "expires_at": None,
                        }
                    ],
                    "memory_version": 9,
                    "primary_wal_lsn": "1A/2B",
                },
            )
        return httpx.Response(
            200,
            json={
                "schema": "cmf/v1",
                "format": "cmf_v1",
                "user_id": "caller-1",
                "exported_at": "2026-12-12T00:00:00Z",
                "count": 1,
                "counts": {"factual": 1, "working": 0, "relations": 0},
                "jsonl": '{"schema":"cmf/v1","kind":"factual"}\n',
                "records": [
                    {
                        "schema": "cmf/v1",
                        "kind": "factual",
                        "id": "mem-1",
                        "content": "Prefers Python 3.12",
                        "epistemic_source": "user_stated",
                        "confidence": 1.0,
                        "entity": None,
                        "attribute": None,
                        "action_relevant": False,
                        "confirmed": False,
                        "created_at": "2026-12-12T00:00:00Z",
                        "expires_at": None,
                    }
                ],
            },
        )

    client = CloudClient(
        "http://127.0.0.1:8080",
        api_key="cdb_test",
        transport=httpx.MockTransport(handler),
    )
    imported = await client.import_memories(
        "caller-1",
        {"memories": [{"content": "Prefers Python 3.12"}]},
        format="chatgpt",
        ttl_seconds=3600,
        idempotency_key="import-batch-0001",
    )
    assert imported.format_detected == "chatgpt"
    assert imported.imported == 1
    assert imported.memory_ids == ["mem-1"]
    assert imported.items_preview[0].content == "Prefers Python 3.12"
    assert imported.memory_version == 9

    exported = await client.export_memories(
        "caller-1",
        format="cmf_v1",
        include_working=True,
        include_archived=False,
    )
    assert exported.schema == "cmf/v1"
    assert exported.count == 1
    assert exported.counts["factual"] == 1
    assert exported.records[0].id == "mem-1"

    assert seen[0][0] == "/v1/memories/import"
    assert seen[0][1]["ttl_seconds"] == 3600
    assert seen[0][2]["idempotency-key"] == "import-batch-0001"
    assert seen[1][0] == "/v1/memories/export"
    assert seen[1][1]["format"] == "cmf_v1"
    await client.close()
