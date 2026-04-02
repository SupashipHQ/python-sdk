from __future__ import annotations

import hashlib
import json
import unittest
from unittest.mock import patch

import supaship.client as client_mod
from supaship import (
    HttpResponseInfo,
    NetworkConfig,
    RetryConfig,
    SupaClient,
    SupaPluginInitParams,
)


class _RecordingPlugin:
    name = "recording"

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def _log(self, method: str, *args, **kwargs) -> None:
        self.calls.append((method, args, kwargs))

    def on_init(self, params: SupaPluginInitParams) -> None:
        self._log("on_init", params)

    def before_get_features(self, feature_names, context) -> None:
        self._log("before_get_features", feature_names, context)

    def after_get_features(self, results, context) -> None:
        self._log("after_get_features", results, context)

    def on_error(self, error, context) -> None:
        self._log("on_error", error, context)

    def before_request(self, url, body, headers) -> None:
        self._log("before_request", url, body, headers)

    def after_response(self, response: HttpResponseInfo) -> None:
        self._log("after_response", response)

    def on_context_update(self, old_context, new_context, source) -> None:
        self._log("on_context_update", old_context, new_context, source)

    def on_retry_attempt(self, attempt, error, will_retry) -> None:
        self._log("on_retry_attempt", attempt, error, will_retry)

    def on_fallback_used(self, feature_name, fallback_value, reason) -> None:
        self._log("on_fallback_used", feature_name, fallback_value, reason)


def _ok_response(variation_by_flag: dict[str, object]) -> dict:
    return {
        "features": {
            name: {"variation": val} for name, val in variation_by_flag.items()
        }
    }


class TestSupaClient(unittest.TestCase):
    def setUp(self) -> None:
        self.features = {"dark-mode": False, "max-items": 10}

    def test_get_features_success(self) -> None:
        def post_json(url, body, headers, timeout):
            self.assertIn("features", body)
            self.assertEqual(body["environment"], "production")
            self.assertEqual(headers["Authorization"], "Bearer sk-test")
            return _ok_response({"dark-mode": True})

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(post_json=post_json),
        )
        out = client.get_features(["dark-mode"])
        self.assertEqual(out["dark-mode"], True)

    def test_get_features_uses_fallback_when_variation_null(self) -> None:
        def post_json(url, body, headers, timeout):
            return _ok_response({"dark-mode": None})

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(post_json=post_json),
        )
        out = client.get_features(["dark-mode"])
        self.assertEqual(out["dark-mode"], False)

    def test_get_features_api_error_returns_fallbacks(self) -> None:
        def post_json(url, body, headers, timeout):
            raise RuntimeError("network down")

        plugin = _RecordingPlugin()
        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(
                post_json=post_json, retry=RetryConfig(enabled=False)
            ),
            plugins=[plugin],
        )
        out = client.get_features(["dark-mode", "max-items"])
        self.assertEqual(out["dark-mode"], False)
        self.assertEqual(out["max-items"], 10)
        kinds = [c[0] for c in plugin.calls]
        self.assertIn("on_error", kinds)
        self.assertEqual(kinds.count("on_fallback_used"), 2)

    def test_custom_post_error_http_status_returns_fallbacks(self) -> None:
        def post_json(url, body, headers, timeout):
            return (503, _ok_response({"dark-mode": True}))

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(
                post_json=post_json, retry=RetryConfig(enabled=False)
            ),
        )
        out = client.get_features(["dark-mode"])
        self.assertEqual(out["dark-mode"], False)

    def test_custom_post_tuple_success_same_as_dict(self) -> None:
        def post_dict(url, body, headers, timeout):
            return _ok_response({"dark-mode": True})

        def post_tuple(url, body, headers, timeout):
            return (200, _ok_response({"dark-mode": True}))

        for post in (post_dict, post_tuple):
            with self.subTest(post=post):
                client = SupaClient(
                    sdk_key="sk-test",
                    environment="production",
                    features=self.features,
                    network_config=NetworkConfig(
                        post_json=post, retry=RetryConfig(enabled=False)
                    ),
                )
                self.assertEqual(
                    client.get_features(["dark-mode"])["dark-mode"], True
                )

    def test_get_features_empty_list_error_propagates(self) -> None:
        def post_json(url, body, headers, timeout):
            raise RuntimeError("boom")

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(
                post_json=post_json, retry=RetryConfig(enabled=False)
            ),
        )
        with self.assertRaises(RuntimeError):
            client.get_features([])

    def test_retry_invoked_then_success(self) -> None:
        attempts = {"n": 0}

        def post_json(url, body, headers, timeout):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise OSError("transient")
            return _ok_response({"dark-mode": True})

        plugin = _RecordingPlugin()
        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            network_config=NetworkConfig(
                post_json=post_json,
                retry=RetryConfig(enabled=True, max_attempts=3, backoff=1),
            ),
            plugins=[plugin],
        )
        out = client.get_features(["dark-mode"])
        self.assertEqual(out["dark-mode"], True)
        self.assertGreaterEqual(attempts["n"], 2)
        self.assertTrue(any(c[0] == "on_retry_attempt" for c in plugin.calls))

    def test_sensitive_context_hashed(self) -> None:
        captured: dict = {}

        def post_json(url, body, headers, timeout):
            captured.update(body)
            return _ok_response({"dark-mode": False})

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            context={"user_id": "u1", "email": "a@b.com"},
            sensitive_context_properties=["email"],
            network_config=NetworkConfig(post_json=post_json),
        )
        client.get_features(["dark-mode"])
        ctx = captured.get("context") or {}
        self.assertEqual(ctx.get("user_id"), "u1")
        self.assertEqual(
            ctx.get("email"),
            hashlib.sha256("a@b.com".encode("utf-8")).hexdigest(),
        )

    def test_merge_context_per_request(self) -> None:
        captured: dict = {}

        def post_json(url, body, headers, timeout):
            captured.update(body)
            return _ok_response({"dark-mode": False})

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            context={"tier": "free"},
            network_config=NetworkConfig(post_json=post_json),
        )
        client.get_features(["dark-mode"], context={"tier": "pro"})
        self.assertEqual(captured["context"]["tier"], "pro")

    def test_update_context_merge(self) -> None:
        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
            context={"a": 1},
        )
        client.update_context({"b": 2}, merge_with_existing=True)
        self.assertEqual(client.get_context(), {"a": 1, "b": 2})
        client.update_context({"a": 10}, merge_with_existing=False)
        self.assertEqual(client.get_context(), {"a": 10})

    def test_get_feature_fallback(self) -> None:
        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
        )
        self.assertEqual(client.get_feature_fallback("max-items"), 10)

    @patch.object(client_mod.urllib.request, "urlopen")
    def test_default_http_stack(self, mock_urlopen) -> None:
        class Resp:
            def __init__(self, payload: dict) -> None:
                self._payload = payload

            def __enter__(self) -> Resp:
                return self

            def __exit__(self, *_) -> None:
                return None

            def read(self) -> bytes:
                return json.dumps(self._payload).encode("utf-8")

            def getcode(self) -> int:
                return 200

        mock_urlopen.return_value = Resp(_ok_response({"dark-mode": True}))

        client = SupaClient(
            sdk_key="sk-test",
            environment="production",
            features=self.features,
        )
        out = client.get_features(["dark-mode"])
        self.assertEqual(out["dark-mode"], True)
        mock_urlopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
