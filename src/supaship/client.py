from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from typing import Any, Mapping, Sequence, cast

from supaship.constants import DEFAULT_FEATURES_URL, DEFAULT_EVENTS_URL
from supaship.plugins import HttpResponseInfo, SupaPluginInitParams
from supaship.types import (
    FeatureContext,
    FeatureValue,
    FeaturesWithFallbacks,
    NetworkConfig,
    PostJsonFn,
    PostJsonResult,
)
from supaship.utils import retry_sync

FeatureName = str


def _default_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_sec: float,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read()
            status = resp.getcode() or 200
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Failed to fetch features: {e.reason}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Failed to fetch features: {e.reason}") from e
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise RuntimeError("Invalid JSON in features response") from e
    if not isinstance(parsed, dict):
        raise RuntimeError("Features response must be a JSON object")
    return status, cast(dict[str, Any], parsed)


def _merge_context(
    base: FeatureContext | None, override: FeatureContext | None
) -> FeatureContext | None:
    if override is not None and isinstance(override, dict):
        if base:
            merged: dict[str, Any] = {**base, **override}
            return cast(FeatureContext, merged)
        return override
    return base


def _get_variation_value(variation: Any, fallback: FeatureValue) -> FeatureValue:
    if variation is not None:
        return cast(FeatureValue, variation)
    return fallback if fallback is not None else None


def _normalize_post_json_result(result: PostJsonResult) -> tuple[int, dict[str, Any]]:
    """Custom post_json may return a body dict (assume 200) or (status_code, body)."""
    if isinstance(result, tuple):
        if len(result) != 2:
            raise TypeError("post_json must return dict or (int, dict)")
        status_code, data = result
        if not isinstance(status_code, int) or not isinstance(data, dict):
            raise TypeError(
                "post_json tuple must be (int status_code, dict body), "
                f"got {type(status_code).__name__}, {type(data).__name__}"
            )
        return status_code, data
    if not isinstance(result, dict):
        raise TypeError(f"post_json must return dict or tuple, got {type(result).__name__}")
    return 200, result


class SupaClient:
    """
    Python counterpart of ``SupaClient`` from ``@supashiphq/javascript-sdk``.
    Uses the standard library only (:mod:`urllib`) for HTTP.
    """

    def __init__(
        self,
        *,
        sdk_key: str,
        environment: str,
        features: FeaturesWithFallbacks,
        context: FeatureContext | None = None,
        sensitive_context_properties: Sequence[str] | None = None,
        network_config: NetworkConfig | None = None,
        plugins: list[Any] | None = None,
    ) -> None:
        self._sdk_key = sdk_key
        self._environment = environment
        self._default_context = dict(context) if context else None
        self._feature_definitions: dict[str, FeatureValue] = dict(features)
        self._sensitive = set(sensitive_context_properties or [])
        self._client_id = self._generate_client_id()
        net = network_config or NetworkConfig()
        self._features_url = net.features_api_url or DEFAULT_FEATURES_URL
        self._events_url = net.events_api_url or DEFAULT_EVENTS_URL
        self._retry = net.retry
        self._request_timeout_ms = net.request_timeout_ms
        self._custom_post: PostJsonFn | None = net.post_json
        self._plugins = list(plugins or [])
        self._notify_init()

    @property
    def events_api_url(self) -> str:
        """Resolved events URL (reserved for future analytics APIs)."""
        return self._events_url

    def _generate_client_id(self) -> str:
        suffix = hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:7]
        return f"supaship-{int(time.time() * 1000)}-{suffix}"

    def _notify_init(self) -> None:
        params = SupaPluginInitParams(
            client_id=self._client_id,
            available_features=dict(self._feature_definitions),
            context=self._default_context,
        )
        for plugin in self._plugins:
            fn = getattr(plugin, "on_init", None)
            if callable(fn):
                fn(params)

    def _hash_sensitive_context(
        self, context: FeatureContext | None
    ) -> FeatureContext | None:
        if not context or not self._sensitive:
            return context
        out: dict[str, Any] = dict(context)
        for key in self._sensitive:
            if key not in out:
                continue
            val = out[key]
            if val is None:
                continue
            digest = hashlib.sha256(str(val).encode("utf-8")).hexdigest()
            out[key] = digest
        return cast(FeatureContext, out)

    @staticmethod
    def _plugin_call(plugin: Any, method: str, *args: Any, **kwargs: Any) -> None:
        fn = getattr(plugin, method, None)
        if callable(fn):
            fn(*args, **kwargs)

    def update_context(
        self, context: FeatureContext, merge_with_existing: bool = True
    ) -> None:
        old = self._default_context
        if merge_with_existing and self._default_context is not None:
            self._default_context = {**self._default_context, **context}
        else:
            self._default_context = dict(context)
        for plugin in self._plugins:
            self._plugin_call(
                plugin,
                "on_context_update",
                old,
                self._default_context,
                "update_context",
            )

    def get_context(self) -> FeatureContext | None:
        return self._default_context

    def get_feature_fallback(self, feature_name: str) -> FeatureValue:
        return self._feature_definitions[feature_name]

    def get_feature(
        self,
        feature_name: str,
        *,
        context: FeatureContext | None = None,
    ) -> FeatureValue:
        batch = self.get_features([feature_name], context=context)
        return batch[feature_name]

    def get_features(
        self,
        feature_names: Sequence[FeatureName],
        *,
        context: FeatureContext | None = None,
    ) -> dict[str, FeatureValue]:
        context_override = context
        merged_context = _merge_context(self._default_context, context_override)

        if context_override is not None:
            for plugin in self._plugins:
                self._plugin_call(
                    plugin,
                    "on_context_update",
                    self._default_context,
                    merged_context,
                    "request",
                )

        names = [str(n) for n in feature_names]

        for plugin in self._plugins:
            self._plugin_call(plugin, "before_get_features", names, merged_context)

        def fetch_features() -> dict[str, FeatureValue]:
            url = self._features_url
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._sdk_key}",
            }
            request_context = self._hash_sensitive_context(merged_context)
            body_dict: dict[str, Any] = {
                "environment": self._environment,
                "features": names,
                "context": request_context,
            }
            body_str = json.dumps(body_dict)
            for plugin in self._plugins:
                self._plugin_call(plugin, "before_request", url, body_str, headers)

            start = time.perf_counter()
            timeout_sec = self._request_timeout_ms / 1000.0
            if self._custom_post is not None:
                raw = self._custom_post(url, body_dict, headers, timeout_sec)
                status_code, data = _normalize_post_json_result(raw)
            else:
                status_code, data = _default_post_json(
                    url, body_dict, headers, timeout_sec
                )
            duration_ms = int((time.perf_counter() - start) * 1000)
            info = HttpResponseInfo(status_code=status_code, duration_ms=duration_ms)
            for plugin in self._plugins:
                self._plugin_call(plugin, "after_response", info)

            if status_code >= 400:
                raise RuntimeError("Failed to fetch features")

            features_block = data.get("features")
            if not isinstance(features_block, Mapping):
                raise RuntimeError("Invalid features response shape")

            result: dict[str, FeatureValue] = {}
            for name in names:
                entry = features_block.get(name)
                variation = (
                    entry.get("variation") if isinstance(entry, Mapping) else None
                )
                result[name] = _get_variation_value(
                    variation, self._feature_definitions[name]
                )
            return result

        try:
            if self._retry.enabled:
                result = retry_sync(
                    fetch_features,
                    max_attempts=self._retry.max_attempts,
                    backoff_ms=self._retry.backoff,
                    on_retry=lambda attempt, err, will: self._on_retry(
                        attempt, err, will
                    ),
                )
            else:
                result = fetch_features()

            for plugin in self._plugins:
                self._plugin_call(plugin, "after_get_features", result, merged_context)
            return result
        except BaseException as err:
            if len(names) == 0:
                raise
            for plugin in self._plugins:
                self._plugin_call(plugin, "on_error", err, merged_context)
            fallback_result: dict[str, FeatureValue] = {}
            for feature_name in names:
                fallback_result[feature_name] = self._feature_definitions[
                    feature_name
                ]
                for plugin in self._plugins:
                    self._plugin_call(
                        plugin,
                        "on_fallback_used",
                        feature_name,
                        self._feature_definitions[feature_name],
                        err,
                    )
            return fallback_result

    def _on_retry(
        self, attempt: int, error: BaseException, will_retry: bool
    ) -> None:
        for plugin in self._plugins:
            self._plugin_call(plugin, "on_retry_attempt", attempt, error, will_retry)
