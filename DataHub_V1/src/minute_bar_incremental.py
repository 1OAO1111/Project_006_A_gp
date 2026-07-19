from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from src.frequency import normalize_freq
from src.minute_bar_session import (
    TradeDayPredicate,
    expected_bar_ends,
    is_minute_frequency,
    is_within_trading_session,
    latest_completed_bar_end,
    next_bar_end,
    previous_bar_end,
)


@dataclass(frozen=True)
class MinuteBarCacheKey:
    """Minute bar cache isolation key."""
    symbol: str
    frequency: str
    source: str
    adjust: str

    def as_tuple(self) -> tuple[str, str, str, str]:
        return (self.symbol, self.frequency, self.source, self.adjust)


@dataclass(frozen=True)
class MinuteBarFetchPlan:
    """Minute bar incremental fetch plan."""
    requested_start: pd.Timestamp
    requested_end: pd.Timestamp
    latest_completed_end: pd.Timestamp
    fetch_start: pd.Timestamp | None
    fetch_end: pd.Timestamp | None
    should_fetch: bool
    force_refresh: bool
    reason: str


def canonical_adjust(adjust: object | None) -> str:
    """Normalize adjust parameter to a stable cache value."""
    if adjust is None:
        return "none"
    value = str(adjust).strip().lower()
    mapping = {
        "": "none", "none": "none", "raw": "none", "unadjusted": "none",
        "qfq": "qfq", "front": "qfq", "forward": "qfq",
        "hfq": "hfq", "back": "hfq", "backward": "hfq",
    }
    if value not in mapping:
        raise ValueError(f"Unsupported adjust value: {adjust!r}")
    return mapping[value]


def make_minute_bar_cache_key(
    *,
    symbol: str,
    frequency: str,
    source: object | None,
    adjust: object | None,
) -> MinuteBarCacheKey:
    """Construct a standard minute bar cache key."""
    normalized_frequency = normalize_freq(frequency)
    if not is_minute_frequency(normalized_frequency):
        raise ValueError(f"Not a minute frequency: {frequency!r}")
    normalized_symbol = str(symbol).strip().upper()
    if not normalized_symbol:
        raise ValueError("symbol cannot be empty")
    normalized_source = str(source or "auto").strip().lower()
    if not normalized_source:
        normalized_source = "auto"
    return MinuteBarCacheKey(
        symbol=normalized_symbol,
        frequency=normalized_frequency,
        source=normalized_source,
        adjust=canonical_adjust(adjust),
    )


def build_minute_bar_fetch_plan(
    *,
    frequency: str,
    requested_start: object,
    requested_end: object,
    now: object,
    latest_cached: object | None,
    force_refresh: bool = False,
    refresh_bars: int = 3,
    is_trade_day: TradeDayPredicate | None = None,
) -> MinuteBarFetchPlan:
    """
    Generate minute bar incremental fetch range.

    Normal incremental: starts after last cached bar.
    force_refresh: rewinds refresh_bars bars and re-fetches.
    Request end time: truncated to latest completed bar.
    """
    normalized_frequency = normalize_freq(frequency)
    if not is_minute_frequency(normalized_frequency):
        raise ValueError(f"Not a minute frequency: {frequency!r}")
    if refresh_bars < 1:
        raise ValueError("refresh_bars must be >= 1")

    start_ts = pd.Timestamp(requested_start)
    end_ts = pd.Timestamp(requested_end)
    if pd.isna(start_ts) or pd.isna(end_ts):
        raise ValueError("requested_start/requested_end cannot be NaT")
    if start_ts > end_ts:
        raise ValueError(f"requested_start cannot exceed requested_end: {start_ts} > {end_ts}")

    completed_end = latest_completed_bar_end(now, normalized_frequency, is_trade_day=is_trade_day)
    effective_end = min(end_ts, completed_end)

    if effective_end < start_ts:
        return MinuteBarFetchPlan(
            requested_start=start_ts, requested_end=end_ts,
            latest_completed_end=completed_end,
            fetch_start=None, fetch_end=None,
            should_fetch=False, force_refresh=force_refresh,
            reason="requested range contains no completed minute bar",
        )

    if latest_cached is None or pd.isna(pd.Timestamp(latest_cached)):
        fetch_start = start_ts
        reason = "cold cache"
    else:
        cached_ts = pd.Timestamp(latest_cached)
        if force_refresh:
            fetch_start = cached_ts
            for _ in range(refresh_bars - 1):
                fetch_start = previous_bar_end(fetch_start, normalized_frequency, is_trade_day=is_trade_day)
            fetch_start = max(start_ts, fetch_start)
            reason = f"force refresh last {refresh_bars} bars"
        else:
            fetch_start = next_bar_end(cached_ts, normalized_frequency, is_trade_day=is_trade_day)
            fetch_start = max(start_ts, fetch_start)
            reason = "incremental continuation"

    if fetch_start > effective_end:
        return MinuteBarFetchPlan(
            requested_start=start_ts, requested_end=end_ts,
            latest_completed_end=completed_end,
            fetch_start=None, fetch_end=None,
            should_fetch=False, force_refresh=force_refresh,
            reason="cache already covers all completed bars",
        )

    return MinuteBarFetchPlan(
        requested_start=start_ts, requested_end=end_ts,
        latest_completed_end=completed_end,
        fetch_start=fetch_start, fetch_end=effective_end,
        should_fetch=True, force_refresh=force_refresh,
        reason=reason,
    )


def _empty_like(frames: Iterable[pd.DataFrame]) -> pd.DataFrame:
    for frame in frames:
        if frame is not None and len(frame.columns) > 0:
            return frame.iloc[0:0].copy()
    return pd.DataFrame()


def normalize_minute_bar_frame(
    frame: pd.DataFrame | None,
    *,
    start: object | None = None,
    end: object | None = None,
) -> pd.DataFrame:
    """Basic cleaning of minute bar DataFrame."""
    if frame is None or frame.empty:
        return _empty_like([frame] if frame is not None else [])

    result = frame.copy()
    if "datetime" not in result.columns:
        raise ValueError("minute bar dataframe must contain a datetime column")

    result["datetime"] = pd.to_datetime(result["datetime"], errors="coerce")
    result = result.dropna(subset=["datetime"])

    session_mask = result["datetime"].map(is_within_trading_session)
    result = result.loc[session_mask]

    if start is not None:
        result = result.loc[result["datetime"] >= pd.Timestamp(start)]
    if end is not None:
        result = result.loc[result["datetime"] <= pd.Timestamp(end)]

    return result.sort_values("datetime", kind="stable").reset_index(drop=True)


def merge_minute_bars(existing: pd.DataFrame | None, incoming: pd.DataFrame | None) -> pd.DataFrame:
    """
    Merge existing cache with newly fetched data.
    Duplicates resolved by keeping the incoming (newer) data.
    """
    existing_normalized = normalize_minute_bar_frame(existing)
    incoming_normalized = normalize_minute_bar_frame(incoming)

    if existing_normalized.empty and incoming_normalized.empty:
        return _empty_like([existing_normalized, incoming_normalized])

    if existing_normalized.empty:
        return incoming_normalized.reset_index(drop=True)
    if incoming_normalized.empty:
        return existing_normalized.reset_index(drop=True)

    columns = list(existing_normalized.columns)
    for column in incoming_normalized.columns:
        if column not in columns:
            columns.append(column)

    merged = pd.concat(
        [existing_normalized.reindex(columns=columns), incoming_normalized.reindex(columns=columns)],
        ignore_index=True, sort=False,
    )

    dedup_keys = [c for c in ("symbol", "datetime", "source") if c in merged.columns]
    if "datetime" not in dedup_keys:
        dedup_keys.append("datetime")

    merged = merged.drop_duplicates(subset=dedup_keys, keep="last")

    sort_keys = [c for c in ("symbol", "datetime", "source") if c in merged.columns]
    return merged.sort_values(sort_keys, kind="stable").reset_index(drop=True)


def latest_cached_timestamp(frame: pd.DataFrame | None) -> pd.Timestamp | None:
    """Return the latest minute bar timestamp in a cache frame."""
    normalized = normalize_minute_bar_frame(frame)
    if normalized.empty:
        return None
    return pd.Timestamp(normalized["datetime"].max())


def slice_minute_bars(frame: pd.DataFrame | None, *, start: object, end: object) -> pd.DataFrame:
    """Return data within the requested interval."""
    return normalize_minute_bar_frame(frame, start=start, end=end)


def find_missing_minute_bars(
    frame: pd.DataFrame | None,
    *,
    frequency: str,
    start: object,
    end: object,
    is_trade_day: TradeDayPredicate | None = None,
) -> pd.DatetimeIndex:
    """Detect missing minute bars. Mid-day break is excluded from gap results."""
    normalized = normalize_minute_bar_frame(frame, start=start, end=end)
    expected = expected_bar_ends(start, end, frequency, is_trade_day=is_trade_day)
    if normalized.empty:
        return expected
    observed = pd.DatetimeIndex(normalized["datetime"].drop_duplicates())
    return expected.difference(observed)
