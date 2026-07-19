from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pandas as pd

from src.minute_bar_incremental import (
    MinuteBarCacheKey,
    MinuteBarFetchPlan,
    build_minute_bar_fetch_plan,
    latest_cached_timestamp,
    make_minute_bar_cache_key,
    merge_minute_bars,
    slice_minute_bars,
)
from src.minute_bar_session import TradeDayPredicate


ReadCached = Callable[[MinuteBarCacheKey, pd.Timestamp, pd.Timestamp], pd.DataFrame]
WriteCached = Callable[[MinuteBarCacheKey, pd.DataFrame], None]
FetchRemote = Callable[..., pd.DataFrame]


@dataclass(frozen=True)
class MinuteBarUpdateResult:
    """Minute bar update result."""
    key: MinuteBarCacheKey
    plan: MinuteBarFetchPlan
    data: pd.DataFrame
    fetched_rows: int
    cache_rows: int
    cache_written: bool


def update_minute_bar_cache(
    *,
    symbol: str,
    frequency: str,
    start: object,
    end: object,
    source: object | None,
    adjust: object | None,
    now: object,
    read_cached: ReadCached,
    write_cached: WriteCached,
    fetch_remote: FetchRemote,
    force_refresh: bool = False,
    refresh_bars: int = 3,
    is_trade_day: TradeDayPredicate | None = None,
) -> MinuteBarUpdateResult:
    """
    Complete one-minute bar update loop:

    Provider -> Cache -> Incremental Plan -> Fetch -> Merge -> Write -> Return

    write_cached callback should perform upsert/merge write, not delete
    data outside this request range in the same partition.
    """
    key = make_minute_bar_cache_key(symbol=symbol, frequency=frequency, source=source, adjust=adjust)

    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)

    cached = read_cached(key, start_ts, end_ts)
    latest_cached = latest_cached_timestamp(cached)

    plan = build_minute_bar_fetch_plan(
        frequency=key.frequency,
        requested_start=start_ts,
        requested_end=end_ts,
        now=now,
        latest_cached=latest_cached,
        force_refresh=force_refresh,
        refresh_bars=refresh_bars,
        is_trade_day=is_trade_day,
    )

    incoming = pd.DataFrame()
    cache_written = False

    if plan.should_fetch:
        incoming = fetch_remote(
            symbol=key.symbol, frequency=key.frequency,
            start=plan.fetch_start, end=plan.fetch_end,
            source=key.source, adjust=key.adjust,
        )
        merged = merge_minute_bars(cached, incoming)
        if not incoming.empty:
            write_cached(key, merged)
            cache_written = True
    else:
        merged = merge_minute_bars(cached, None)

    requested = slice_minute_bars(
        merged,
        start=start_ts,
        end=min(end_ts, plan.latest_completed_end),
    )

    return MinuteBarUpdateResult(
        key=key, plan=plan, data=requested,
        fetched_rows=len(incoming),
        cache_rows=len(merged),
        cache_written=cache_written,
    )
