from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import time as datetime_time
from pathlib import Path
from typing import Iterable, Any

import pandas as pd

from src.jobs.daily_minute_archive import normalize_trade_date, normalize_symbols


@dataclass(frozen=True)
class TradingDayDecision:
    trade_date: str
    status: str
    reason: str
    evidence_symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class DataReadinessResult:
    status: str
    trade_date: str
    ready_symbols: tuple[str, ...]
    latest_datetime: str | None
    reason: str


def _parse_calendar_bool(value: object) -> bool:
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise ValueError(f"Invalid is_trading_day value: {value!r}")


class TradingDayGuard:
    def __init__(
        self,
        hub: Any,
        *,
        source: str = "free_stockdb",
        calendar_file: str | Path | None = None,
        probe_symbols: Iterable[str] = (
            "600519.SH",
            "000001.SZ",
            "300750.SZ",
        ),
    ) -> None:
        self.hub = hub
        self.source = str(source).strip().lower()
        if not self.source:
            raise ValueError("source cannot be empty.")
        self.calendar_file = Path(calendar_file) if calendar_file is not None else None
        self.probe_symbols = tuple(normalize_symbols(probe_symbols))

    def _read_calendar(self) -> dict[str, bool]:
        if self.calendar_file is None or not self.calendar_file.exists():
            return {}
        if not self.calendar_file.is_file():
            raise ValueError(f"Trading calendar is not a file: {self.calendar_file}")

        entries: dict[str, bool] = {}
        try:
            with self.calendar_file.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                fieldnames = set(reader.fieldnames or [])
                required = {"date", "is_trading_day"}
                if not required.issubset(fieldnames):
                    raise ValueError(
                        "Trading calendar must contain columns: date,is_trading_day"
                    )
                for row_number, row in enumerate(reader, start=2):
                    try:
                        trade_date = normalize_trade_date(row.get("date", ""))
                    except Exception as exc:
                        raise ValueError(
                            f"Invalid date at trading calendar row {row_number}."
                        ) from exc
                    if trade_date in entries:
                        raise ValueError(
                            f"Duplicate trading calendar date: {trade_date}"
                        )
                    entries[trade_date] = _parse_calendar_bool(
                        row.get("is_trading_day", "")
                    )
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"Trading calendar is not valid UTF-8: {self.calendar_file}"
            ) from exc

        return entries

    def decide(self, trade_date: str | pd.Timestamp) -> TradingDayDecision:
        normalized_date = normalize_trade_date(trade_date)
        calendar = self._read_calendar()

        if normalized_date in calendar:
            is_trading_day = calendar[normalized_date]
            return TradingDayDecision(
                trade_date=normalized_date,
                status="trading_day" if is_trading_day else "non_trading_day",
                reason="calendar_file:true" if is_trading_day else "calendar_file:false",
            )

        target = pd.Timestamp(normalized_date)
        if target.weekday() >= 5:
            return TradingDayDecision(
                trade_date=normalized_date,
                status="non_trading_day",
                reason="weekend",
            )

        evidence: list[str] = []
        empty_symbols: list[str] = []
        errors: list[str] = []

        for symbol in self.probe_symbols:
            try:
                frame = self.hub.get_bars(
                    symbol=symbol,
                    freq="1m",
                    start=f"{normalized_date} 00:00:00",
                    end=f"{normalized_date} 23:59:59",
                    source=self.source,
                    adjust="none",
                    force_refresh=False,
                )
            except Exception as exc:
                errors.append(f"{symbol}:{type(exc).__name__}:{str(exc)[:200]}")
                continue

            if not isinstance(frame, pd.DataFrame):
                errors.append(
                    f"{symbol}:invalid_result:{type(frame).__name__}"
                )
                continue
            if frame.empty:
                empty_symbols.append(symbol)
                continue

            evidence.append(symbol)

        if evidence:
            return TradingDayDecision(
                trade_date=normalized_date,
                status="trading_day",
                reason="probe_data_available",
                evidence_symbols=tuple(evidence),
            )

        if empty_symbols and not errors:
            reason = (
                "All probe symbols returned empty data; the date may be a holiday "
                "or the local database may not be synchronized."
            )
        elif errors and not empty_symbols:
            reason = "All trading-day probes failed: " + "; ".join(errors)
        else:
            reason = (
                "Trading-day probes were inconclusive; empty="
                f"{empty_symbols}; errors={errors}"
            )

        return TradingDayDecision(
            trade_date=normalized_date,
            status="unknown",
            reason=reason[:2000],
        )


def check_minute_data_readiness(
    hub: Any,
    *,
    trade_date: str | pd.Timestamp,
    source: str,
    probe_symbols: Iterable[str],
) -> DataReadinessResult:
    normalized_date = normalize_trade_date(trade_date)
    symbols = normalize_symbols(probe_symbols)
    normalized_source = str(source).strip().lower()
    if not normalized_source:
        raise ValueError("source cannot be empty.")

    ready_symbols: list[str] = []
    latest_timestamp: pd.Timestamp | None = None
    valid_but_not_ready: list[str] = []
    empty_symbols: list[str] = []
    errors: list[str] = []
    target_date = pd.Timestamp(normalized_date).date()
    cutoff = datetime_time(14, 55, 0)

    for symbol in symbols:
        try:
            frame = hub.get_bars(
                symbol=symbol,
                freq="1m",
                start=f"{normalized_date} 00:00:00",
                end=f"{normalized_date} 23:59:59",
                source=normalized_source,
                adjust="none",
                force_refresh=True,
            )
        except Exception as exc:
            errors.append(f"{symbol}:{type(exc).__name__}:{str(exc)[:200]}")
            continue

        if not isinstance(frame, pd.DataFrame):
            errors.append(f"{symbol}:invalid_result:{type(frame).__name__}")
            continue
        if frame.empty:
            empty_symbols.append(symbol)
            continue
        if "datetime" not in frame.columns:
            errors.append(f"{symbol}:missing_datetime")
            continue

        parsed = pd.to_datetime(frame["datetime"], errors="coerce")
        if parsed.isna().any():
            errors.append(f"{symbol}:invalid_datetime")
            continue

        symbol_latest = pd.Timestamp(parsed.max())
        if latest_timestamp is None or symbol_latest > latest_timestamp:
            latest_timestamp = symbol_latest

        if symbol_latest.date() != target_date:
            valid_but_not_ready.append(
                f"{symbol}:latest_date={symbol_latest.date().isoformat()}"
            )
            continue

        if symbol_latest.time() >= cutoff:
            ready_symbols.append(symbol)
        else:
            valid_but_not_ready.append(
                f"{symbol}:latest_time={symbol_latest.strftime('%H:%M:%S')}"
            )

    latest_iso = latest_timestamp.isoformat() if latest_timestamp is not None else None

    if ready_symbols:
        return DataReadinessResult(
            status="ready",
            trade_date=normalized_date,
            ready_symbols=tuple(ready_symbols),
            latest_datetime=latest_iso,
            reason="At least one probe symbol has data through 14:55 or later.",
        )

    if valid_but_not_ready:
        reason = "Probe data is present but not ready: " + "; ".join(valid_but_not_ready)
        status = "not_ready"
    elif empty_symbols and not errors:
        reason = "All probe symbols returned empty data."
        status = "not_ready"
    elif empty_symbols and errors:
        reason = f"No probe is ready; empty={empty_symbols}; errors={errors}"
        status = "not_ready"
    else:
        reason = "All readiness probes failed: " + "; ".join(errors)
        status = "unknown"

    return DataReadinessResult(
        status=status,
        trade_date=normalized_date,
        ready_symbols=(),
        latest_datetime=latest_iso,
        reason=reason[:2000],
    )
