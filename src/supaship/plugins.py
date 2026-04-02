from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from supaship.types import FeatureContext, FeatureValue

__all__ = ["SupaPlugin", "SupaPluginInitParams", "HttpResponseInfo"]


@dataclass
class SupaPluginInitParams:
    client_id: str
    available_features: dict[str, Any]
    context: FeatureContext | None = None


@dataclass
class HttpResponseInfo:
    """Subset of HTTP response data passed to `after_response` (no stdlib `HTTPResponse` coupling)."""

    status_code: int
    duration_ms: int


class SupaPlugin(Protocol):
    """
    Optional hooks mirroring `@supashiphq/javascript-sdk` plugins.
    Implement only the methods you need; the client calls hooks via `getattr`.
    """

    name: str

    def on_init(self, params: SupaPluginInitParams) -> None:
        ...

    def before_get_features(
        self, feature_names: list[str], context: FeatureContext | None
    ) -> None:
        ...

    def after_get_features(
        self, results: dict[str, Any], context: FeatureContext | None
    ) -> None:
        ...

    def on_error(self, error: BaseException, context: FeatureContext | None) -> None:
        ...

    def before_request(self, url: str, body: str, headers: dict[str, str]) -> None:
        ...

    def after_response(self, response: HttpResponseInfo) -> None:
        ...

    def on_context_update(
        self,
        old_context: FeatureContext | None,
        new_context: FeatureContext,
        source: str,
    ) -> None:
        ...

    def on_retry_attempt(
        self, attempt: int, error: BaseException, will_retry: bool
    ) -> None:
        ...

    def on_fallback_used(
        self, feature_name: str, fallback_value: FeatureValue, reason: BaseException
    ) -> None:
        ...
