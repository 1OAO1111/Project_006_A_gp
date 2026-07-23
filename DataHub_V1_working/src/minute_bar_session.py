from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Callable, Iterator

import pandas as pd

from src.frequency import normalize_freq


MINUTE_FREQUENCIES = frozenset({"1m", "5m", "15m", "30m", "60m"})

MORNING_START = time(9, 30)
MORNING_END = time(11, 30)

AFTERNOON_START = time(13, 0)
AFTERNOON_END = time(15, 0)

TradeDayPredicate = Callable[[date], bool]


def is_minute_frequency(frequency: str) -> bool:
    """Check if frequency is a supported minute bar frequency."""
    try:
        return normalize_freq(frequency) in MINUTE_FREQUENCIES
    except (TypeError, ValueError):
        return False


def minute_bar_delta(frequency: str) -> pd.Timedelta:
    """Convert minute frequency to pandas Timedelta."""
    normalized = normalize_freq(frequency)
    if normalized not in MINUTE_FREQUENCIES:
        raise ValueError(f"Not a minute frequency: {frequency!r}")
    return pd.Timedelta(minutes=int(normalized[:-1]))


def default_is_trade_day(day: date) -> bool:
    """Default trade day check. For unit tests and fallback only."""
    return day.weekday() < 5


def _call_is_trade_day(predicate: TradeDayPredicate | None, day: date) -> bool:
    checker = predicate or default_is_trade_day
    return bool(checker(day))


def _combine(day: date, clock: time) -> pd.Timestamp:
    return pd.Timestamp(datetime.combine(day, clock))


def previous_trade_day(day: date, *, is_trade_day: TradeDayPredicate | None = None) -> date:
    """Return the nearest previous trading day."""
    current = day - timedelta(days=1)
    for _ in range(3700):
        if _call_is_trade_day(is_trade_day, current):
            return current
        current -= timedelta(days=1)
    raise RuntimeError("Unable to find previous trade day within safety limit")


def next_trade_day(day: date, *, is_trade_day: TradeDayPredicate | None = None) -> date:
    """Return the nearest next trading day."""
    current = day + timedelta(days=1)
    for _ in range(3700):
        if _call_is_trade_day(is_trade_day, current):
            return current
        current += timedelta(days=1)
    raise RuntimeError("Unable to find next trade day within safety limit")


def iter_bar_ends_for_day(
    day: date,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> Iterator[pd.Timestamp]:
    """
    Generate all standard minute bar end times for a trading day.

    Time semantics:
    1. datetime represents bar end time;
    2. Uses Asia/Shanghai local time semantics;
    3. Currently saved as timezone-naive pandas.Timestamp;
    4. Mid-day break does not generate bar times.

    Example for 5m:
        Morning:  09:35, 09:40, ..., 11:30
        Afternoon: 13:05, 13:10, ..., 15:00
    """
    if not _call_is_trade_day(is_trade_day, day):
        return

    step = minute_bar_delta(frequency)
    sessions = (
        (_combine(day, MORNING_START), _combine(day, MORNING_END)),
        (_combine(day, AFTERNOON_START), _combine(day, AFTERNOON_END)),
    )

    for session_start, session_end in sessions:
        current = session_start + step
        while current <= session_end:
            yield current
            current += step


def is_within_trading_session(value: object) -> bool:
    """
    Check if time is within A-share daytime trading session.
    Boundaries are closed intervals.
    """
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        return False
    clock = ts.time()
    return (
        MORNING_START <= clock <= MORNING_END
        or AFTERNOON_START <= clock <= AFTERNOON_END
    )


def latest_completed_bar_end(
    now: object,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> pd.Timestamp:
    """
    Return the latest completed minute bar end time no later than now.

    Examples:
        10:07 query 5m -> returns 10:05
        12:30 query 5m -> returns 11:30
        Weekend query -> returns previous trading day 15:00
        Before open -> returns previous trading day 15:00
    """
    now_ts = pd.Timestamp(now)
    if pd.isna(now_ts):
        raise ValueError("now cannot be NaT")

    day = now_ts.date()
    if _call_is_trade_day(is_trade_day, day):
        completed = [
            v for v in iter_bar_ends_for_day(day, frequency, is_trade_day=is_trade_day)
            if v <= now_ts
        ]
        if completed:
            return completed[-1]

    previous_day = previous_trade_day(day, is_trade_day=is_trade_day)
    previous_day_bars = list(iter_bar_ends_for_day(previous_day, frequency, is_trade_day=is_trade_day))
    return previous_day_bars[-1]


def next_bar_end(
    after: object,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> pd.Timestamp:
    """Return the next standard minute bar end time strictly after after."""
    ts = pd.Timestamp(after)
    if pd.isna(ts):
        raise ValueError("after cannot be NaT")

    day = ts.date()
    if _call_is_trade_day(is_trade_day, day):
        for candidate in iter_bar_ends_for_day(day, frequency, is_trade_day=is_trade_day):
            if candidate > ts:
                return candidate

    next_day = next_trade_day(day, is_trade_day=is_trade_day)
    return next(iter_bar_ends_for_day(next_day, frequency, is_trade_day=is_trade_day))


def previous_bar_end(
    before: object,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> pd.Timestamp:
    """Return the previous standard minute bar end time strictly before before."""
    ts = pd.Timestamp(before)
    if pd.isna(ts):
        raise ValueError("before cannot be NaT")

    day = ts.date()
    if _call_is_trade_day(is_trade_day, day):
        candidates = [
            c for c in iter_bar_ends_for_day(day, frequency, is_trade_day=is_trade_day)
            if c < ts
        ]
        if candidates:
            return candidates[-1]

    previous_day = previous_trade_day(day, is_trade_day=is_trade_day)
    previous_day_bars = list(iter_bar_ends_for_day(previous_day, frequency, is_trade_day=is_trade_day))
    return previous_day_bars[-1]


def expected_bar_ends(
    start: object,
    end: object,
    frequency: str,
    *,
    is_trade_day: TradeDayPredicate | None = None,
) -> pd.DatetimeIndex:
    """
    Generate theoretically expected minute bar end times in a range.
    Mid-day break is NOT flagged as a gap.
    """
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    if pd.isna(start_ts) or pd.isna(end_ts):
        raise ValueError("start/end cannot be NaT")
    if start_ts > end_ts:
        raise ValueError(f"start cannot be greater than end: {start_ts} > {end_ts}")

    values: list[pd.Timestamp] = []
    current_day = start_ts.date()
    end_day = end_ts.date()

    while current_day <= end_day:
        if _call_is_trade_day(is_trade_day, current_day):
            for candidate in iter_bar_ends_for_day(current_day, frequency, is_trade_day=is_trade_day):
                if start_ts <= candidate <= end_ts:
                    values.append(candidate)
        current_day += timedelta(days=1)

    return pd.DatetimeIndex(values, name="datetime")
