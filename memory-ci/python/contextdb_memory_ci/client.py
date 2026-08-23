"""Thin synchronous transport for the public Memory CI API."""

from __future__ import annotations

import json
import math
import re
from contextlib import AbstractContextManager
from types import TracebackType
from typing import Mapping, cast
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx

from contextdb_memory_ci.errors import (
    ApiError,
    ConfigError,
    MalformedResponseError,
    ResponseTooLargeError,
    TransportError,
)
from contextdb_memory_ci.models import (
    ExportFormat,
    MemoryCiRun,
    SAFE_CODE_PATTERN,
    SAFE_ID_PATTERN,
    validate_idempotency_key,
    validate_json_export,
    validate_safe_id,
    validate_token,
)

DEFAULT_BASE_URL = "https://api.contextdb.ai"
STATUS_RESPONSE_CAP = 256 * 1024
EXPORT_RESPONSE_CAP = 2 * 1024 * 1024
_JUNIT_TAGS = frozenset(
    {
        "testsuite",
        "properties",
        "property",
        "testcase",
        "failure",
        "error",
    }
)
_JUNIT_INTEGER_PATTERN = re.compile(r"^(?:0|[1-9][0-9]{0,5})$")
_JUNIT_SECONDS_PATTERN = re.compile(r"^[0-9]{1,5}(?:\.[0-9]{1,3})?$")


def validate_base_url(value: str) -> str:
    """Return a normalized HTTP(S) base URL without secret-bearing components."""
    if not isinstance(value, str) or not value or len(value) > 2_048:
        raise ConfigError("base URL must be a bounded HTTP(S) URL")
    if "?" in value or "#" in value:
        raise ConfigError("base URL cannot contain a query or fragment")
    if any(
        character.isspace()
        or ord(character) < 0x20
        or ord(character) == 0x7F
        for character in value
    ):
        raise ConfigError(
            "base URL cannot contain whitespace or control characters"
        )
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        raise ConfigError("base URL is malformed") from None
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.netloc
        or hostname is None
    ):
        raise ConfigError("base URL must use http or https and include a host")
    if parsed.username is not None or parsed.password is not None:
        raise ConfigError("base URL cannot contain credentials")
    normalized_path = parsed.path.rstrip("/")
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc,
            normalized_path,
            "",
            "",
        )
    )


class MemoryCiClient(AbstractContextManager["MemoryCiClient"]):
    """Synchronous client for safe Memory CI run transport and exports."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = validate_base_url(base_url)
        valid_token = validate_token(token)
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or not 0.1 <= timeout <= 300.0
        ):
            raise ConfigError("HTTP timeout must be between 0.1 and 300 seconds")
        self._http = httpx.Client(
            headers={
                "Authorization": f"Bearer {valid_token}",
                "User-Agent": "contextdb-memory-ci/0.1.0a1",
            },
            timeout=float(timeout),
            transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> MemoryCiClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def create_run(
        self,
        project_id: str,
        suite_id: str,
        *,
        idempotency_key: str,
        baseline_run_id: str | None = None,
    ) -> MemoryCiRun:
        project = validate_safe_id(project_id, "project ID")
        suite = validate_safe_id(suite_id, "suite ID")
        key = validate_idempotency_key(idempotency_key)
        body: dict[str, object] = {}
        if baseline_run_id is not None:
            body["baseline_run_id"] = validate_safe_id(
                baseline_run_id, "baseline run ID"
            )
        raw = self._request_bytes(
            "POST",
            self._url(
                "evals",
                "v1",
                "projects",
                project,
                "suites",
                suite,
                "runs",
            ),
            expected_statuses=frozenset({202}),
            cap=STATUS_RESPONSE_CAP,
            json_body=body,
            headers={"Idempotency-Key": key},
        )
        run = self._parse_run(raw)
        if run.project_id != project or run.suite_id != suite:
            raise MalformedResponseError(
                "created run does not match the requested project and suite"
            )
        return run

    def get_run(self, project_id: str, run_id: str) -> MemoryCiRun:
        project = validate_safe_id(project_id, "project ID")
        run_identifier = validate_safe_id(run_id, "run ID")
        raw = self._request_bytes(
            "GET",
            self._url(
                "evals",
                "v1",
                "projects",
                project,
                "runs",
                run_identifier,
            ),
            expected_statuses=frozenset({200}),
            cap=STATUS_RESPONSE_CAP,
        )
        run = self._parse_run(raw)
        if run.project_id != project or run.id != run_identifier:
            raise MalformedResponseError(
                "run status does not match the requested project and run"
            )
        return run

    def cancel_run(self, project_id: str, run_id: str) -> MemoryCiRun:
        project = validate_safe_id(project_id, "project ID")
        run_identifier = validate_safe_id(run_id, "run ID")
        raw = self._request_bytes(
            "POST",
            self._url(
                "evals",
                "v1",
                "projects",
                project,
                "runs",
                run_identifier,
                "cancel",
            ),
            expected_statuses=frozenset({202}),
            cap=STATUS_RESPONSE_CAP,
        )
        run = self._parse_run(raw)
        if run.project_id != project or run.id != run_identifier:
            raise MalformedResponseError(
                "cancel response does not match the requested project and run"
            )
        return run

    def export_run(
        self,
        project_id: str,
        run_id: str,
        export_format: ExportFormat | str,
    ) -> bytes:
        project = validate_safe_id(project_id, "project ID")
        run_identifier = validate_safe_id(run_id, "run ID")
        try:
            selected_format = ExportFormat(export_format)
        except ValueError:
            raise ConfigError("export format must be json or junit") from None
        raw = self._request_bytes(
            "GET",
            self._url(
                "evals",
                "v1",
                "projects",
                project,
                "runs",
                run_identifier,
                "export",
                selected_format.value,
            ),
            expected_statuses=frozenset({200}),
            cap=EXPORT_RESPONSE_CAP,
        )
        if selected_format is ExportFormat.JSON:
            validate_json_export(_decode_json(raw, "JSON export"))
        else:
            _validate_junit(raw)
        return raw

    def _url(self, *segments: str) -> str:
        encoded = "/".join(quote(segment, safe="") for segment in segments)
        return f"{self._base_url}/{encoded}"

    def _request_bytes(
        self,
        method: str,
        url: str,
        *,
        expected_statuses: frozenset[int],
        cap: int,
        json_body: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> bytes:
        try:
            if json_body is None:
                request = self._http.stream(
                    method,
                    url,
                    headers=headers,
                )
            else:
                request = self._http.stream(
                    method,
                    url,
                    json=dict(json_body),
                    headers=headers,
                )
            with request as response:
                body = _read_capped(response, cap)
        except httpx.HTTPError:
            raise TransportError("HTTP transport failed") from None

        if response.status_code not in expected_statuses:
            raise _api_error(response.status_code, body)
        return body

    @staticmethod
    def _parse_run(raw: bytes) -> MemoryCiRun:
        value = _decode_json(raw, "run status")
        if not isinstance(value, dict):
            raise MalformedResponseError("run status must be a JSON object")
        envelope = cast(Mapping[str, object], value)
        if set(envelope) != {"suite_run"}:
            raise MalformedResponseError(
                "run status envelope has missing or unexpected fields"
            )
        suite_run = envelope["suite_run"]
        if not isinstance(suite_run, dict):
            raise MalformedResponseError("suite_run must be a JSON object")
        return MemoryCiRun.from_dict(cast(Mapping[str, object], suite_run))


def _read_capped(response: httpx.Response, cap: int) -> bytes:
    content_length = response.headers.get("Content-Length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError:
            raise MalformedResponseError("response Content-Length is invalid") from None
        if declared_length < 0:
            raise MalformedResponseError("response Content-Length is invalid")
        if declared_length > cap:
            raise ResponseTooLargeError("response exceeded the client size cap")

    body = bytearray()
    for chunk in response.iter_bytes():
        if len(body) + len(chunk) > cap:
            raise ResponseTooLargeError("response exceeded the client size cap")
        body.extend(chunk)
    return bytes(body)


def _decode_json(raw: bytes, label: str) -> object:
    try:
        text = raw.decode("utf-8", errors="strict")
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise MalformedResponseError(f"{label} is not valid JSON") from None
    return cast(object, value)


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise json.JSONDecodeError("duplicate object key", key, 0)
        result[key] = value
    return result


def _reject_json_constant(value: str) -> object:
    raise json.JSONDecodeError("non-finite JSON number", value, 0)


def _api_error(status_code: int, raw: bytes) -> ApiError:
    code = "http_error"
    request_id: str | None = None
    try:
        value = _decode_json(raw, "error response")
    except MalformedResponseError:
        return ApiError(status_code, code)
    if isinstance(value, dict):
        raw_code = value.get("code")
        if isinstance(raw_code, str) and _is_safe_code(raw_code):
            code = raw_code
        raw_request_id = value.get("request_id")
        if (
            isinstance(raw_request_id, str)
            and _is_safe_public_id(raw_request_id)
        ):
            request_id = raw_request_id
    return ApiError(status_code, code, request_id)


def _validate_junit(raw: bytes) -> None:
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise MalformedResponseError("JUnit export contains forbidden XML declarations")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise MalformedResponseError("JUnit export is not well-formed XML") from None
    if root.tag != "testsuite":
        raise MalformedResponseError("JUnit export has an invalid root element")
    for element in root.iter():
        if element.tag not in _JUNIT_TAGS:
            raise MalformedResponseError("JUnit export contains an unsafe element")
        if element.tail is not None and element.tail.strip():
            raise MalformedResponseError("JUnit export cannot contain text payloads")
        if element.tag == "testsuite":
            _validate_junit_testsuite(element)
        elif element.tag == "properties":
            _junit_exact_attributes(element, frozenset())
            _junit_whitespace_only(element)
        elif element.tag == "property":
            _validate_junit_property(element)
        elif element.tag == "testcase":
            _validate_junit_testcase(element)
        elif element.tag == "failure":
            _validate_junit_failure(element)
        elif element.tag == "error":
            _validate_junit_error(element)
    _validate_junit_tree(root)


def _validate_junit_testsuite(element: ElementTree.Element) -> None:
    _junit_exact_attributes(
        element,
        frozenset({"name", "tests", "failures", "errors", "time"}),
    )
    if not _is_safe_public_id(element.attrib["name"]):
        raise MalformedResponseError("JUnit suite name is not an opaque ID")
    for field in ("tests", "failures", "errors"):
        if _JUNIT_INTEGER_PATTERN.fullmatch(element.attrib[field]) is None:
            raise MalformedResponseError("JUnit suite count is invalid")
    _junit_seconds(element.attrib["time"])
    _junit_whitespace_only(element)


def _validate_junit_property(element: ElementTree.Element) -> None:
    _junit_exact_attributes(element, frozenset({"name", "value"}))
    name = element.attrib["name"]
    value = element.attrib["value"]
    if name in {"suite_run_id", "suite_id"}:
        if not _is_safe_public_id(value):
            raise MalformedResponseError("JUnit property is not an opaque ID")
    elif name == "status":
        if value not in {"passed", "failed", "error", "cancelled"}:
            raise MalformedResponseError("JUnit status property is invalid")
    elif name == "regression_status":
        if value not in {"no_baseline", "unchanged", "regressed"}:
            raise MalformedResponseError("JUnit regression property is invalid")
    else:
        raise MalformedResponseError("JUnit export contains an unsafe property")
    _junit_whitespace_only(element)


def _validate_junit_testcase(element: ElementTree.Element) -> None:
    _junit_exact_attributes(
        element,
        frozenset({"name", "classname", "time"}),
    )
    if (
        not _is_safe_public_id(element.attrib["name"])
        or not _is_safe_public_id(element.attrib["classname"])
    ):
        raise MalformedResponseError("JUnit case identifiers are invalid")
    _junit_seconds(element.attrib["time"])
    _junit_whitespace_only(element)


def _validate_junit_failure(element: ElementTree.Element) -> None:
    _junit_exact_attributes(element, frozenset({"type", "message"}))
    failure_type = element.attrib["type"]
    message = element.attrib["message"]
    text = (element.text or "").strip()
    if failure_type == "deterministic_assertion":
        if message != "deterministic assertion failed":
            raise MalformedResponseError("JUnit failure message is unsafe")
        if text != "deterministic_assertion_failed":
            codes = text.split(",")
            if (
                not codes
                or len(codes) > 256
                or any(not _is_safe_code(code) for code in codes)
            ):
                raise MalformedResponseError("JUnit failure codes are invalid")
    elif failure_type == "baseline_regression":
        if (
            message != "baseline regression detected"
            or text != "status, evidence ids, or action outcome changed"
        ):
            raise MalformedResponseError("JUnit regression detail is unsafe")
    else:
        raise MalformedResponseError("JUnit failure type is invalid")


def _validate_junit_error(element: ElementTree.Element) -> None:
    _junit_exact_attributes(element, frozenset({"type", "message"}))
    error_type = element.attrib["type"]
    if (
        not _is_safe_code(error_type)
        or element.attrib["message"] != "suite case execution failed"
        or (element.text or "").strip() != error_type
    ):
        raise MalformedResponseError("JUnit error detail is unsafe")


def _junit_exact_attributes(
    element: ElementTree.Element,
    expected: frozenset[str],
) -> None:
    if set(element.attrib) != expected:
        raise MalformedResponseError(
            "JUnit export contains missing or unsafe attributes"
        )


def _junit_whitespace_only(element: ElementTree.Element) -> None:
    if element.text is not None and element.text.strip():
        raise MalformedResponseError("JUnit export contains an unsafe text payload")


def _junit_seconds(value: str) -> None:
    if _JUNIT_SECONDS_PATTERN.fullmatch(value) is None:
        raise MalformedResponseError("JUnit duration is invalid")


def _validate_junit_tree(root: ElementTree.Element) -> None:
    root_children = list(root)
    properties = [child for child in root_children if child.tag == "properties"]
    testcases = [child for child in root_children if child.tag == "testcase"]
    if (
        len(properties) > 1
        or len(properties) + len(testcases) != len(root_children)
        or (properties and root_children[0].tag != "properties")
    ):
        raise MalformedResponseError("JUnit export structure is invalid")
    if properties and any(child.tag != "property" for child in properties[0]):
        raise MalformedResponseError("JUnit properties structure is invalid")

    failure_count = 0
    error_count = 0
    for testcase in testcases:
        children = list(testcase)
        if len(children) > 1 or any(
            child.tag not in {"failure", "error"} for child in children
        ):
            raise MalformedResponseError("JUnit testcase structure is invalid")
        failure_count += sum(child.tag == "failure" for child in children)
        error_count += sum(child.tag == "error" for child in children)
    for element in root.iter():
        if element.tag in {"property", "failure", "error"} and list(element):
            raise MalformedResponseError("JUnit leaf structure is invalid")
    if (
        int(root.attrib["tests"]) != len(testcases)
        or int(root.attrib["failures"]) != failure_count
        or int(root.attrib["errors"]) != error_count
    ):
        raise MalformedResponseError("JUnit aggregate counts are inconsistent")


def _is_safe_public_id(value: str) -> bool:
    return (
        not value.startswith("cbe_")
        and SAFE_ID_PATTERN.fullmatch(value) is not None
    )


def _is_safe_code(value: str) -> bool:
    return (
        not value.startswith("cbe_")
        and SAFE_CODE_PATTERN.fullmatch(value) is not None
    )
