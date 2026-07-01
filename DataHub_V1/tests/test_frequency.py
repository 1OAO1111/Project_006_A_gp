# tests/test_frequency.py

import pytest
import pandas as pd

from src.frequency import (
    normalize_freq,
    get_freq_spec,
    is_minute_freq,
    is_daily_freq,
    is_weekly_freq,
    is_monthly_freq,
    is_date_based_freq,
    to_timestamp,
    next_minute_fetch_start,
    next_week_fetch_start,
    next_month_fetch_start,
    previous_fetch_end_before_coverage,
    next_fetch_start_after_coverage,
    should_fetch_range,
    build_simple_incremental_range,
)


# ===== normalize_freq =====

class TestNormalizeFreq:
    def test_exact_match(self):
        assert normalize_freq("1m") == "1m"
        assert normalize_freq("5m") == "5m"
        assert normalize_freq("15m") == "15m"
        assert normalize_freq("30m") == "30m"
        assert normalize_freq("60m") == "60m"
        assert normalize_freq("1d") == "1d"
        assert normalize_freq("1w") == "1w"
        assert normalize_freq("1mo") == "1mo"

    def test_minute_aliases(self):
        assert normalize_freq("min") == "1m"
        assert normalize_freq("1min") == "1m"
        assert normalize_freq("5min") == "5m"
        assert normalize_freq("15min") == "15m"
        assert normalize_freq("30min") == "30m"
        assert normalize_freq("60min") == "60m"

    def test_daily_aliases(self):
        assert normalize_freq("d") == "1d"
        assert normalize_freq("day") == "1d"
        assert normalize_freq("daily") == "1d"

    def test_weekly_aliases(self):
        assert normalize_freq("w") == "1w"
        assert normalize_freq("week") == "1w"
        assert normalize_freq("weekly") == "1w"

    def test_monthly_aliases(self):
        assert normalize_freq("m") == "1mo"
        assert normalize_freq("mo") == "1mo"
        assert normalize_freq("month") == "1mo"
        assert normalize_freq("monthly") == "1mo"

    def test_uppercase(self):
        assert normalize_freq("1D") == "1d"
        assert normalize_freq("5M") == "5m"
        assert normalize_freq("1W") == "1w"
        assert normalize_freq("1MO") == "1mo"

    def test_whitespace(self):
        assert normalize_freq("  1d  ") == "1d"

    def test_none_raises(self):
        with pytest.raises(ValueError, match="cannot be None"):
            normalize_freq(None)

    def test_invalid_raises(self):
        with pytest.raises(ValueError, match="Unsupported freq"):
            normalize_freq("invalid")


# ===== get_freq_spec =====

class TestGetFreqSpec:
    def test_minute_specs(self):
        for f in ["1m", "5m", "15m", "30m", "60m"]:
            spec = get_freq_spec(f)
            assert spec.group == "minute"
            assert spec.delta is not None

    def test_daily_spec(self):
        spec = get_freq_spec("1d")
        assert spec.group == "daily"
        assert spec.delta == pd.Timedelta(days=1)

    def test_weekly_and_monthly_no_delta(self):
        assert get_freq_spec("1w").delta is None
        assert get_freq_spec("1mo").delta is None


# ===== is_* helpers =====

class TestIsHelpers:
    def test_is_minute_freq(self):
        assert is_minute_freq("1m") is True
        assert is_minute_freq("5m") is True
        assert is_minute_freq("1d") is False
        assert is_minute_freq("1w") is False
        assert is_minute_freq("1mo") is False

    def test_is_daily_freq(self):
        assert is_daily_freq("1d") is True
        assert is_daily_freq("5m") is False

    def test_is_weekly_freq(self):
        assert is_weekly_freq("1w") is True
        assert is_weekly_freq("1d") is False

    def test_is_monthly_freq(self):
        assert is_monthly_freq("1mo") is True
        assert is_monthly_freq("1w") is False

    def test_is_date_based_freq(self):
        assert is_date_based_freq("1d") is True
        assert is_date_based_freq("1w") is True
        assert is_date_based_freq("1mo") is True
        assert is_date_based_freq("5m") is False


# ===== to_timestamp =====

class TestToTimestamp:
    def test_string(self):
        assert to_timestamp("2024-01-05") == pd.Timestamp("2024-01-05")

    def test_none_raises(self):
        with pytest.raises(ValueError, match="cannot be None"):
            to_timestamp(None)


# ===== next_minute_fetch_start =====

class TestNextMinuteFetchStart:
    def test_5m(self):
        result = next_minute_fetch_start("5m", "2024-01-02 09:35:00")
        assert result == pd.Timestamp("2024-01-02 09:40:00")

    def test_15m(self):
        result = next_minute_fetch_start("15m", "2024-01-02 10:00:00")
        assert result == pd.Timestamp("2024-01-02 10:15:00")

    def test_60m(self):
        result = next_minute_fetch_start("60m", "2024-01-02 09:00:00")
        assert result == pd.Timestamp("2024-01-02 10:00:00")

    def test_non_minute_raises(self):
        with pytest.raises(ValueError, match="only supports minute freq"):
            next_minute_fetch_start("1d", "2024-01-02")

    def test_none_coverage_end_raises(self):
        with pytest.raises(ValueError, match="cannot be None"):
            next_minute_fetch_start("5m", None)


# ===== next_week_fetch_start =====

class TestNextWeekFetchStart:
    def test_mid_week(self):
        # Wednesday -> next Monday
        result = next_week_fetch_start("2024-01-03")
        assert result == pd.Timestamp("2024-01-08")

    def test_monday(self):
        # Monday -> next Monday
        result = next_week_fetch_start("2024-01-08")
        assert result == pd.Timestamp("2024-01-15")

    def test_sunday(self):
        # Sunday -> next Monday
        result = next_week_fetch_start("2024-01-07")
        assert result == pd.Timestamp("2024-01-08")

    def test_weekend(self):
        # Saturday -> next Monday
        result = next_week_fetch_start("2024-01-06")
        assert result == pd.Timestamp("2024-01-08")


# ===== next_month_fetch_start =====

class TestNextMonthFetchStart:
    def test_mid_month(self):
        result = next_month_fetch_start("2024-01-15")
        assert result == pd.Timestamp("2024-02-01")

    def test_last_day(self):
        result = next_month_fetch_start("2024-01-31")
        assert result == pd.Timestamp("2024-02-01")

    def test_cross_year(self):
        result = next_month_fetch_start("2024-12-15")
        assert result == pd.Timestamp("2025-01-01")


# ===== previous_fetch_end_before_coverage =====

class TestPreviousFetchEndBeforeCoverage:
    def test_minute_5m(self):
        result = previous_fetch_end_before_coverage("5m", "2024-01-02 10:00:00")
        assert result == pd.Timestamp("2024-01-02 09:55:00")

    def test_minute_1m(self):
        result = previous_fetch_end_before_coverage("1m", "2024-01-02 10:00:00")
        assert result == pd.Timestamp("2024-01-02 09:59:00")

    def test_daily(self):
        result = previous_fetch_end_before_coverage("1d", "2024-01-05")
        assert result == pd.Timestamp("2024-01-04")

    def test_weekly(self):
        result = previous_fetch_end_before_coverage("1w", "2024-01-08")
        assert result == pd.Timestamp("2024-01-07")

    def test_monthly(self):
        result = previous_fetch_end_before_coverage("1mo", "2024-02-01")
        assert result == pd.Timestamp("2024-01-31")

    def test_none_coverage_start_raises(self):
        with pytest.raises(ValueError, match="cannot be None"):
            previous_fetch_end_before_coverage("5m", None)


# ===== next_fetch_start_after_coverage =====

class TestNextFetchStartAfterCoverage:
    def test_minute_5m(self):
        result = next_fetch_start_after_coverage("5m", "2024-01-02 09:35:00", request_end="2024-01-02 10:00:00")
        assert result == pd.Timestamp("2024-01-02 09:40:00")

    def test_daily(self):
        result = next_fetch_start_after_coverage("1d", "2024-01-05", request_end="2024-06-30")
        assert result == pd.Timestamp("2024-01-06")

    def test_daily_beyond_request(self):
        result = next_fetch_start_after_coverage("1d", "2024-06-30", request_end="2024-06-30")
        assert result is None

    def test_weekly(self):
        result = next_fetch_start_after_coverage("1w", "2024-01-05", request_end="2024-06-30")
        assert result == pd.Timestamp("2024-01-08")

    def test_monthly(self):
        result = next_fetch_start_after_coverage("1mo", "2024-01-31", request_end="2024-12-31")
        assert result == pd.Timestamp("2024-02-01")

    def test_none_coverage_end_returns_none(self):
        result = next_fetch_start_after_coverage("5m", None, request_end="2024-01-02")
        assert result is None


# ===== should_fetch_range =====

class TestShouldFetchRange:
    def test_valid(self):
        assert should_fetch_range("2024-01-01", "2024-01-31") is True

    def test_equal(self):
        assert should_fetch_range("2024-01-01", "2024-01-01") is True

    def test_inverted(self):
        assert should_fetch_range("2024-01-31", "2024-01-01") is False

    def test_none_start(self):
        assert should_fetch_range(None, "2024-01-31") is False

    def test_none_end(self):
        assert should_fetch_range("2024-01-01", None) is False


# ===== build_simple_incremental_range =====

class TestBuildSimpleIncrementalRange:
    def test_no_coverage_full_range(self):
        ranges = build_simple_incremental_range(
            freq="5m",
            request_start="2024-01-02 09:30:00",
            request_end="2024-01-02 10:00:00",
        )
        assert ranges == [
            (pd.Timestamp("2024-01-02 09:30:00"), pd.Timestamp("2024-01-02 10:00:00")),
        ]

    def test_fully_covered(self):
        ranges = build_simple_incremental_range(
            freq="5m",
            request_start="2024-01-02 09:30:00",
            request_end="2024-01-02 10:00:00",
            coverage_start="2024-01-02 09:30:00",
            coverage_end="2024-01-02 10:00:00",
        )
        assert ranges == []

    def test_right_increment(self):
        ranges = build_simple_incremental_range(
            freq="5m",
            request_start="2024-01-02 09:30:00",
            request_end="2024-01-02 10:00:00",
            coverage_start="2024-01-02 09:30:00",
            coverage_end="2024-01-02 09:45:00",
        )
        assert ranges == [
            (pd.Timestamp("2024-01-02 09:50:00"), pd.Timestamp("2024-01-02 10:00:00")),
        ]

    def test_left_gap(self):
        ranges = build_simple_incremental_range(
            freq="5m",
            request_start="2024-01-02 09:00:00",
            request_end="2024-01-02 09:30:00",
            coverage_start="2024-01-02 09:30:00",
            coverage_end="2024-01-02 10:00:00",
        )
        assert ranges == [
            (pd.Timestamp("2024-01-02 09:00:00"), pd.Timestamp("2024-01-02 09:25:00")),
        ]

    def test_force_refresh(self):
        ranges = build_simple_incremental_range(
            freq="5m",
            request_start="2024-01-02 09:30:00",
            request_end="2024-01-02 10:00:00",
            coverage_start="2024-01-02 09:30:00",
            coverage_end="2024-01-02 10:00:00",
            force_refresh=True,
        )
        assert ranges == [
            (pd.Timestamp("2024-01-02 09:30:00"), pd.Timestamp("2024-01-02 10:00:00")),
        ]

    def test_weekly_right_increment(self):
        ranges = build_simple_incremental_range(
            freq="1w",
            request_start="2024-01-01",
            request_end="2024-01-31",
            coverage_start="2024-01-01",
            coverage_end="2024-01-05",
        )
        assert ranges == [
            (pd.Timestamp("2024-01-08"), pd.Timestamp("2024-01-31")),
        ]

    def test_monthly_right_increment(self):
        ranges = build_simple_incremental_range(
            freq="1mo",
            request_start="2024-01-01",
            request_end="2024-03-31",
            coverage_start="2024-01-01",
            coverage_end="2024-01-31",
        )
        assert ranges == [
            (pd.Timestamp("2024-02-01"), pd.Timestamp("2024-03-31")),
        ]
