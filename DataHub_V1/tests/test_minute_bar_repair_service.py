from datetime import date

import pandas as pd

from src.minute_bar_incremental import make_minute_bar_cache_key
from src.minute_bar_repair_service import repair_minute_bar_partition
from src.minute_bar_storage import MinuteBarParquetStore


def weekday(day: date) -> bool:
    return day.weekday() < 5


def make_bar(timestamp: str, close: float) -> dict:
    return {
        "symbol": "000001.SZ",
        "datetime": timestamp,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": 100,
        "amount": 1000,
        "source": "akshare",
    }


def test_repair_service_refetches_gap_and_replaces_partition(tmp_path):
    store = MinuteBarParquetStore(tmp_path)
    key = make_minute_bar_cache_key(
        symbol="000001.SZ",
        frequency="5m",
        source="akshare",
        adjust=None,
    )

    store.replace(
        key,
        pd.DataFrame(
            [
                make_bar("2026-07-17 09:35:00", 10.0),
                make_bar("2026-07-17 09:45:00", 11.0),
            ]
        ),
    )

    calls = []

    def fetch_remote(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame(
            [
                make_bar("2026-07-17 09:40:00", 10.5)
            ]
        )

    result = repair_minute_bar_partition(
        store=store,
        key=key,
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        fetch_remote=fetch_remote,
        is_trade_day=weekday,
    )

    assert result.before.missing_bar_count == 1
    assert result.after.missing_bar_count == 0
    assert result.after.passed is True
    assert result.written is True
    assert len(calls) == 1
    assert calls[0]["start"] == pd.Timestamp(
        "2026-07-17 09:40:00"
    )
    assert calls[0]["end"] == pd.Timestamp(
        "2026-07-17 09:40:00"
    )
    assert result.data["datetime"].tolist() == [
        pd.Timestamp("2026-07-17 09:35:00"),
        pd.Timestamp("2026-07-17 09:40:00"),
        pd.Timestamp("2026-07-17 09:45:00"),
    ]
