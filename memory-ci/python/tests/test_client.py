from __future__ import annotations

import json

import httpx
import pytest

from conftest import json_export, run_payload, run_response
from contextdb_memory_ci import (
    ApiError,
    ConfigError,
    MalformedResponseError,
    MemoryCiClient,
    ResponseTooLargeError,
)
from contextdb_memory_ci.client import (
    EXPORT_RESPONSE_CAP,
    STATUS_RESPONSE_CAP,
)

TOKEN = "cbe_test-token"


def client_for(
    handler: httpx.MockTransport,
    *,
    base_url: str = "https://api.contextdb.ai",
    token: str = TOKEN,
) -> MemoryCiClient:
    return MemoryCiClient(base_url, token, transport=handler)


def test_create_run_sends_auth_idempotency_and_omits_baseline() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["query"] = request.url.query
        seen["authorization"] = request.headers["authorization"]
        seen["idempotency"] = request.headers["idempotency-key"]
        seen["body"] = json.loads(request.content)
        seen["token_headers"] = [
            name
            for name, value in request.headers.items()
            if TOKEN in value
        ]
        return httpx.Response(202, json=run_response(status="running"))

    with client_for(httpx.MockTransport(handler)) as client:
        run = client.create_run(
            "project_123",
            "suite_123",
            idempotency_key="request-key-123",
        )

    assert run.id == "run_123"
    assert seen == {
        "method": "POST",
        "path": "/evals/v1/projects/project_123/suites/suite_123/runs",
        "query": b"",
        "authorization": f"Bearer {TOKEN}",
        "idempotency": "request-key-123",
        "body": {},
        "token_headers": ["authorization"],
    }


def test_create_run_includes_explicit_baseline() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == {"baseline_run_id": "run_explicit"}
        return httpx.Response(
            202,
            json=run_response(
                status="running",
                baseline_run_id="run_explicit",
            ),
        )

    with client_for(httpx.MockTransport(handler)) as client:
        client.create_run(
            "project_123",
            "suite_123",
            idempotency_key="request-key-123",
            baseline_run_id="run_explicit",
        )


def test_validated_path_segments_are_percent_encoded() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.raw_path == (
            b"/evals/v1/projects/project%3A123/suites/suite%3A123/runs"
        )
        return httpx.Response(
            202,
            json=run_response(
                status="running",
                project_id="project:123",
                suite_id="suite:123",
            ),
        )

    with client_for(httpx.MockTransport(handler)) as client:
        client.create_run(
            "project:123",
            "suite:123",
            idempotency_key="request:key:123",
        )


@pytest.mark.parametrize(
    "base_url",
    [
        "ftp://api.contextdb.ai",
        "https://user@api.contextdb.ai",
        "https://api.contextdb.ai?token=x",
        "https://api.contextdb.ai#fragment",
        "https://api contextdb.ai",
        "https:///missing-host",
    ],
)
def test_base_url_validation_rejects_unsafe_urls(base_url: str) -> None:
    with pytest.raises(ConfigError):
        MemoryCiClient(base_url, TOKEN)


@pytest.mark.parametrize(
    "token",
    ["not-an-eval-token", "cbe_", "cbe_has space", "cbe_\nheader"],
)
def test_token_validation_rejects_malformed_tokens(token: str) -> None:
    with pytest.raises(ConfigError, match="cbe_"):
        MemoryCiClient("https://api.contextdb.ai", token)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("project", "../project"),
        ("project", TOKEN),
        ("suite", "suite/escape"),
        ("run", "run?query"),
        ("key", "short"),
    ],
)
def test_ids_are_validated_before_url_construction(
    field: str,
    value: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("unsafe input reached transport")

    with client_for(httpx.MockTransport(handler)) as client:
        with pytest.raises(ConfigError):
            if field == "project":
                client.create_run(
                    value,
                    "suite_123",
                    idempotency_key="request-key-123",
                )
            elif field == "suite":
                client.create_run(
                    "project_123",
                    value,
                    idempotency_key="request-key-123",
                )
            elif field == "run":
                client.get_run("project_123", value)
            else:
                client.create_run(
                    "project_123",
                    "suite_123",
                    idempotency_key=value,
                )


def test_unknown_status_enum_fails_closed() -> None:
    body = run_payload()
    body["status"] = "mystery"

    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"suite_run": body})
        )
    ) as client:
        with pytest.raises(MalformedResponseError, match="enum"):
            client.get_run("project_123", "run_123")


def test_unknown_status_field_fails_closed() -> None:
    body = run_payload()
    body["case_name"] = "must not cross the public boundary"

    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"suite_run": body})
        )
    ) as client:
        with pytest.raises(MalformedResponseError, match="unexpected"):
            client.get_run("project_123", "run_123")


def test_non_rfc3339_timestamp_fails_closed() -> None:
    body = run_payload()
    body["created_at"] = "20260823T080000Z"

    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"suite_run": body})
        )
    ) as client:
        with pytest.raises(MalformedResponseError, match="timestamp"):
            client.get_run("project_123", "run_123")


def test_invalid_json_fails_closed() -> None:
    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"{not-json")
        )
    ) as client:
        with pytest.raises(MalformedResponseError, match="valid JSON"):
            client.get_run("project_123", "run_123")


def test_duplicate_json_keys_fail_closed() -> None:
    duplicate = b'{"id":"run_123","id":"run_456"}'
    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, content=duplicate)
        )
    ) as client:
        with pytest.raises(MalformedResponseError, match="valid JSON"):
            client.get_run("project_123", "run_123")


def test_api_error_is_typed_and_does_not_echo_server_message() -> None:
    secret = TOKEN
    body = {
        "code": "unauthenticated",
        "message": f"do not echo {secret}",
        "request_id": "request_123",
    }
    with client_for(
        httpx.MockTransport(lambda request: httpx.Response(401, json=body))
    ) as client:
        with pytest.raises(ApiError) as exc_info:
            client.get_run("project_123", "run_123")
    error = exc_info.value
    assert error.status_code == 401
    assert error.code == "unauthenticated"
    assert error.request_id == "request_123"
    assert secret not in str(error)


def test_api_error_rejects_credential_shaped_safe_fields() -> None:
    body = {
        "code": "cbe_secretvalue",
        "message": "bounded",
        "request_id": TOKEN,
    }
    with client_for(
        httpx.MockTransport(lambda request: httpx.Response(401, json=body))
    ) as client:
        with pytest.raises(ApiError) as exc_info:
            client.get_run("project_123", "run_123")
    assert exc_info.value.code == "http_error"
    assert exc_info.value.request_id is None
    assert TOKEN not in str(exc_info.value)


def test_status_response_cap_is_enforced() -> None:
    oversized = b"x" * (STATUS_RESPONSE_CAP + 1)
    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, content=oversized)
        )
    ) as client:
        with pytest.raises(ResponseTooLargeError):
            client.get_run("project_123", "run_123")


def test_export_response_cap_is_enforced() -> None:
    oversized = b"x" * (EXPORT_RESPONSE_CAP + 1)
    with client_for(
        httpx.MockTransport(
            lambda request: httpx.Response(200, content=oversized)
        )
    ) as client:
        with pytest.raises(ResponseTooLargeError):
            client.export_run("project_123", "run_123", "json")


def test_json_export_accepts_safe_schema_and_rejects_content() -> None:
    safe = json_export()
    responses = [
        httpx.Response(200, json=safe),
        httpx.Response(
            200,
            json={
                "schema_version": 1,
                "cases": [
                    {
                        **safe["cases"][0],
                        "query": "private content",
                    }
                ],
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    with client_for(httpx.MockTransport(handler)) as client:
        assert json.loads(client.export_run("project_123", "run_123", "json")) == safe
        with pytest.raises(MalformedResponseError, match="unexpected"):
            client.export_run("project_123", "run_123", "json")


def test_junit_export_accepts_codes_and_rejects_text_payloads() -> None:
    responses = [
        httpx.Response(
            200,
            content=(
                b'<testsuite name="suite_123" tests="1" failures="1" '
                b'errors="0" time="0.012"><properties>'
                b'<property name="suite_run_id" value="run_123"/>'
                b'<property name="suite_id" value="suite_123"/>'
                b'<property name="status" value="failed"/>'
                b'<property name="regression_status" value="unchanged"/>'
                b"</properties>"
                b'<testcase name="case_123" classname="suite_123" time="0.012">'
                b'<failure type="deterministic_assertion" '
                b'message="deterministic assertion failed">'
                b"must_return_missing</failure>"
                b"</testcase></testsuite>"
            ),
        ),
        httpx.Response(
            200,
            content=(
                b'<testsuite name="suite_123" tests="1" failures="0" '
                b'errors="0" time="0.012">'
                b'<testcase name="case_123" classname="suite_123" time="0.012">'
                b"raw failure text</testcase>"
                b"</testsuite>"
            ),
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    with client_for(httpx.MockTransport(handler)) as client:
        assert client.export_run("project_123", "run_123", "junit").startswith(
            b"<testsuite"
        )
        with pytest.raises(MalformedResponseError, match="text payload"):
            client.export_run("project_123", "run_123", "junit")
