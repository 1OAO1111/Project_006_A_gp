from datetime import date

import pandas as pd

from src.minute_bar_quality import (
    build_gap_fetch_ranges,
    inspect_minute_bar_quality,
    repair_minute_bar_frame,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def test_quality_detects_duplicate_invalid_and_ohlc():
    frame = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 09:35:00",
                "open": 10.0,
                "high": 9.0,
                "low": 10.5,
                "close": 10.0,
                "volume": -1,
                "amount": -1,
                "source": "akshare",
            },
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 09:35:00",
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 1,
                "amount": 1,
                "source": "akshare",
            },
            {
                "symbol": "000001.SZ",
                "datetime": "bad",
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 1,
                "amount": 1,
                "source": "akshare",
            },
        ]
    )

    report = inspect_minute_bar_quality(
        frame,
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:40:00",
        is_trade_day=weekday,
    )

    assert report.invalid_datetime_rows == 1
    assert report.duplicate_rows == 2
    assert report.ohlc_violation_rows == 1
    assert report.negative_volume_rows == 1
    assert report.negative_amount_rows == 1
    assert report.missing_bars.tolist() == [
        pd.Timestamp("2026-07-17 09:40:00")
    ]
    assert report.passed is False


def test_repair_removes_duplicate_and_out_of_session():
    frame = pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 09:35:00",
                "close": 10.0,
                "source": "akshare",
            },
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 09:35:00",
                "close": 10.5,
                "source": "akshare",
            },
            {
                "symbol": "000001.SZ",
                "datetime": "2026-07-17 12:00:00",
                "close": 11.0,
                "source": "akshare",
            },
        ]
    )

    repaired = repair_minute_bar_frame(frame)

    assert len(repaired) == 1
    assert repaired.iloc[0]["close"] == 10.5


def test_gap_ranges_follow_trading_bar_sequence():
    missing = pd.DatetimeIndex(
        [
            "2026-07-17 11:30:00",
            "2026-07-17 13:05:00",
            "2026-07-17 13:10:00",
            "2026-07-17 13:20:00",
        ]
    )

    ranges = build_gap_fetch_ranges(
        missing,
        "5m",
        is_trade_day=weekday,
    )

    assert ranges == [
        (
            pd.Timestamp("2026-07-17 11:30:00"),
            pd.Timestamp("2026-07-17 13:10:00"),
        ),
        (
            pd.Timestamp("2026-07-17 13:20:00"),
            pd.Timestamp("2026-07-17 13:20:00"),
        ),
    ]
