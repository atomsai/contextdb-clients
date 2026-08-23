from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from conftest import json_export, run_response
from contextdb_memory_ci import MemoryCiClient
from contextdb_memory_ci.cli import main

TOKEN = "cbe_cli-secret"
JUNIT = (
    b'<testsuite name="suite_123" tests="1" failures="0" errors="0" '
    b'time="0.012"><properties>'
    b'<property name="suite_run_id" value="run_123"/>'
    b'<property name="suite_id" value="suite_123"/>'
    b'<property name="status" value="passed"/>'
    b'<property name="regression_status" value="unchanged"/>'
    b"</properties>"
    b'<testcase name="case_123" classname="suite_123" time="0.012"/>'
    b"</testsuite>"
)


def environment(**overrides: str) -> dict[str, str]:
    values = {
        "CONTEXTDB_EVAL_TOKEN": TOKEN,
        "CONTEXTDB_PROJECT_ID": "project_123",
        "CONTEXTDB_EVAL_SUITE_ID": "suite_123",
        "CONTEXTDB_EVAL_IDEMPOTENCY_KEY": "request-key-123",
    }
    values.update(overrides)
    return values


def factory_for(
    handler: Callable[[httpx.Request], httpx.Response],
) -> Callable[..., MemoryCiClient]:
    transport = httpx.MockTransport(handler)

    def factory(
        base_url: str,
        token: str,
        *,
        timeout: float,
    ) -> MemoryCiClient:
        return MemoryCiClient(
            base_url,
            token,
            timeout=timeout,
            transport=transport,
        )

    return factory


def test_happy_unchanged_polls_writes_exports_and_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    requests: list[httpx.Request] = []
    status_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal status_calls
        requests.append(request)
        if request.method == "POST" and request.url.path.endswith("/runs"):
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            assert request.headers["idempotency-key"] == "request-key-123"
            assert json.loads(request.content) == {}
            return httpx.Response(202, json=run_response(status="running"))
        if request.method == "GET" and request.url.path.endswith("/run_123"):
            status_calls += 1
            return httpx.Response(200, json=run_response())
        if request.url.path.endswith("/export/json"):
            return httpx.Response(200, json=json_export())
        if request.url.path.endswith("/export/junit"):
            return httpx.Response(200, content=JUNIT)
        raise AssertionError(f"unexpected route: {request.method} {request.url.path}")

    json_path = tmp_path / "result.json"
    junit_path = tmp_path / "result.xml"
    summary_path = tmp_path / "summary.md"
    exit_code = main(
        [
            "run",
            "--json-output",
            str(json_path),
            "--junit-output",
            str(junit_path),
            "--github-summary",
            "--poll-interval",
            "0.05",
        ],
        environ=environment(GITHUB_STEP_SUMMARY=str(summary_path)),
        client_factory=factory_for(handler),
        sleep=lambda seconds: None,
    )

    assert exit_code == 0
    assert status_calls == 1
    assert json.loads(json_path.read_bytes()) == json_export()
    assert junit_path.read_bytes() == JUNIT
    assert not list(tmp_path.glob(".*.tmp"))
    summary = summary_path.read_text()
    assert "run_123" in summary
    assert "project_123" in summary
    assert "suite_123" in summary
    assert "case_123" not in summary
    assert "query" not in summary
    captured = capsys.readouterr()
    assert "status=passed" in captured.out
    assert TOKEN not in captured.out + captured.err
    assert all(TOKEN not in str(request.url) for request in requests)


def test_regression_exits_one_and_still_fetches_exports(tmp_path: Path) -> None:
    exports: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/runs"):
            return httpx.Response(
                202,
                json=run_response(
                    status="passed",
                    regression_status="regressed",
                    terminal_reason="completed",
                ),
            )
        if request.url.path.endswith("/export/json"):
            exports.append("json")
            return httpx.Response(200, json=json_export())
        if request.url.path.endswith("/export/junit"):
            exports.append("junit")
            return httpx.Response(200, content=JUNIT)
        raise AssertionError("unexpected request")

    exit_code = main(
        [
            "run",
            "--json-output",
            str(tmp_path / "result.json"),
            "--junit-output",
            str(tmp_path / "result.xml"),
        ],
        environ=environment(),
        client_factory=factory_for(handler),
    )

    assert exit_code == 1
    assert exports == ["json", "junit"]


def test_deterministic_assertion_failure_exits_one() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202,
            json=run_response(
                status="failed",
                regression_status="unchanged",
                terminal_reason="assertion_failed",
            ),
        )

    assert (
        main(
            ["run"],
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == 1
    )


@pytest.mark.parametrize(
    ("allow", "expected"),
    [(False, 2), (True, 0)],
)
def test_no_baseline_policy(allow: bool, expected: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202,
            json=run_response(
                baseline_run_id=None,
                regression_status="no_baseline",
            ),
        )

    argv = ["run"]
    if allow:
        argv.append("--allow-no-baseline")
    assert (
        main(
            argv,
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == expected
    )


@pytest.mark.parametrize("status_code", [401, 500, 502, 503, 504])
def test_api_and_server_failures_exit_two(status_code: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={
                "code": "service_unavailable",
                "message": "bounded failure",
                "request_id": "request_123",
            },
        )

    assert (
        main(
            ["run"],
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == 2
    )


def test_transport_failure_exits_two_without_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network detail", request=request)

    assert (
        main(
            ["run"],
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == 2
    )
    captured = capsys.readouterr()
    assert "transport error" in captured.err
    assert "Traceback" not in captured.err


def test_configuration_failure_exits_two_without_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert (
        main(
            ["run", "--base-url", "https://user@api.contextdb.ai"],
            environ=environment(),
        )
        == 2
    )
    captured = capsys.readouterr()
    assert "configuration error" in captured.err
    assert "Traceback" not in captured.err
    assert TOKEN not in captured.err


@pytest.mark.parametrize(
    "body",
    [
        b"not-json",
        json.dumps(run_response(status="future_status")).encode(),
    ],
)
def test_malformed_or_unknown_response_exits_two(body: bytes) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=body)

    assert (
        main(
            ["run"],
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == 2
    )


class Clock:
    def __init__(self) -> None:
        self.value = 0.0

    def monotonic(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.value += seconds


@pytest.mark.parametrize(
    ("no_cancel", "expected_cancels"),
    [(False, 1), (True, 0)],
)
def test_timeout_cancel_policy(no_cancel: bool, expected_cancels: int) -> None:
    cancels = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal cancels
        if request.url.path.endswith("/cancel"):
            cancels += 1
            return httpx.Response(
                202,
                json=run_response(status="cancelling"),
            )
        if request.url.path.endswith("/runs"):
            return httpx.Response(202, json=run_response(status="running"))
        return httpx.Response(200, json=run_response(status="running"))

    argv = [
        "run",
        "--timeout-seconds",
        "1",
        "--poll-interval",
        "0.5",
    ]
    if no_cancel:
        argv.append("--no-cancel-on-timeout")
    clock = Clock()
    exit_code = main(
        argv,
        environ=environment(),
        client_factory=factory_for(handler),
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )

    assert exit_code == 2
    assert cancels == expected_cancels


def test_keyboard_interrupt_requests_cancel() -> None:
    cancels = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal cancels
        if request.url.path.endswith("/cancel"):
            cancels += 1
            return httpx.Response(
                202,
                json=run_response(status="cancelling"),
            )
        return httpx.Response(202, json=run_response(status="running"))

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    exit_code = main(
        ["run"],
        environ=environment(),
        client_factory=factory_for(handler),
        sleep=interrupt,
    )

    assert exit_code == 2
    assert cancels == 1


def test_github_idempotency_key_is_stable() -> None:
    keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        keys.append(request.headers["idempotency-key"])
        return httpx.Response(202, json=run_response())

    env = environment(
        GITHUB_RUN_ID="12345",
        GITHUB_RUN_ATTEMPT="2",
    )
    del env["CONTEXTDB_EVAL_IDEMPOTENCY_KEY"]
    for _ in range(2):
        assert (
            main(
                ["run"],
                environ=env,
                client_factory=factory_for(handler),
            )
            == 0
        )
    material = "12345\0" "2\0" "suite_123".encode()
    expected = f"github-{hashlib.sha256(material).hexdigest()[:48]}"
    assert keys == [expected, expected]


def test_local_idempotency_key_is_printed_for_reuse(
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen_key = ""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_key
        seen_key = request.headers["idempotency-key"]
        return httpx.Response(202, json=run_response())

    env = environment()
    del env["CONTEXTDB_EVAL_IDEMPOTENCY_KEY"]
    generated = uuid.UUID("12345678-1234-5678-1234-567812345678")
    exit_code = main(
        ["run"],
        environ=env,
        client_factory=factory_for(handler),
        uuid_factory=lambda: generated,
    )

    assert exit_code == 0
    expected = "local-12345678123456781234567812345678"
    assert seen_key == expected
    assert capsys.readouterr().err.splitlines()[0] == expected


def test_token_never_appears_in_cli_error_streams(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={
                "code": "unauthenticated",
                "message": f"server accidentally echoed {TOKEN}",
            },
        )

    assert (
        main(
            ["run"],
            environ=environment(),
            client_factory=factory_for(handler),
        )
        == 2
    )
    captured = capsys.readouterr()
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err


def test_argparse_errors_redact_token_like_values(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(
            [
                "run",
                "--token",
                TOKEN,
                "--timeout-seconds",
                TOKEN,
            ],
            environ=environment(),
        )
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err
    assert "<redacted>" in captured.err


def test_invalid_export_does_not_replace_existing_atomic_output(
    tmp_path: Path,
) -> None:
    output = tmp_path / "result.json"
    output.write_text("existing")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/runs"):
            return httpx.Response(
                202,
                json=run_response(
                    status="failed",
                    terminal_reason="assertion_failed",
                ),
            )
        return httpx.Response(
            200,
            json={"schema_version": 1, "cases": [], "query": "private"},
        )

    exit_code = main(
        ["run", "--json-output", str(output)],
        environ=environment(),
        client_factory=factory_for(handler),
    )

    assert exit_code == 2
    assert output.read_text() == "existing"
    assert not list(tmp_path.glob(".*.tmp"))
