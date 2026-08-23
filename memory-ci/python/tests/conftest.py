from __future__ import annotations

from typing import Any


def run_payload(
    *,
    status: str = "passed",
    regression_status: str = "unchanged",
    run_id: str = "run_123",
    project_id: str = "project_123",
    suite_id: str = "suite_123",
    baseline_run_id: str | None = "run_baseline",
    terminal_reason: str | None = "completed",
) -> dict[str, Any]:
    terminal = status in {"passed", "failed", "error", "cancelled"}
    passed = 1 if status == "passed" else 0
    failed = 1 if status == "failed" else 0
    error = 1 if status == "error" else 0
    cancelled = 1 if status == "cancelled" else 0
    running = 0 if terminal else 1
    completed = 1 if terminal else 0
    return {
        "id": run_id,
        "suite_id": suite_id,
        "baseline_run_id": baseline_run_id,
        "project_id": project_id,
        "status": status,
        "regression_status": regression_status,
        "counts": {
            "total": 1,
            "queued": 0,
            "running": running,
            "passed": passed,
            "failed": failed,
            "error": error,
            "cancelled": cancelled,
        },
        "progress": {"completed": completed, "total": 1},
        "terminal_reason": terminal_reason if terminal else None,
        "limits": {
            "max_cases": 50,
            "max_concurrency": 4,
            "wall_clock_seconds": 60.0,
            "case_timeout_seconds": 15.0,
            "max_case_result_bytes": 32_768,
            "max_result_bytes": 2_097_152,
        },
        "created_at": "2026-08-23T08:00:00Z",
        "started_at": "2026-08-23T08:00:01Z",
        "completed_at": "2026-08-23T08:00:02Z" if terminal else None,
        "available_at": "2026-08-23T08:00:00Z",
        "deadline_at": "2026-08-23T08:10:00Z",
    }


def json_export() -> dict[str, Any]:
    digest = "a" * 64
    return {
        "schema_version": 1,
        "suite_run_id": "run_123",
        "suite_id": "suite_123",
        "status": "passed",
        "regression_status": "unchanged",
        "baseline_run_id": "run_baseline",
        "summary": {
            "total": 1,
            "passed": 1,
            "failed": 0,
            "error": 0,
            "queued": 0,
            "running": 0,
        },
        "limits": {
            "max_cases": 50,
            "max_concurrency": 4,
            "wall_clock_seconds": 60.0,
            "case_timeout_seconds": 15.0,
            "max_case_result_bytes": 32_768,
            "max_result_bytes": 2_097_152,
        },
        "terminal_reason": "completed",
        "created_at": "2026-08-23T08:00:00Z",
        "started_at": "2026-08-23T08:00:01Z",
        "completed_at": "2026-08-23T08:00:02Z",
        "cases": [
            {
                "case_id": "case_123",
                "snapshot_hash": digest,
                "status": "passed",
                "attempts": 1,
                "latency_ms": 12,
                "failure_codes": [],
                "error_code": None,
                "evidence_ids": ["evidence_123"],
                "evidence_hashes": [f"sha256:{digest}"],
                "actual_outcome": "act",
                "comparison": {
                    "status": "unchanged",
                    "case_status": {
                        "change": "unchanged",
                        "baseline": "passed",
                        "current": "passed",
                    },
                    "evidence_ids": {
                        "change": "unchanged",
                        "added": [],
                        "removed": [],
                    },
                    "action_outcome": {
                        "change": "unchanged",
                        "baseline": "act",
                        "current": "act",
                    },
                },
            }
        ],
    }


def run_response(**kwargs: Any) -> dict[str, Any]:
    return {"suite_run": run_payload(**kwargs)}
