"""Public Python client for ContextDB Memory CI."""

from contextdb_memory_ci.client import (
    DEFAULT_BASE_URL,
    EXPORT_RESPONSE_CAP,
    STATUS_RESPONSE_CAP,
    MemoryCiClient,
    validate_base_url,
)
from contextdb_memory_ci.errors import (
    ApiError,
    ConfigError,
    MalformedResponseError,
    MemoryCiError,
    OutputError,
    ResponseTooLargeError,
    RunTimeout,
    TransportError,
)
from contextdb_memory_ci.models import (
    ExportFormat,
    MemoryCiRun,
    RegressionState,
    RunCounts,
    RunLimits,
    RunProgress,
    RunState,
    TerminalReason,
)

__all__ = [
    "DEFAULT_BASE_URL",
    "EXPORT_RESPONSE_CAP",
    "STATUS_RESPONSE_CAP",
    "ApiError",
    "ConfigError",
    "ExportFormat",
    "MalformedResponseError",
    "MemoryCiClient",
    "MemoryCiError",
    "MemoryCiRun",
    "OutputError",
    "RegressionState",
    "ResponseTooLargeError",
    "RunCounts",
    "RunLimits",
    "RunProgress",
    "RunState",
    "RunTimeout",
    "TerminalReason",
    "TransportError",
    "validate_base_url",
]

__version__ = "0.1.0a1"
