"""Public, content-safe exception types for the Memory CI client."""

from __future__ import annotations


class MemoryCiError(Exception):
    """Base class for expected Memory CI failures."""


class ConfigError(MemoryCiError, ValueError):
    """Invalid local configuration or caller-supplied identifier."""


class TransportError(MemoryCiError):
    """The API could not be reached or the HTTP exchange failed."""


class MalformedResponseError(MemoryCiError):
    """The server response was not a valid public Memory CI response."""


class ResponseTooLargeError(MalformedResponseError):
    """The response exceeded the client's fail-closed size cap."""


class OutputError(MemoryCiError):
    """A requested safe output could not be written."""


class RunTimeout(MemoryCiError):
    """Polling reached the caller's wall-clock timeout."""


class ApiError(MemoryCiError):
    """A bounded non-success response from the hosted API."""

    def __init__(
        self,
        status_code: int,
        code: str = "http_error",
        request_id: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        super().__init__(str(self))

    def __str__(self) -> str:
        detail = f"API request failed (HTTP {self.status_code}, code={self.code}"
        if self.request_id is not None:
            detail += f", request_id={self.request_id}"
        return detail + ")"
