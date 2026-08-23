from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CONTRACT_PATH = (
    Path(__file__).resolve().parents[3] / "openapi" / "evals-v1.yaml"
)
EXPECTED_OPERATIONS = {
    (
        "/evals/v1/projects/{project_id}/suites/{suite_id}/runs",
        "post",
    ),
    ("/evals/v1/projects/{project_id}/runs/{run_id}", "get"),
    ("/evals/v1/projects/{project_id}/runs/{run_id}/cancel", "post"),
    (
        "/evals/v1/projects/{project_id}/runs/{run_id}/export/{format}",
        "get",
    ),
}
STATUS_FIELDS = {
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


def load_contract() -> dict[str, Any]:
    return yaml.safe_load(CONTRACT_PATH.read_text())


def test_path_and_method_allowlist_is_exact() -> None:
    contract = load_contract()
    operations = {
        (path, method)
        for path, path_item in contract["paths"].items()
        for method in path_item
        if method
        in {
            "get",
            "put",
            "post",
            "delete",
            "options",
            "head",
            "patch",
            "trace",
        }
    }
    assert operations == EXPECTED_OPERATIONS


def test_contract_exposes_only_safe_status_and_export_fields() -> None:
    schemas = load_contract()["components"]["schemas"]
    status = schemas["RunStatus"]
    assert status["additionalProperties"] is False
    assert set(status["required"]) == STATUS_FIELDS
    assert set(status["properties"]) == STATUS_FIELDS
    envelope = schemas["RunStatusResponse"]
    assert envelope["additionalProperties"] is False
    assert envelope["required"] == ["suite_run"]

    export = schemas["JsonExport"]
    assert export["additionalProperties"] is False
    assert export["properties"]["schema_version"]["const"] == 1
    export_case = schemas["ExportCase"]
    assert export_case["additionalProperties"] is False
    assert set(export_case["properties"]) == {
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
    serialized = yaml.safe_dump(status).lower()
    for forbidden in (
        "name",
        "query",
        "assertion",
        "content",
        "raw_failure",
        "case_details",
    ):
        assert forbidden not in serialized


def test_auth_idempotency_and_enums_are_bounded() -> None:
    contract = load_contract()
    components = contract["components"]
    auth = components["securitySchemes"]["EvaluationToken"]
    assert auth["type"] == "http"
    assert auth["scheme"] == "bearer"
    assert auth["bearerFormat"] == "cbe_"
    assert auth["x-token-pattern"].startswith("^cbe_")

    key = components["parameters"]["IdempotencyKey"]
    assert key["required"] is True
    assert key["schema"]["minLength"] == 8
    assert key["schema"]["maxLength"] == 128

    schemas = components["schemas"]
    assert schemas["RunState"]["enum"] == [
        "queued",
        "running",
        "retry_wait",
        "cancelling",
        "passed",
        "failed",
        "error",
        "cancelled",
    ]
    assert schemas["RegressionState"]["enum"] == [
        "no_baseline",
        "unchanged",
        "regressed",
    ]
    assert components["parameters"]["ExportFormat"]["schema"]["enum"] == [
        "json",
        "junit",
    ]


def test_operations_document_expected_error_classes() -> None:
    contract = load_contract()
    required_errors = {
        "400",
        "401",
        "404",
        "409",
        "413",
        "429",
        "500",
        "502",
        "503",
        "504",
    }
    for path_item in contract["paths"].values():
        for method, operation in path_item.items():
            if method not in {"get", "post"}:
                continue
            assert required_errors <= set(operation["responses"])


def test_descriptions_keep_hosted_implementation_private() -> None:
    contract = load_contract()
    descriptions = [contract["info"]["description"]]
    for path_item in contract["paths"].values():
        for method, operation in path_item.items():
            if method in {"get", "post"}:
                descriptions.append(operation.get("description", ""))
    text = "\n".join(descriptions).lower()
    assert "hosted implementation remains private" in text
    for forbidden_claim in (
        "public server implementation",
        "open source server",
        "open-source server",
        "server implementation is included",
        "hosted implementation is public",
    ):
        assert forbidden_claim not in text
