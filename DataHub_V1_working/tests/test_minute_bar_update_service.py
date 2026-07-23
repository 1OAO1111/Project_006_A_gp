from datetime import date

import pandas as pd

from src.minute_bar_incremental import merge_minute_bars
from src.minute_bar_update_service import update_minute_bar_cache


def weekday(day: date) -> bool:
    return day.weekday() < 5


def make_bar(timestamp: str, close: float) -> dict:
    return {
        "symbol": "000001.SZ", "datetime": timestamp,
        "open": close, "high": close, "low": close, "close": close,
        "volume": 100, "amount": 1000, "source": "akshare",
    }


def test_update_service_closes_cache_loop():
    cache_key = ("000001.SZ", "5m", "akshare", "none")
    storage = {cache_key: pd.DataFrame([make_bar("2026-07-17 09:35:00", 10.0)])}
    fetch_calls = []

    def read_cached(key, start, end):
        frame = storage.get(key.as_tuple(), pd.DataFrame())
        return frame.copy()

    def write_cached(key, frame):
        current = storage.get(key.as_tuple(), pd.DataFrame())
        storage[key.as_tuple()] = merge_minute_bars(current, frame)

    def fetch_remote(**kwargs):
        fetch_calls.append(kwargs)
        return pd.DataFrame([
            make_bar("2026-07-17 09:40:00", 10.5),
            make_bar("2026-07-17 09:45:00", 11.0),
        ])

    result = update_minute_bar_cache(
        symbol="000001.SZ", frequency="5m",
        start="2026-07-17 09:35:00", end="2026-07-17 09:45:00",
        source="akshare", adjust=None, now="2026-07-17 09:46:00",
        read_cached=read_cached, write_cached=write_cached,
        fetch_remote=fetch_remote, is_trade_day=weekday,
    )

    assert fetch_calls[0]["start"] == pd.Timestamp("2026-07-17 09:40:00")
    assert fetch_calls[0]["end"] == pd.Timestamp("2026-07-17 09:45:00")
    assert result.cache_written is True
    assert result.data["datetime"].tolist() == [
        pd.Timestamp("2026-07-17 09:35:00"),
        pd.Timestamp("2026-07-17 09:40:00"),
        pd.Timestamp("2026-07-17 09:45:00"),
    ]
