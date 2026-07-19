import sys
sys.path.insert(0, "src")
import ast

# Read method rows
with open("work/method_rows.md", "r", encoding="utf-8") as f:
    method_rows = f.read().strip()

content = """# Public API Contract v1 — DataHub

**Version:** 1.0
**Package version:** 0.2.0 (datahub-v1)
**Last verified:** 2026-07-13
**Source:** src/datahub.py

---

## 1. Stability Levels

| Level | Meaning | Breaking change policy |
|---|---|---|
| **Stable** | Public methods on `DataHub` instance. Guaranteed not to change signature or semantics between minor releases. | Requires major version bump. |
| **Internal** | Methods starting with `_`. May change without notice. | None — caller must not depend on these. |
| **Service property** | Properties like `daily_bar_service`, `stock_master_service`, `trade_calendar_service` that return service objects. The service object itself has a stable API documented separately. | Service method signatures follow Stable rules. Service creation arguments may change. |

## 2. DataHub Instance API

### Constructor

```python
DataHub(
    *,
    data_dir: str | Path | None = None,
    duckdb_path: str | Path | None = None,
    storage: StorageManager | None = None,
    manifest: ManifestManager | None = None,
) -> None
```

All parameters are keyword-only. Unknown kwargs raise `TypeError`.

### Lifecycle

| Method | Description |
|---|---|
| `close()` | Close all owned resources once, including shared resources only once. |

### All Public Methods

""" + method_rows + """

---

## 3. Method Signature Guarantee

No public method signature will change between minor releases. Methods starting with `_` are internal and may change at any time.

## 4. Service Objects

Service properties (`daily_bar_service`, `stock_master_service`, `trade_calendar_service`, `daily_bar_batch_service`) return service objects whose public methods follow the same stability contract as DataHub methods. The service objects are created lazily via `@property` with caching.
"""

with open("docs/public_api_contract_v1.md", "w", encoding="utf-8") as f:
    f.write(content)
print(f"Updated docs/public_api_contract_v1.md ({len(content)} bytes)")
