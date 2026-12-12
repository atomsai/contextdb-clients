"""Exact public contract checks for the mirrored Cloud data plane."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml

CONTRACT = Path(__file__).resolve().parents[2] / "openapi" / "v1alpha.yaml"
CONTRACT_JSON = Path(__file__).resolve().parents[2] / "openapi" / "v1alpha.json"
SOURCE_CONTRACT_SHA256 = (
    "7cbb79150cf25619d74b8f92d21ba2738c919ccad1ac6438f8b755ffa0b61f9a"
)
ALPHA_PATHS = {
    "/.well-known/contextdb-audit-keys.json": {"get"},
    "/.well-known/oauth-authorization-server": {"get"},
    "/.well-known/oauth-protected-resource": {"get"},
    "/.well-known/oauth-protected-resource/mcp": {"get"},
    "/.well-known/openai-apps-challenge": {"get"},
    "/health": {"get"},
    "/ready": {"get"},
    "/oauth/register": {"post"},
    "/oauth/revoke": {"post"},
    "/oauth/token": {"post"},
    "/v1/remember": {"post"},
    "/v1/remember_many": {"post"},
    "/v1/evolve": {"post"},
    "/v1/extract_memories": {"post"},
    "/v1/formation/jobs": {"post"},
    "/v1/formation/jobs/{job_id}": {"get"},
    "/v1/recall": {"post"},
    "/v1/recall_for_action": {"post"},
    "/v1/pending_confirmations": {"get", "post"},
    "/v1/confirm": {"post"},
    "/v1/forget": {"post"},
    "/v1/receipts": {"post"},
    "/v1/context": {"post"},
    "/v1/working/push": {"post"},
    "/v1/working/replace": {"post"},
    "/v1/working/list": {"post"},
    "/v1/working/clear": {"post"},
    "/v1/relations": {"post"},
    "/v1/relations/list": {"post"},
    "/v1/experience/trajectory": {"post"},
    "/v1/experience/reflection": {"post"},
    "/v1/experience/recall": {"post"},
    "/v1/memories/import": {"post"},
    "/v1/memories/export": {"post"},
    "/v1/memories/list": {"post"},
    "/v1/timeline": {"post"},
    "/mcp": {"post"},
}


def _load() -> dict[str, Any]:
    parsed = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    return parsed


def test_openapi_is_the_exact_staging_contract_artifact() -> None:
    assert hashlib.sha256(CONTRACT.read_bytes()).hexdigest() == (
        SOURCE_CONTRACT_SHA256
    )


def test_contract_lists_exactly_the_public_alpha_paths() -> None:
    spec = _load()
    assert {
        path: set(operations)
        for path, operations in spec["paths"].items()
    } == ALPHA_PATHS


def test_evolve_path_requires_idempotency_and_strict_closed_schemas() -> None:
    spec = _load()
    evolve = spec["paths"]["/v1/evolve"]["post"]
    assert evolve["parameters"] == [
        {"$ref": "#/components/parameters/RequiredIdempotencyKey"}
    ]
    assert evolve["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/EvolveRequest"
    }
    assert evolve["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/EvolveResponse"
    }

    schemas = spec["components"]["schemas"]
    assert schemas["EvolutionOperation"]["enum"] == [
        "add",
        "update",
        "delete",
        "noop",
    ]
    request = schemas["EvolveRequest"]
    assert request["required"] == ["user_id", "operation"]
    assert request["additionalProperties"] is False
    assert {
        "content",
        "source",
        "confidence",
        "action_relevant",
        "entity",
        "attribute",
        "target_memory_id",
        "metadata",
        "noop_reason",
    } < set(request["properties"])

    response = schemas["EvolveResponse"]
    assert set(response["required"]) == {
        "requested_operation",
        "applied_operation",
        "outcome",
        "memory",
        "previous_memory_ids",
        "deleted_memory_ids",
        "noop_reason",
        "memory_version",
        "primary_wal_lsn",
        "request_id",
    }
    assert response["additionalProperties"] is False


def test_formation_contract_exposes_operations_keys_results_and_counts() -> None:
    schemas = _load()["components"]["schemas"]
    candidate_fields = {
        "operation",
        "target_memory_id",
        "noop_reason",
        "candidate_key",
    }
    result_fields = {
        "operation_results",
        "operation_counts",
        "memory_ids",
        "memory_version",
        "primary_wal_lsn",
    }

    assert candidate_fields <= set(schemas["FormationCandidate"]["required"])
    assert candidate_fields <= set(
        schemas["FormationCandidateReview"]["required"]
    )
    assert result_fields <= set(schemas["FormationResponse"]["required"])
    assert {"operation_results", "operation_counts"} <= set(
        schemas["FormationJobResult"]["required"]
    )
    assert schemas["FormationOperationCounts"]["required"] == [
        "added",
        "updated",
        "deleted",
        "noop",
    ]
    operation_result = schemas["FormationOperationResult"]
    assert operation_result["additionalProperties"] is False
    assert {
        "requested_operation",
        "applied_operation",
        "outcome",
        "previous_memory_ids",
        "deleted_memory_ids",
    } <= set(operation_result["required"])


def test_contract_exposes_spaces_portability_and_json_mirror() -> None:
    import json

    spec = _load()
    assert json.loads(CONTRACT_JSON.read_text(encoding="utf-8")) == spec

    schemas = spec["components"]["schemas"]
    for schema_name in (
        "RememberRequest",
        "RecallRequest",
        "RecallForActionRequest",
        "ContextRequest",
    ):
        assert "space" in schemas[schema_name]["properties"]

    import_op = spec["paths"]["/v1/memories/import"]["post"]
    assert "x-payment-info" in import_op
    assert import_op["operationId"] == "importMemories"
    export_op = spec["paths"]["/v1/memories/export"]["post"]
    assert export_op["operationId"] == "exportMemories"
