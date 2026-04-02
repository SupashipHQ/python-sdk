from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Tuple, Union

# Mirrors FeatureContext in @supashiphq/javascript-sdk (JSON-serializable scalars).
FeatureContext = Dict[str, Union[str, int, float, bool, None]]

# Mirrors FeatureValue: bool, object, array, null. Scalars included for JSON payloads.
FeatureValue = Union[
    bool, int, float, str, None, Dict[str, Any], List[Any]
]

# User-provided fallbacks for all flags (like `features` in JS config).
FeaturesWithFallbacks = Dict[str, FeatureValue]


@dataclass
class RetryConfig:
    enabled: bool = True
    max_attempts: int = 3
    backoff: float = 1000  # milliseconds between retries (base; exponential like JS)


# Optional injection for tests or custom HTTP stacks.
# Return either the parsed JSON body dict (treated as HTTP 200), or (status_code, body_dict)
# so error status codes are honored like the default urllib path.
PostJsonResult = Union[dict[str, Any], Tuple[int, dict[str, Any]]]
PostJsonFn = Callable[
    [str, dict[str, Any], dict[str, str], float],
    PostJsonResult,
]


@dataclass
class NetworkConfig:
    """Network settings aligned with JS `NetworkConfig`."""

    features_api_url: str | None = None
    events_api_url: str | None = None
    retry: RetryConfig = field(default_factory=RetryConfig)
    request_timeout_ms: int = 10000
    post_json: PostJsonFn | None = None
