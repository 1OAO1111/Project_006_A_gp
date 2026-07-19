from datetime import date

import pandas as pd

from src.minute_bar_incremental import (
    build_minute_bar_fetch_plan,
    find_missing_minute_bars,
    make_minute_bar_cache_key,
    merge_minute_bars,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def make_bar(timestamp: str, close: float, source: str = "akshare") -> dict:
    return {
        "symbol": "000001.SZ", "datetime": timestamp,
        "open": close, "high": close, "low": close, "close": close,
        "volume": 100, "amount": 1000, "source": source,
    }


def test_cold_cache_fetches_completed_range():
    plan = build_minute_bar_fetch_plan(
        frequency="5m", requested_start="2026-07-17 09:35:00",
        requested_end="2026-07-17 10:00:00", now="2026-07-17 10:02:00",
        latest_cached=None, is_trade_day=weekday,
    )
    assert plan.should_fetch is True
    assert plan.fetch_start == pd.Timestamp("2026-07-17 09:35:00")
    assert plan.fetch_end == pd.Timestamp("2026-07-17 10:00:00")


def test_incremental_starts_after_latest_cached():
    plan = build_minute_bar_fetch_plan(
        frequency="5m", requested_start="2026-07-17 09:35:00",
        requested_end="2026-07-17 13:10:00", now="2026-07-17 13:12:00",
        latest_cached="2026-07-17 11:30:00", is_trade_day=weekday,
    )
    assert plan.fetch_start == pd.Timestamp("2026-07-17 13:05:00")
    assert plan.fetch_end == pd.Timestamp("2026-07-17 13:10:00")


def test_force_refresh_rewinds_bars():
    plan = build_minute_bar_fetch_plan(
        frequency="5m", requested_start="2026-07-17 09:35:00",
        requested_end="2026-07-17 10:30:00", now="2026-07-17 10:31:00",
        latest_cached="2026-07-17 10:25:00", force_refresh=True,
        refresh_bars=3, is_trade_day=weekday,
    )
    assert plan.fetch_start == pd.Timestamp("2026-07-17 10:15:00")
    assert plan.fetch_end == pd.Timestamp("2026-07-17 10:30:00")


def test_uncompleted_future_bars_not_requested():
    plan = build_minute_bar_fetch_plan(
        frequency="5m", requested_start="2026-07-17 10:05:00",
        requested_end="2026-07-17 15:00:00", now="2026-07-17 10:07:00",
        latest_cached="2026-07-17 10:05:00", is_trade_day=weekday,
    )
    assert plan.should_fetch is False
    assert plan.latest_completed_end == pd.Timestamp("2026-07-17 10:05:00")


def test_merge_deduplicates_and_incoming_wins():
    existing = pd.DataFrame([make_bar("2026-07-17 09:35:00", 10.0)])
    incoming = pd.DataFrame([
        make_bar("2026-07-17 09:35:00", 10.5),
        make_bar("2026-07-17 09:40:00", 11.0),
    ])
    merged = merge_minute_bars(existing, incoming)
    assert len(merged) == 2
    assert merged.loc[0, "close"] == 10.5
    assert merged.loc[1, "close"] == 11.0


def test_missing_detection_ignores_lunch():
    frame = pd.DataFrame([
        make_bar("2026-07-17 11:25:00", 10.0),
        make_bar("2026-07-17 11:30:00", 10.0),
        make_bar("2026-07-17 13:10:00", 10.0),
    ])
    missing = find_missing_minute_bars(
        frame, frequency="5m", start="2026-07-17 11:25:00",
        end="2026-07-17 13:10:00", is_trade_day=weekday,
    )
    assert missing.tolist() == [pd.Timestamp("2026-07-17 13:05:00")]


def test_cache_key_isolation():
    base = make_minute_bar_cache_key(
        symbol="000001.sz", frequency="5min", source="akshare", adjust="front",
    )
    other_source = make_minute_bar_cache_key(
        symbol="000001.SZ", frequency="5m", source="baostock", adjust="qfq",
    )
    raw = make_minute_bar_cache_key(
        symbol="000001.SZ", frequency="5m", source="akshare", adjust="raw",
    )
    assert base.as_tuple() == ("000001.SZ", "5m", "akshare", "qfq")
    assert base != other_source
    assert base != raw
