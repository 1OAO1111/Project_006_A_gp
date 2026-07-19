content = """# Exception Contract v1 — DataHub Provider Layer

**Version:** 1.0
**Package version:** 0.2.0 (datahub-v1)
**Last verified:** 2026-07-13
**Source:** src/providers/errors.py, src/providers/executor.py

---

## 1. Exception Hierarchy

```
ProviderError (RuntimeError)
├── retryable = False (permanent)
│   └── ProviderPermanentError
│       ├── ProviderAuthenticationError  (invalid credentials)
│       ├── ProviderConfigurationError   (bad config)
│       ├── ProviderRequestError         (invalid request args)
│       ├── ProviderResponseError        (malformed response)
│       └── ProviderDataError            (data failed validation)
│
└── ProviderTemporaryError (retryable = True)
    ├── ProviderTimeoutError     (request timed out)
    ├── ProviderRateLimitError   (rate limited, has retry_after)
    ├── ProviderConnectionError  (network connection failed)
    └── ProviderUnavailableError (service temporarily down)
```

## 2. Exception Attributes

| Exception | retryable | Additional Fields |
|---|---|---|
| `ProviderError` | False | None |
| `ProviderPermanentError` | False | None |
| `ProviderAuthenticationError` | False | None |
| `ProviderConfigurationError` | False | None |
| `ProviderRequestError` | False | Inherits ValueError |
| `ProviderResponseError` | False | None |
| `ProviderDataError` | False | None |
| `ProviderTemporaryError` | True | None |
| `ProviderTimeoutError` | True | None |
| `ProviderRateLimitError` | True | `retry_after: float | None` |
| `ProviderConnectionError` | True | None |
| `ProviderUnavailableError` | True | None |

## 3. Caller Handling Rules

### ProviderExecutor.execute()

The `ProviderExecutor` wraps all provider calls with the following logic:

1. **Only catches `ProviderError`**: Non-Provider exceptions (e.g., `ValueError`, `KeyError`) are re-raised immediately. This ensures application bugs are not silently swallowed.

2. **Retry logic for temporary errors**: When a `ProviderTemporaryError` is raised, the executor retries up to `max_attempts` times using exponential backoff with jitter.

3. **No retry for permanent errors**: `ProviderPermanentError` and its subclasses are raised immediately without retry.

4. **Rate limit handling**: `ProviderRateLimitError` uses the `retry_after` field if available, otherwise falls back to the standard exponential backoff policy.

### Provider Router Fallback

When the primary provider fails:

1. **Temporary error**: Mark source as unhealthy, try next provider in order.
2. **Permanent error**: Do not fall back to another provider for the same request (the error is likely data-related, not network-related).
3. **Health registry**: Tracks failure counts per source with configurable thresholds and cooldown periods.

## 4. Retryable vs Non-Retryable Boundary

| Condition | Classification | Rationale |
|---|---|---|
| Network timeout | Temporary (retry) | Transient connectivity issue |
| Rate limit exceeded | Temporary (retry) | May succeed after cooldown |
| Connection refused | Temporary (retry) | Service may restart |
| Invalid API key | Permanent (no retry) | Will never succeed |
| Bad request parameters | Permanent (no retry) | Application bug or stale config |
| Malformed response | Permanent (no retry) | Data quality issue, retry won't help |
| Data validation failure | Permanent (no retry) | Source data is incorrect |

## 5. Error Message Format

All provider exceptions carry a human-readable message describing:
- The provider name that failed
- The operation attempted
- The underlying cause (if wrapped)

The message is suitable for logging but should not be parsed programmatically. Callers should inspect the exception type and attributes instead.

## 6. Exception Chaining

Exceptions preserve Python exception chaining (`__cause__` / `__context__`). Callers can traverse the chain to find the root cause:

```python
try:
    hub.get_bars(...)
except ProviderError as e:
    # Check immediate cause
    print(e.__cause__)
    # Traverse full chain
    current = e
    while current.__cause__:
        current = current.__cause__
        print(f"Root: {type(current).__name__}: {current}")
```
"""

with open("docs/exception_contract_v1.md", "w", encoding="utf-8") as f:
    f.write(content)
print(f"Created docs/exception_contract_v1.md ({len(content)} bytes)")
