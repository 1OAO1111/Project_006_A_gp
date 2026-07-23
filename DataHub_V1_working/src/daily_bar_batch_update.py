from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd


class DailyBarBatchUpdateError(ValueError):
    """Invalid batch-update configuration or symbol input."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _normalize_symbols(symbols: Iterable[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in symbols:
        for part in str(item).replace("\r", "\n").split("\n"):
            for token in part.split(","):
                symbol = token.strip().upper()
                if not symbol or symbol.startswith("#"):
                    continue
                if symbol not in seen:
                    seen.add(symbol)
                    normalized.append(symbol)
    return normalized


def load_symbols_file(path: str | Path) -> list[str]:
    file_path = Path(path).expanduser()
    if not file_path.exists():
        raise DailyBarBatchUpdateError(f"symbols file not found: {file_path}")
    if not file_path.is_file():
        raise DailyBarBatchUpdateError(f"symbols path is not a file: {file_path}")
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise DailyBarBatchUpdateError(f"failed to read symbols file: {exc}") from exc
    return _normalize_symbols(text.splitlines())


def _extract_rows(result: Any) -> int:
    if result is None:
        return 0
    if isinstance(result, pd.DataFrame):
        return int(len(result))
    if isinstance(result, dict):
        for key in ("rows", "row_count", "updated_rows", "count"):
            if key in result:
                try:
                    return int(result[key])
                except (TypeError, ValueError):
                    pass
    try:
        return int(len(result))
    except Exception:
        return 0


def _call_update_func(update_func: Callable[..., Any], *, symbol: str, start_date, end_date):
    try:
        return update_func(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
        )
    except TypeError as exc:
        message = str(exc)
        # Compatibility with DataHub.update_daily_bars(symbol, start, end).
        if "unexpected keyword" in message or "required positional" in message:
            try:
                return update_func(symbol=symbol, start=start_date, end=end_date)
            except TypeError:
                return update_func(symbol, start_date, end_date)
        raise


def run_daily_bar_batch_update(
    *,
    symbols: Iterable[str],
    start_date,
    end_date,
    update_func: Callable[..., Any],
    batch_size: int = 100,
    max_retries: int = 2,
    retry_backoff_seconds: float = 0.0,
    rate_limit_seconds: float = 0.0,
    dry_run: bool = False,
    stop_on_error: bool = False,
    sleep_func: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Update many symbols with retries, failure isolation and audit output."""

    normalized = _normalize_symbols(symbols)
    if not normalized:
        raise DailyBarBatchUpdateError("symbols cannot be empty")
    try:
        start_ts = pd.Timestamp(start_date).normalize()
        end_ts = pd.Timestamp(end_date).normalize()
    except Exception as exc:
        raise DailyBarBatchUpdateError(f"invalid date range: {exc}") from exc
    if start_ts > end_ts:
        raise DailyBarBatchUpdateError("start_date cannot be later than end_date")
    if int(batch_size) <= 0:
        raise DailyBarBatchUpdateError("batch_size must be greater than zero")
    if int(max_retries) < 0:
        raise DailyBarBatchUpdateError("max_retries cannot be negative")
    if float(retry_backoff_seconds) < 0 or float(rate_limit_seconds) < 0:
        raise DailyBarBatchUpdateError("sleep intervals cannot be negative")
    if not callable(update_func):
        raise DailyBarBatchUpdateError("update_func must be callable")

    started = _utc_now()
    succeeded: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    batches: list[dict[str, Any]] = []
    total_rows = 0
    aborted = False

    for batch_index, offset in enumerate(range(0, len(normalized), int(batch_size)), start=1):
        batch_symbols = normalized[offset : offset + int(batch_size)]
        batch_started = _utc_now()
        batch_success = 0
        batch_failed = 0

        for symbol_index, symbol in enumerate(batch_symbols):
            attempts: list[dict[str, Any]] = []
            result = None
            success = False
            max_attempts = int(max_retries) + 1

            for attempt in range(1, max_attempts + 1):
                attempt_started = _utc_now()
                try:
                    if dry_run:
                        result = {
                            "rows": 0,
                            "dry_run": True,
                            "symbol": symbol,
                        }
                    else:
                        result = _call_update_func(
                            update_func,
                            symbol=symbol,
                            start_date=start_ts.strftime("%Y-%m-%d"),
                            end_date=end_ts.strftime("%Y-%m-%d"),
                        )
                    rows = _extract_rows(result)
                    attempts.append(
                        {
                            "attempt": attempt,
                            "ok": True,
                            "started_at": _iso(attempt_started),
                            "finished_at": _iso(_utc_now()),
                            "rows": rows,
                        }
                    )
                    succeeded.append(
                        {
                            "symbol": symbol,
                            "rows": rows,
                            "attempts": attempt,
                            "dry_run": bool(dry_run),
                        }
                    )
                    total_rows += rows
                    batch_success += 1
                    success = True
                    break
                except Exception as exc:  # noqa: BLE001
                    attempts.append(
                        {
                            "attempt": attempt,
                            "ok": False,
                            "started_at": _iso(attempt_started),
                            "finished_at": _iso(_utc_now()),
                            "error": str(exc),
                            "error_type": type(exc).__name__,
                        }
                    )
                    if attempt < max_attempts and retry_backoff_seconds:
                        sleep_func(float(retry_backoff_seconds) * attempt)

            if not success:
                last = attempts[-1]
                failed.append(
                    {
                        "symbol": symbol,
                        "attempts": len(attempts),
                        "error": last.get("error"),
                        "error_type": last.get("error_type"),
                        "attempt_history": attempts,
                    }
                )
                batch_failed += 1
                if stop_on_error:
                    aborted = True
                    break

            if rate_limit_seconds and not dry_run:
                is_last = symbol_index == len(batch_symbols) - 1
                if not is_last and not aborted:
                    sleep_func(float(rate_limit_seconds))

        batch_finished = _utc_now()
        batches.append(
            {
                "batch_index": batch_index,
                "symbols": batch_symbols,
                "requested_count": len(batch_symbols),
                "succeeded_count": batch_success,
                "failed_count": batch_failed,
                "started_at": _iso(batch_started),
                "finished_at": _iso(batch_finished),
                "duration_seconds": (batch_finished - batch_started).total_seconds(),
            }
        )
        if aborted:
            break

    finished = _utc_now()
    processed = len(succeeded) + len(failed)
    skipped = normalized[processed:] if aborted else []
    report = {
        "ok": len(failed) == 0 and not aborted,
        "status": "success" if len(failed) == 0 and not aborted else "partial_failure",
        "dry_run": bool(dry_run),
        "aborted": aborted,
        "start_date": start_ts.strftime("%Y-%m-%d"),
        "end_date": end_ts.strftime("%Y-%m-%d"),
        "requested_count": len(normalized),
        "processed_count": processed,
        "succeeded_count": len(succeeded),
        "failed_count": len(failed),
        "skipped_count": len(skipped),
        "rows": total_rows,
        "batch_size": int(batch_size),
        "batch_count": len(batches),
        "max_retries": int(max_retries),
        "retry_backoff_seconds": float(retry_backoff_seconds),
        "rate_limit_seconds": float(rate_limit_seconds),
        "stop_on_error": bool(stop_on_error),
        "started_at": _iso(started),
        "finished_at": _iso(finished),
        "duration_seconds": (finished - started).total_seconds(),
        "symbols": normalized,
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "batches": batches,
    }
    return report


def write_daily_bar_batch_update_report(
    report: dict[str, Any], path: str | Path
) -> str:
    output = Path(path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return str(output)


def make_datahub_daily_bar_update_func(datahub) -> Callable[..., Any]:
    """Adapt either the repaired public API or the existing generic API."""

    if datahub is None:
        raise DailyBarBatchUpdateError("datahub cannot be None")

    def update(*, symbol: str, start_date, end_date):
        method = getattr(datahub, "update_daily_bars", None)
        if callable(method):
            return method(symbol=symbol, start=start_date, end=end_date)
        method = getattr(datahub, "get_bars", None)
        if not callable(method):
            raise DailyBarBatchUpdateError(
                "datahub must expose update_daily_bars() or get_bars()"
            )
        return method(
            symbol=symbol,
            freq="1d",
            start=start_date,
            end=end_date,
            adjust="none",
            source="auto",
        )

    return update
