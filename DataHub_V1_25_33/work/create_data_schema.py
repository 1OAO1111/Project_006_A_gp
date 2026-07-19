content = """# Data Schema Contract v1 — DataHub

**Version:** 1.0
**Package version:** 0.2.0 (datahub-v1)
**Last verified:** 2026-07-13
**Source:** src/schemas.py, src/storage/manager.py, src/stock_master.py, src/trade_calendar.py

---

## 1. Daily Bar Schema

### PyArrow Schema (src/schemas.py::BAR_SCHEMA)

| Column | Type | Null | Description |
|---|---|---|---|
| `symbol` | string | NOT NULL | Normalized symbol, e.g. "000001.SZ" |
| `market` | string | NOT NULL | Exchange: "sz" or "sh" |
| `datetime` | timestamp[ms] | NOT NULL | Trade date/time with millisecond precision |
| `freq` | string | NOT NULL | Frequency: "1d", "1w", "1mo", "5m" |
| `open` | float64 | NOT NULL | Opening price |
| `high` | float64 | NOT NULL | Highest price |
| `low` | float64 | NOT NULL | Lowest price |
| `close` | float64 | NOT NULL | Closing price |
| `volume` | int64 | NOT NULL | Trading volume (shares) |
| `amount` | float64 | NOT NULL | Trading amount (currency) |
| `source` | string | NOT NULL | Provider source: "baostock", "akshare", etc. |
| `adjust` | string | NOT NULL | Adjustment type: "none", "qfq", "hfq" |

### Column Constraints

- **OHLC invariant:** high >= open, high >= close, high >= low, low <= open, low <= close.
- **Non-negative:** volume >= 0, amount >= 0, open/close/high/low > 0 for valid trading days.
- **Monotonic datetime:** Within a single partition file, datetime values are strictly increasing.
- **No duplicates:** Same (symbol, datetime, freq, adjust) is unique within a partition.

### Sorting Rules

1. Primary sort: `datetime` ascending within each partition.
2. Partition key: `{freq}/{symbol}/{adjust}/{source}/part-{YYYY-MM}.parquet`
3. Within a partition file, rows are sorted by `datetime`.

### Deduplication Rule

When saving bars with the same (symbol, datetime, freq, adjust), the new row replaces the old row. The storage layer uses idempotency keys to prevent duplicate writes.

---

## 2. Stock Master Schema

### DuckDB Table: stock_master

| Column | Type | Null | Description |
|---|---|---|---|
| `symbol` | VARCHAR | PK | Normalized symbol, e.g. "000001.SZ" |
| `code` | VARCHAR | | Raw stock code without exchange suffix |
| `name` | VARCHAR | | Company name (may contain spaces) |
| `market` | VARCHAR | | Exchange identifier |
| `status` | VARCHAR | | Listing status: "listed", "delisted", etc. |
| `type` | VARCHAR | | Security type: "stock", etc. |
| `source` | VARCHAR | | Last refresh source |
| `updated_at` | TIMESTAMP | | Last update timestamp |

### Sorting Rules

- Primary key: `symbol`
- `search_stocks()` returns results ordered by relevance (not guaranteed deterministic order).

### Empty Value Rules

- `code`, `status`, `type` may be NULL for legacy records.
- `name` should never be NULL for active stocks.

---

## 3. Trade Calendar Schema

### DuckDB Tables

**trade_calendar:**

| Column | Type | Null | Description |
|---|---|---|---|
| `trade_date` | DATE | PK | Trading date |
| `is_trade_day` | BOOLEAN | NOT NULL | True if trading day |
| `source` | VARCHAR | | Provider source |
| `year` | INTEGER | | Derived year |
| `month` | INTEGER | | Derived month |

**trade_calendar_years:**

| Column | Type | Null | Description |
|---|---|---|---|
| `year` | INTEGER | PK | Year |
| `total_days` | INTEGER | | Total trading days in year |
| `source` | VARCHAR | | Source of data |

### Date Boundary Rules

- Calendar covers at least 2024-01-01 through current date + lookahead buffer.
- `is_trade_day = true` means the market was open.
- `is_trade_day = false` means the market was closed (weekend/holiday).
- `first_trade_day_on_or_after(date)` returns the first date >= input where `is_trade_day = true`.
- `last_trade_day_on_or_before(date)` returns the last date <= input where `is_trade_day = true`.

### Trading Day Semantics

- A "trading day" means the exchange was open for regular trading.
- Pre-market and after-hours sessions are not separately tracked.
- Holiday calendar follows SSE/SZSE official announcements.

---

## 4. Adjustment Factors Schema

### Dataset Versions Table

Tracks version history for each dataset:

| Column | Type | Null | Description |
|---|---|---|---|
| `dataset` | VARCHAR | PK | Dataset name (e.g. "daily_bars") |
| `version` | VARCHAR | PK | Version identifier |
| `created_at` | TIMESTAMP | | Creation timestamp |
| `metadata` | JSONB | | Additional metadata |

### Adjustment Types

- **none**: Raw unadjusted prices.
- **qfq**: Forward-adjusted (前复权) — adjusts historical prices to current level.
- **hfq**: Backward-adjusted (后复权) — adjusts current prices to historical level.

---

## 5. Partition Key Semantics

### source

The provider that fetched or produced this data. Examples: "baostock", "akshare". Each source may have slightly different data quality. Partitions are isolated by source to prevent cross-contamination.

### freq

The bar frequency. Valid values: "1d" (daily), "1w" (weekly), "1mo" (monthly), "5m" (5-minute intraday).

### adjust

The adjustment type applied to OHLCV data. Valid values: "none", "qfq", "hfq".

### requested range vs actual range

- **Requested range:** The date range specified by the caller in get_daily_bars() / update_daily_bars().
- **Actual range:** The date range actually returned or fetched. May be narrower than requested if data is unavailable for some dates.

The provider router tracks actual ranges per source in the manifest to avoid redundant fetches.

---

## 6. Manifest Schema

Each published partition file has a manifest record:

| Field | Type | Description |
|---|---|---|
| `run_id` | UUID | Unique write run identifier |
| `partition_key` | string | Composite partition key |
| `final_path` | string | Absolute path to the published file |
| `row_count` | int64 | Number of rows in the file |
| `min_timestamp` | timestamp | Earliest datetime in file |
| `max_timestamp` | timestamp | Latest datetime in file |
| `content_checksum` | string | SHA-256 of DataFrame content |
| `file_checksum` | string | SHA-256 of the parquet file on disk |
| `schema_version` | string | Schema version identifier |
| `idempotency_key` | string | Prevents duplicate writes |
| `source` | string | Provider source |
| `adjust` | string | Adjustment type |
| `frequency` | string | Bar frequency |
| `symbol` | string | Stock symbol |
| `layer` | string | Storage layer ("raw", "processed") |
| `state` | string | Write state: "staged", "prepared", "published", "failed" |
| `version_id` | string | Semantic version of this partition |
"""

with open("docs/data_schema_contract_v1.md", "w", encoding="utf-8") as f:
    f.write(content)
print(f"Created docs/data_schema_contract_v1.md ({len(content)} bytes)")
