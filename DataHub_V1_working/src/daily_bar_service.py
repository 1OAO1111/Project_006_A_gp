from __future__ import annotations

from datetime import date
from typing import Iterable

import pandas as pd

from src.daily_bar_store import DAILY_BAR_COLUMNS, DailyBarStore


class DailyBarServiceError(RuntimeError):
    """Base exception for DailyBarService."""


class DailyBarService:
    """Application service for fetching, storing and checking Daily Bars."""

    REQUIRED_PRICE_COLUMNS = ("open", "high", "low", "close")

    def __init__(self, *, store: DailyBarStore, provider) -> None:
        self.store = store
        self.provider = provider

    def update_daily_bars(
        self,
        symbol: str,
        start,
        end,
        *,
        adjustflag: str = "3",
    ) -> pd.DataFrame:
        start_ts = pd.Timestamp(start).normalize()
        end_ts = pd.Timestamp(end).normalize()
        if start_ts > end_ts:
            raise ValueError("start cannot be later than end")
        fetch = getattr(self.provider, "fetch_daily_bars", None)
        if not callable(fetch):
            fetch = getattr(self.provider, "get_daily_bars", None)
        if not callable(fetch):
            raise DailyBarServiceError(
                "provider must expose fetch_daily_bars() or get_daily_bars()"
            )
        bars = fetch(
            symbol,
            start_ts,
            end_ts,
            adjustflag=str(adjustflag),
        )
        normalized = self.store.normalize_daily_bars(
            bars, adjustflag=str(adjustflag), source=getattr(self.provider, "name", None)
        )
        if not normalized.empty:
            self.store.save_daily_bars(normalized)
        return normalized

    def update_daily_bars_incremental(
        self,
        symbol: str,
        *,
        end=None,
        start_if_empty=None,
        adjustflag: str = "3",
    ) -> pd.DataFrame:
        end_ts = pd.Timestamp(end if end is not None else date.today()).normalize()
        latest = self.store.get_latest_trade_date(symbol, adjustflag=str(adjustflag))
        if latest is None:
            if start_if_empty is None:
                raise ValueError(
                    "start_if_empty is required when no local daily bars exist"
                )
            start_ts = pd.Timestamp(start_if_empty).normalize()
        else:
            start_ts = pd.Timestamp(latest).normalize() + pd.Timedelta(days=1)
        if start_ts > end_ts:
            return pd.DataFrame(columns=DAILY_BAR_COLUMNS)
        return self.update_daily_bars(
            symbol, start_ts, end_ts, adjustflag=adjustflag
        )

    def update_daily_bars_batch(
        self,
        symbols: Iterable[str],
        start,
        end,
        *,
        adjustflag: str = "3",
        continue_on_error: bool = True,
    ) -> dict:
        return self._run_batch(
            symbols,
            lambda symbol: self.update_daily_bars(
                symbol, start, end, adjustflag=adjustflag
            ),
            continue_on_error=continue_on_error,
        )

    def update_daily_bars_incremental_batch(
        self,
        symbols: Iterable[str],
        *,
        end=None,
        start_if_empty=None,
        adjustflag: str = "3",
        continue_on_error: bool = True,
    ) -> dict:
        return self._run_batch(
            symbols,
            lambda symbol: self.update_daily_bars_incremental(
                symbol,
                end=end,
                start_if_empty=start_if_empty,
                adjustflag=adjustflag,
            ),
            continue_on_error=continue_on_error,
        )

    @staticmethod
    def _normalize_symbols(symbols: Iterable[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in symbols:
            symbol = DailyBarStore._normalize_symbol(item)
            if symbol not in seen:
                seen.add(symbol)
                result.append(symbol)
        return result

    def _run_batch(self, symbols, update_one, *, continue_on_error: bool) -> dict:
        normalized = self._normalize_symbols(symbols)
        succeeded: list[dict] = []
        failed: list[dict] = []
        total_rows = 0
        for symbol in normalized:
            try:
                frame = update_one(symbol)
                rows = int(len(frame))
                total_rows += rows
                succeeded.append({"symbol": symbol, "rows": rows})
            except Exception as exc:  # noqa: BLE001
                failed.append(
                    {
                        "symbol": symbol,
                        "error": str(exc),
                        "error_type": type(exc).__name__,
                    }
                )
                if not continue_on_error:
                    break
        return {
            "requested": len(normalized),
            "succeeded_count": len(succeeded),
            "failed_count": len(failed),
            "rows": total_rows,
            "succeeded": succeeded,
            "failed": failed,
        }

    def get_daily_bars(
        self,
        symbol: str,
        start=None,
        end=None,
        *,
        adjustflag: str | None = None,
    ) -> pd.DataFrame:
        return self.store.get_daily_bars(
            symbol, start, end, adjustflag=adjustflag
        )

    def get_daily_bar_quality(
        self,
        symbol: str,
        start,
        end,
        *,
        adjustflag: str = "3",
        expected_trade_dates: Iterable | None = None,
    ) -> dict:
        bars = self.store.get_daily_bars(
            symbol, start, end, adjustflag=str(adjustflag)
        )
        return evaluate_daily_bar_quality(
            bars,
            symbol=symbol,
            start=start,
            end=end,
            adjustflag=str(adjustflag),
            expected_trade_dates=expected_trade_dates,
        )

    def close(self) -> None:
        for obj in (self.store, self.provider):
            close = getattr(obj, "close", None)
            if callable(close):
                close()


def evaluate_daily_bar_quality(
    bars: pd.DataFrame,
    *,
    symbol: str | None = None,
    start=None,
    end=None,
    adjustflag: str | None = None,
    expected_trade_dates: Iterable | None = None,
) -> dict:
    """Return a machine-readable quality report without raising on bad data."""

    frame = bars.copy() if isinstance(bars, pd.DataFrame) else pd.DataFrame(bars)
    issues: list[dict] = []
    required = {"symbol", "trade_date", "open", "high", "low", "close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        issues.append({"type": "missing_columns", "columns": missing})

    if not frame.empty and "trade_date" in frame.columns:
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        invalid_dates = int(dates.isna().sum())
        if invalid_dates:
            issues.append({"type": "invalid_trade_date", "count": invalid_dates})
        duplicate_count = int(
            frame.assign(_trade_date=dates).duplicated(
                [c for c in ("symbol", "_trade_date", "adjustflag") if c in frame.columns or c == "_trade_date"]
            ).sum()
        )
        if duplicate_count:
            issues.append({"type": "duplicate_rows", "count": duplicate_count})
        if start is not None:
            too_early = int((dates < pd.Timestamp(start).normalize()).sum())
            if too_early:
                issues.append({"type": "before_start", "count": too_early})
        if end is not None:
            too_late = int((dates > pd.Timestamp(end).normalize()).sum())
            if too_late:
                issues.append({"type": "after_end", "count": too_late})
    else:
        dates = pd.Series(dtype="datetime64[ns]")
        duplicate_count = 0

    null_counts: dict[str, int] = {}
    for column in ("open", "high", "low", "close", "volume"):
        if column in frame.columns:
            count = int(pd.to_numeric(frame[column], errors="coerce").isna().sum())
            null_counts[column] = count
            if count:
                issues.append({"type": "null_values", "column": column, "count": count})

    if all(column in frame.columns for column in ("open", "high", "low", "close")):
        numeric = frame[["open", "high", "low", "close"]].apply(
            pd.to_numeric, errors="coerce"
        )
        invalid_price = int((numeric <= 0).any(axis=1).sum())
        invalid_ohlc = int(
            (
                (numeric["high"] < numeric[["open", "close", "low"]].max(axis=1))
                | (numeric["low"] > numeric[["open", "close", "high"]].min(axis=1))
            ).sum()
        )
        if invalid_price:
            issues.append({"type": "nonpositive_price", "count": invalid_price})
        if invalid_ohlc:
            issues.append({"type": "invalid_ohlc", "count": invalid_ohlc})
    else:
        invalid_price = 0
        invalid_ohlc = 0

    expected = []
    missing_trade_dates: list[str] = []
    if expected_trade_dates is not None:
        expected = sorted(
            {
                pd.Timestamp(value).normalize()
                for value in expected_trade_dates
                if str(value).strip()
            }
        )
        actual = set(dates.dropna().dt.normalize().tolist())
        missing_trade_dates = [
            value.strftime("%Y-%m-%d") for value in expected if value not in actual
        ]
        if missing_trade_dates:
            issues.append(
                {
                    "type": "missing_trade_dates",
                    "count": len(missing_trade_dates),
                    "dates": missing_trade_dates,
                }
            )

    if frame.empty:
        issues.append({"type": "empty_data", "count": 0})

    return {
        "ok": not issues,
        "symbol": symbol,
        "adjustflag": adjustflag,
        "rows": int(len(frame)),
        "start": None if start is None else str(pd.Timestamp(start).date()),
        "end": None if end is None else str(pd.Timestamp(end).date()),
        "date_min": None if dates.dropna().empty else str(dates.min().date()),
        "date_max": None if dates.dropna().empty else str(dates.max().date()),
        "duplicate_count": duplicate_count,
        "invalid_price_count": invalid_price,
        "invalid_ohlc_count": invalid_ohlc,
        "null_counts": null_counts,
        "expected_trade_date_count": len(expected),
        "missing_trade_dates": missing_trade_dates,
        "issues": issues,
    }
