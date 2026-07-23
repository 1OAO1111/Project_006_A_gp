from datetime import date

import pandas as pd

from src.minute_bar_incremental import make_minute_bar_cache_key
from src.minute_bar_storage import MinuteBarParquetStore


def make_frame(close: float = 10.0) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 09:35:00",
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 100,
                "amount": 1000,
                "source": "akshare",
            }
        ]
    )


def test_parquet_round_trip(tmp_path):
    store = MinuteBarParquetStore(tmp_path)
    key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust=None,
    )

    result = store.upsert(key, make_frame())

    assert result.written is True
    assert store.exists(key) is True
    assert store.latest_timestamp(key) == pd.Timestamp(
        "2026-07-17 09:35:00"
    )

    loaded = store.read(
        key,
        "2026-07-17 09:35:00",
        "2026-07-17 09:35:00",
    )
    assert len(loaded) == 1


def test_upsert_is_idempotent(tmp_path):
    store = MinuteBarParquetStore(tmp_path)
    key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust=None,
    )

    first = store.upsert(key, make_frame())
    second = store.upsert(key, make_frame())

    assert first.written is True
    assert second.written is False
    assert second.rows_after == 1


def test_incoming_duplicate_overwrites_existing(tmp_path):
    store = MinuteBarParquetStore(tmp_path)
    key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust=None,
    )

    store.upsert(key, make_frame(10.0))
    store.upsert(key, make_frame(10.5))

    loaded = store.read(key)
    assert len(loaded) == 1
    assert loaded.iloc[0]["close"] == 10.5


def test_partition_isolates_source_and_adjust(tmp_path):
    store = MinuteBarParquetStore(tmp_path)

    raw_key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust=None,
    )
    qfq_key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust="qfq",
    )

    raw = make_frame(10.0)
    qfq = make_frame(8.0)

    store.upsert(raw_key, raw)
    store.upsert(qfq_key, qfq)

    assert store.data_file(raw_key) != store.data_file(qfq_key)
    assert store.read(raw_key).iloc[0]["close"] == 10.0
    assert store.read(qfq_key).iloc[0]["close"] == 8.0
