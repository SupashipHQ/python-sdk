# Supaship Python SDK

Lightweight Python client for **[Supaship](https://supaship.com)** feature flags. It mirrors the API shape of the official JavaScript SDK ([`@supashiphq/javascript-sdk`](https://www.npmjs.com/package/@supashiphq/javascript-sdk), [source](https://github.com/SupashipHQ/javascript-sdk/tree/main/packages/javascript)) while following common Python conventions (PEP 8, type hints, stdlib HTTP).

- **Zero runtime dependencies** — uses `urllib` only.
- **Typed** — ships `py.typed` for type checkers.
- **Plugins** — optional hooks for logging, metrics, or custom behavior (same concepts as the JS client).

The browser **toolbar** from the JavaScript SDK is not applicable on the server; it is intentionally omitted here.

---

## Requirements

- Python **3.9+**

---

## Installation

From PyPI (once published):

```bash
pip install supaship
```

During local development:

```bash
pip install .
# or run tests with:
PYTHONPATH=src python3 -m unittest discover -s tests
```

---

## Quick start

1. Create an SDK key and environment in the Supaship dashboard.
2. Define a dictionary of **all flags** your app uses, with **local fallback** values (same idea as `features` in the JS client).
3. Call `get_feature` / `get_features`. On network or API errors, the client returns those fallbacks (and optional plugin hooks run).

```python
from supaship import SupaClient

FEATURES = {
    "dark-mode": False,
    "max-items": 10,
    "banner-config": {"text": "Welcome", "dismissible": True},
}

client = SupaClient(
    sdk_key="supa_...",  # JS: sdkKey
    environment="production",
    features=FEATURES,
    context={"user_id": "user_123"},  # default evaluation context (optional)
)

# Single flag
enabled = client.get_feature("dark-mode")

# Batch (one HTTP request)
values = client.get_features(["dark-mode", "max-items", "banner-config"])
```

---

## Naming: JavaScript vs Python

| JavaScript (`SupaClientConfig`) | Python (`SupaClient`) |
| ------------------------------ | --------------------- |
| `sdkKey` | `sdk_key` |
| `environment` | `environment` |
| `features` | `features` |
| `context` | `context` |
| `sensitiveContextProperties` | `sensitive_context_properties` |
| `networkConfig` | `network_config` (see `NetworkConfig`) |
| `getFeature(name, { context })` | `get_feature(name, context=...)` |
| `getFeatures(names, { context })` | `get_features(names, context=...)` |
| `updateContext(ctx, merge?)` | `update_context(ctx, merge_with_existing=True)` |
| `getContext()` | `get_context()` |
| `getFeatureFallback(name)` | `get_feature_fallback(name)` |

---

## Context and privacy

**Default context** is sent on every evaluation unless you override per call.

**Per-request overrides** are merged on top of the default (same merge rules as the JS SDK).

**Sensitive fields** (`sensitive_context_properties`) are replaced with a **SHA-256 hex digest** of the string form of the value before the payload is sent (aligned with the JS SDK behavior).

```python
client = SupaClient(
    sdk_key="supa_...",
    environment="production",
    features=FEATURES,
    context={"user_id": "u1", "email": "user@example.com"},
    sensitive_context_properties=["email"],
)
```

---

## Network configuration

Defaults match the JavaScript SDK:

- Features API: `https://edge.supaship.com/v1/features`
- Events API: `https://edge.supaship.com/v1/events` (reserved for future client features)

Override endpoints, timeouts, retries, or inject a custom HTTP function (useful in tests):

```python
from supaship import NetworkConfig, RetryConfig, SupaClient

client = SupaClient(
    sdk_key="supa_...",
    environment="staging",
    features=FEATURES,
    network_config=NetworkConfig(
        features_api_url="https://edge.supaship.com/v1/features",
        retry=RetryConfig(enabled=True, max_attempts=5, backoff=500),
        request_timeout_ms=5000,
        post_json=my_post_json_impl,  # optional: see below
    ),
)
```

`post_json` may return:

- A **dict** — parsed JSON body; treated as **HTTP 200** (same as today’s simple tests/mocks).
- A **tuple** `(status_code, body_dict)` — use this when your HTTP client returns a status code; if `status_code >= 400`, the client raises (then fallbacks apply) like the default `urllib` path.

The body dict should match the real API when successful: a top-level object with a `features` map.

---

## Plugins

Implement hooks you care about on a plain object with a `name` attribute. Method names use Pythonic `snake_case` but match the JS lifecycle (e.g. `before_get_features` ↔ `beforeGetFeatures`).

Supported hooks (all optional):

- `on_init(params)` — `SupaPluginInitParams` with `client_id`, `available_features`, `context`
- `before_get_features(feature_names, context)`
- `after_get_features(results, context)`
- `on_error(error, context)`
- `before_request(url, body, headers)` — `body` is the JSON **string** (parity with JS)
- `after_response(response: HttpResponseInfo)` — `status_code`, `duration_ms`
- `on_context_update(old_context, new_context, source)` — `source` is `'update_context'` or `'request'`
- `on_retry_attempt(attempt, error, will_retry)`
- `on_fallback_used(feature_name, fallback_value, reason)`

```python
class LoggingPlugin:
    name = "logging"

    def on_error(self, error, context):
        print("supaship error", error, context)

client = SupaClient(
    sdk_key="supa_...",
    environment="production",
    features=FEATURES,
    plugins=[LoggingPlugin()],
)
```

---

## Framework examples

### Flask (sync view)

```python
from flask import Flask, g, request
from supaship import SupaClient

app = Flask(__name__)

FEATURES = {"new-checkout": False}

def get_supa() -> SupaClient:
    c = getattr(g, "_supa_client", None)
    if c is None:
        c = SupaClient(
            sdk_key="supa_...",
            environment="production",
            features=FEATURES,
            context={"request_id": request.headers.get("X-Request-Id")},
        )
        g._supa_client = c
    return c

@app.route("/checkout")
def checkout():
    if get_supa().get_feature("new-checkout"):
        return "new"
    return "legacy"
```

### FastAPI — avoid blocking the event loop

`get_feature` / `get_features` perform blocking I/O. In async endpoints, run them in a worker thread:

```python
import asyncio
from fastapi import FastAPI
from supaship import SupaClient

app = FastAPI()
FEATURES = {"new-checkout": False}
client = SupaClient(
    sdk_key="supa_...",
    environment="production",
    features=FEATURES,
)

@app.get("/checkout")
async def checkout():
    enabled = await asyncio.to_thread(client.get_feature, "new-checkout")
    return {"new_checkout": enabled}
```

### Django (view)

```python
from django.http import JsonResponse
from django.views import View
from supaship import SupaClient

FEATURES = {"dark-mode": False}

class FlagsView(View):
    def get(self, request):
        client = SupaClient(
            sdk_key="supa_...",
            environment="production",
            features=FEATURES,
            context={"user_id": str(request.user.id) if request.user.is_authenticated else None},
        )
        return JsonResponse({"dark_mode": client.get_feature("dark-mode")})
```

### Celery / RQ worker

Create one `SupaClient` per process (module level or worker init) and reuse it across tasks to amortize configuration overhead.

```python
from supaship import SupaClient

FEATURES = {"batch-job-v2": False}
supa = SupaClient(
    sdk_key="supa_...",
    environment="production",
    features=FEATURES,
)

@app.task
def nightly():
    if supa.get_feature("batch-job-v2"):
        run_v2()
```

### CLI script

```python
from supaship import SupaClient

if __name__ == "__main__":
    client = SupaClient(
        sdk_key="supa_...",
        environment="production",
        features={"verbose-logging": False},
    )
    print(client.get_feature("verbose-logging"))
```

---

## Error handling semantics

- **`get_features`**: On failure after retries, returns **fallback values** for all requested flags (unless the feature name list is empty and the error path requires re-raising, matching the JS edge case). Plugin `on_error` / `on_fallback_used` run as appropriate.
- **`get_feature`**: Delegates to `get_features` with a single name; same fallback behavior.

---

## Development

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## License

MIT — see `LICENSE`.

---

## Links

- [Supaship](https://supaship.com)
- [JavaScript SDK (npm)](https://www.npmjs.com/package/@supashiphq/javascript-sdk)
