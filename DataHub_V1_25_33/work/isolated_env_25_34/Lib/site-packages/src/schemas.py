# src/schemas.py

import pyarrow as pa

BAR_COLUMNS = [
    "symbol",
    "market",
    "datetime",
    "freq",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "source",
    "adjust",
]

BAR_SCHEMA = pa.schema([
    ("symbol", pa.string()),
    ("market", pa.string()),
    ("datetime", pa.timestamp("ms")),
    ("freq", pa.string()),
    ("open", pa.float64()),
    ("high", pa.float64()),
    ("low", pa.float64()),
    ("close", pa.float64()),
    ("volume", pa.int64()),
    ("amount", pa.float64()),
    ("source", pa.string()),
    ("adjust", pa.string()),
])

SECTOR_LIST_COLUMNS = [
    "sector_code",
    "sector_name",
    "sector_type",
    "member_count",
    "source",
    "updated_at",
]

SECTOR_MEMBER_COLUMNS = [
    "sector_code",
    "sector_name",
    "sector_type",
    "member_symbol",
    "member_code",
    "source",
    "updated_at",
    "industry_level",
    "source_taxonomy",
]
