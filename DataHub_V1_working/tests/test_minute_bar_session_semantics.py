from datetime import date

import pandas as pd

from src.minute_bar_session import (
    expected_bar_ends,
    latest_completed_bar_end,
    next_bar_end,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def test_latest_completed_bar_during_morning():
    result = latest_completed_bar_end(
        "2026-07-17 10:07:00", "5m", is_trade_day=weekday,
    )
    assert result == pd.Timestamp("2026-07-17 10:05:00")


def test_latest_completed_bar_during_lunch():
    result = latest_completed_bar_end(
        "2026-07-17 12:30:00", "5m", is_trade_day=weekday,
    )
    assert result == pd.Timestamp("2026-07-17 11:30:00")


def test_before_open_uses_previous_trade_day():
    result = latest_completed_bar_end(
        "2026-07-20 09:00:00", "5m", is_trade_day=weekday,
    )
    assert result == pd.Timestamp("2026-07-17 15:00:00")


def test_weekend_uses_friday_close():
    result = latest_completed_bar_end(
        "2026-07-19 14:00:00", "15m", is_trade_day=weekday,
    )
    assert result == pd.Timestamp("2026-07-17 15:00:00")


def test_next_bar_crosses_lunch_break():
    result = next_bar_end(
        "2026-07-17 11:30:00", "5m", is_trade_day=weekday,
    )
    assert result == pd.Timestamp("2026-07-17 13:05:00")


def test_expected_bars_exclude_lunch_break():
    result = expected_bar_ends(
        "2026-07-17 11:20:00", "2026-07-17 13:10:00", "5m", is_trade_day=weekday,
    )
    assert result.tolist() == [
        pd.Timestamp("2026-07-17 11:20:00"),
        pd.Timestamp("2026-07-17 11:25:00"),
        pd.Timestamp("2026-07-17 11:30:00"),
        pd.Timestamp("2026-07-17 13:05:00"),
        pd.Timestamp("2026-07-17 13:10:00"),
    ]
