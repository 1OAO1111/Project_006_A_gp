from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from typing import Iterable

import pandas as pd

from src.frequency import normalize_freq
from src.minute_bar_incremental import canonical_adjust
from src.minute_bar_session import (
    TradeDayPredicate,
    expected_bar_ends,
    is_minute_frequency,
)


@dataclass(frozen=True)
class MinuteBarBackfillTask:
    """Single minute bar backfill task."""

    task_id: str
    symbol: str
    frequency: str
    start: pd.Timestamp
    end: pd.Timestamp
    source: str
    adjust: str

    def to_dict(self) -> dict[str, object]:
        return {
            "task_id": self.task_id,
            "symbol": self.symbol,
            "frequency": self.frequency,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "source": self.source,
            "adjust": self.adjust,
        }


def _normalize_symbol(symbol: object) -> str:
    value = str(symbol).strip().upper()
    if not value:
        raise ValueError("symbol cannot be empty")
    return value


def _normalize_source(source: object | None) -> str:
    value = str(source or "auto").strip().lower()
    return value or "auto"


def make_backfill_task_id(
    *,
    symbol: str,
    frequency: str,
    start: object,
    end: object,
    source: str,
    adjust: str,
) -> str:
    """Generate a stable task ID for deduplication and resume."""
    payload = "|".join([
        _normalize_symbol(symbol),
        normalize_freq(frequency),
        pd.Timestamp(start).isoformat(),
        pd.Timestamp(end).isoformat(),
        _normalize_source(source),
        canonical_adjust(adjust),
    ])
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return digest[:24]


def make_backfill_job_id(
    *,
    symbols: Iterable[str],
    frequency: str,
    start: object,
    end: object,
    source: str,
    adjust: object | None,
) -> str:
    """Generate a stable batch backfill job ID."""
    normalized_symbols = sorted({
        _normalize_symbol(s) for s in symbols
    })
    payload = "|".join([
        ",".join(normalized_symbols),
        normalize_freq(frequency),
        pd.Timestamp(start).isoformat(),
        pd.Timestamp(end).isoformat(),
        _normalize_source(source),
        canonical_adjust(adjust),
    ])
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"minute-backfill-{digest[:20]}"


def build_minute_bar_backfill_plan(
    *,
    symbols: Iterable[str],
    frequency: str,
    start: object,
    end: object,
    source: str = "auto",
    adjust: object | None = None,
    is_trade_day: TradeDayPredicate | None = None,
) -> tuple[MinuteBarBackfillTask, ...]:
    """
    Generate minute bar backfill tasks by symbol and trading day.

    Each stock/day produces at most one task with these properties:
    - Automatically skips non-trading days
    - Automatically skips ranges with no valid K-line time slots
    - Start and end aligned to actual bar end times
    - Mid-day break does not create separate intervals
    - Same parameters produce stable task IDs
    """
    normalized_frequency = normalize_freq(frequency)
    if not is_minute_frequency(normalized_frequency):
        raise ValueError(f"Not a minute frequency: {frequency!r}")

    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    if pd.isna(start_ts) or pd.isna(end_ts):
        raise ValueError("start/end cannot be NaT")
    if start_ts > end_ts:
        raise ValueError(f"start cannot exceed end: {start_ts} > {end_ts}")

    normalized_source = _normalize_source(source)
    normalized_adjust = canonical_adjust(adjust)

    # Deduplicate symbols while preserving order
    normalized_symbols: list[str] = []
    seen_symbols: set[str] = set()
    for symbol in symbols:
        ns = _normalize_symbol(symbol)
        if ns not in seen_symbols:
            seen_symbols.add(ns)
            normalized_symbols.append(ns)
    if not normalized_symbols:
        raise ValueError("symbols cannot be empty")

    tasks: list[MinuteBarBackfillTask] = []
    current_day = start_ts.date()
    final_day = end_ts.date()

    while current_day <= final_day:
        day_start = pd.Timestamp(current_day)
        day_end = day_start + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
        segment_start = max(start_ts, day_start)
        segment_end = min(end_ts, day_end)

        bar_ends = expected_bar_ends(
            segment_start, segment_end, normalized_frequency,
            is_trade_day=is_trade_day,
        )

        if not bar_ends.empty:
            task_start = pd.Timestamp(bar_ends[0])
            task_end = pd.Timestamp(bar_ends[-1])

            for symbol in normalized_symbols:
                task_id = make_backfill_task_id(
                    symbol=symbol,
                    frequency=normalized_frequency,
                    start=task_start,
                    end=task_end,
                    source=normalized_source,
                    adjust=normalized_adjust,
                )
                tasks.append(MinuteBarBackfillTask(
                    task_id=task_id,
                    symbol=symbol,
                    frequency=normalized_frequency,
                    start=task_start,
                    end=task_end,
                    source=normalized_source,
                    adjust=normalized_adjust,
                ))

        current_day += timedelta(days=1)

    return tuple(tasks)
