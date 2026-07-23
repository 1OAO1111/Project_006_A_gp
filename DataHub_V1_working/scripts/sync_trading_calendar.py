#!/usr/bin/env python
"""CLI for trading calendar sync and validation.

Usage:
    python -m scripts.sync_trading_calendar [--force] [--validate-only] [--output PATH]
    python -m scripts.sync_trading_calendar --start-date YYYY-MM-DD --end-date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.config import (
    PROJECT_ROOT,
    TRADING_CALENDAR_FILE,
    TRADING_CALENDAR_AUTO_SYNC,
    TRADING_CALENDAR_SYNC_SOURCE,
    TRADING_CALENDAR_SYNC_START,
    TRADING_CALENDAR_FUTURE_DAYS,
    TRADING_CALENDAR_MAX_AGE_DAYS,
    TRADING_CALENDAR_SYNC_TIMEOUT,
)
from src.trading_calendar_sync import (
    TradingCalendarSyncResult,
    sync_trading_calendar,
    validate_only,
)


def _get(args, name, default, transform=None):
    """Safe value getter that preserves zero-value semantics."""
    value = getattr(args, name.replace("-", "_"), None)
    if value is None:
        value = default
    if transform is not None:
        value = transform(value)
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        description="Synchronize or validate the trading calendar CSV.",
    )
    parser.add_argument("--output", default=str(TRADING_CALENDAR_FILE), help="Path to the output trading_calendar.csv.")
    parser.add_argument("--force", action="store_true", help="Force resync even if the existing file is fresh.")
    parser.add_argument("--validate-only", action="store_true", help="Only validate the existing calendar without syncing.")
    parser.add_argument("--start-date", default=None, help=f"Override SYNC_START (YYYY-MM-DD). Default: {TRADING_CALENDAR_SYNC_START}")
    parser.add_argument("--end-date", default=None, help="Override end date for sync range. Takes precedence over --future-days.")
    parser.add_argument("--future-days", type=int, default=None, help=f"Override FUTURE_DAYS (default: {TRADING_CALENDAR_FUTURE_DAYS}). Ignored when --end-date is set.")
    parser.add_argument("--max-age-days", type=int, default=None, help=f"Override MAX_AGE_DAYS (default: {TRADING_CALENDAR_MAX_AGE_DAYS}).")
    parser.add_argument("--source", default=None, help=f"Override SYNC_SOURCE (auto/baostock). Default: {TRADING_CALENDAR_SYNC_SOURCE}")
    parser.add_argument("--lock-path", default=None, help="Override lock file path. Default: config/trading_calendar.sync.lock")
    parser.add_argument("--timeout", type=float, default=None, help=f"Override SYNC_TIMEOUT (seconds). Default: {TRADING_CALENDAR_SYNC_TIMEOUT}")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    output_path = Path(args.output).resolve()

    if args.validate_only:
        vr = validate_only(output_path)
        print(json.dumps(vr, ensure_ascii=False, indent=2))
        return 0 if vr["status"] == "valid" else 2

    auto_sync = not args.force
    sync_start = _get(args, "start_date", TRADING_CALENDAR_SYNC_START)
    sync_end = _get(args, "end_date", None)
    future_days = _get(args, "future_days", TRADING_CALENDAR_FUTURE_DAYS, transform=int)
    max_age_days = _get(args, "max_age_days", TRADING_CALENDAR_MAX_AGE_DAYS, transform=int)
    sync_source = _get(args, "source", TRADING_CALENDAR_SYNC_SOURCE)
    timeout = _get(args, "timeout", TRADING_CALENDAR_SYNC_TIMEOUT, transform=float)
    lock_path_val = _get(args, "lock_path", str(PROJECT_ROOT / "config" / "trading_calendar.sync.lock"))

    kwargs = {
        "output_path": str(output_path),
        "auto_sync": auto_sync,
        "sync_start": sync_start,
        "sync_end": sync_end,
        "future_days": future_days,
        "max_age_days": max_age_days,
        "sync_source": sync_source,
        "sync_timeout": timeout,
        "lock_path": lock_path_val,
    }

    result = sync_trading_calendar(**kwargs)
    print(json.dumps(_result_to_dict(result), ensure_ascii=False, indent=2))

    status_map = {"success": 0, "not_needed": 0, "fallback_existing": 1, "failed": 2}
    return status_map.get(result.status, 2)


def _result_to_dict(r):
    return {
        "status": r.status, "source": r.source, "output_path": r.output_path,
        "started_at": r.started_at, "finished_at": r.finished_at,
        "duration_ms": r.duration_ms, "start_date": r.start_date,
        "end_date": r.end_date, "row_count": r.row_count,
        "trading_day_count": r.trading_day_count, "updated": r.updated,
        "backup_path": r.backup_path, "error_type": r.error_type,
        "error_message": r.error_message,
    }


if __name__ == "__main__":
    raise SystemExit(main())
