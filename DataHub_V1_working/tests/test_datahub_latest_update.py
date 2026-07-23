from __future__ import annotations

from unittest.mock import Mock

import pandas as pd
import pytest

from src.datahub import DataHub


class WeekdayTradeCalendar:
    """仅用于 latest update 单元测试的简化工作日历。"""

    @staticmethod
    def clip_to_trade_range(start, end):
        days = pd.bdate_range(
            pd.Timestamp(start).normalize(),
            pd.Timestamp(end).normalize(),
        )
        if len(days) == 0:
            return None
        return pd.Timestamp(days[0]), pd.Timestamp(days[-1])

    @staticmethod
    def next_trade_day_after(day, upper_bound=None):
        start = pd.Timestamp(day).normalize() + pd.Timedelta(days=1)
        end = (
            pd.Timestamp(upper_bound).normalize()
            if upper_bound is not None
            else start + pd.Timedelta(days=10)
        )
        days = pd.bdate_range(start, end)
        if len(days) == 0:
            return None
        return pd.Timestamp(days[0])


class FakeStorage:
    def __init__(self, frame=None):
        self.frame = frame
        self.calls = []

    def read_bars(self, **kwargs):
        self.calls.append(kwargs)
        if self.frame is None:
            return pd.DataFrame()
        return self.frame.copy()


def make_hub() -> DataHub:
    hub = DataHub.__new__(DataHub)
    hub.trade_calendar = WeekdayTradeCalendar()
    hub.storage = FakeStorage()
    return hub


def sample_frame(datetime_value="2026-06-26 15:00:00"):
    return pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "market": ["SZ"],
            "datetime": [pd.Timestamp(datetime_value)],
            "freq": ["1d"],
            "open": [10.0],
            "high": [10.2],
            "low": [9.9],
            "close": [10.1],
            "volume": [100],
            "amount": [1010.0],
            "source": ["test"],
            "adjust": ["none"],
        }
    )


def test_auto_latest_end_weekend_minute_returns_friday_close():
    hub = make_hub()

    result = hub._get_auto_latest_end(
        "5m",
        now="2026-06-27 10:00:00",  # Saturday
    )

    assert result == pd.Timestamp("2026-06-26 15:00:00")


def test_auto_latest_end_before_first_minute_bar_returns_previous_close():
    hub = make_hub()

    result = hub._get_auto_latest_end(
        "5m",
        now="2026-06-29 09:32:00",  # Monday
    )

    assert result == pd.Timestamp("2026-06-26 15:00:00")


def test_auto_latest_end_during_morning_uses_completed_bar():
    hub = make_hub()

    result = hub._get_auto_latest_end(
        "5m",
        now="2026-06-29 10:02:00",
    )

    assert result == pd.Timestamp("2026-06-29 10:00:00")


def test_auto_latest_end_during_lunch_stops_at_1130():
    hub = make_hub()

    result = hub._get_auto_latest_end(
        "5m",
        now="2026-06-29 12:30:00",
    )

    assert result == pd.Timestamp("2026-06-29 11:30:00")


def test_update_latest_without_cache_and_without_start_raises():
    hub = make_hub()
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub._get_latest_cached_datetime = Mock(return_value=None)

    with pytest.raises(ValueError, match="必须提供 start"):
        hub.update_latest_bars("000001.SZ", "1d")


def test_update_latest_without_cache_uses_given_start():
    hub = make_hub()
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub._get_latest_cached_datetime = Mock(return_value=None)
    hub.get_bars = Mock(return_value=sample_frame())

    result = hub.update_latest_bars(
        "000001.SZ",
        "1d",
        start="2026-06-01",
    )

    assert len(result) == 1
    hub.get_bars.assert_called_once_with(
        symbol="000001.SZ",
        freq="1d",
        start=pd.Timestamp("2026-06-01"),
        end=pd.Timestamp("2026-06-26"),
        adjust="none",
        source="auto",
        force_refresh=False,
    )


def test_update_latest_minute_starts_after_latest_cached_bar():
    hub = make_hub()
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-26 10:00:00")
    )
    hub._get_latest_cached_datetime = Mock(
        return_value=pd.Timestamp("2026-06-26 09:55:00")
    )
    hub.get_bars = Mock(return_value=sample_frame())

    hub.update_latest_bars("000001.SZ", "5m")

    call = hub.get_bars.call_args.kwargs
    assert call["start"] == pd.Timestamp("2026-06-26 10:00:00")
    assert call["end"] == pd.Timestamp("2026-06-26 10:00:00")


def test_update_latest_daily_uses_next_trade_day():
    hub = make_hub()
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-29")
    )
    hub._get_latest_cached_datetime = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub.get_bars = Mock(return_value=sample_frame())

    hub.update_latest_bars("000001.SZ", "1d")

    call = hub.get_bars.call_args.kwargs
    assert call["start"] == pd.Timestamp("2026-06-29")
    assert call["end"] == pd.Timestamp("2026-06-29")


def test_update_latest_when_current_returns_cache_without_fetch():
    hub = make_hub()
    hub.storage = FakeStorage(sample_frame("2026-06-26"))
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub._get_latest_cached_datetime = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub.get_bars = Mock()

    result = hub.update_latest_bars("000001.SZ", "1d")

    assert len(result) == 1
    assert result["datetime"].duplicated().sum() == 0
    hub.get_bars.assert_not_called()
    assert len(hub.storage.calls) == 1


def test_force_refresh_latest_weekly_refreshes_current_period():
    hub = make_hub()
    hub._get_auto_latest_end = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub._get_latest_cached_datetime = Mock(
        return_value=pd.Timestamp("2026-06-26")
    )
    hub.get_bars = Mock(return_value=sample_frame())

    hub.update_latest_bars(
        "000001.SZ",
        "1w",
        force_refresh_latest=True,
    )

    hub.get_bars.assert_called_once_with(
        symbol="000001.SZ",
        freq="1w",
        start=pd.Timestamp("2026-06-22"),
        end=pd.Timestamp("2026-06-26"),
        adjust="none",
        source="auto",
        force_refresh=True,
    )


def test_cached_window_deduplicates_datetime():
    hub = make_hub()
    frame = pd.concat([sample_frame(), sample_frame()], ignore_index=True)
    hub.storage = FakeStorage(frame)

    result = hub._read_cached_bars_window(
        symbol="000001.SZ",
        freq="1d",
        start="2026-06-26",
        end="2026-06-26",
        adjust="none",
    )

    assert len(result) == 1
    assert result["datetime"].duplicated().sum() == 0
