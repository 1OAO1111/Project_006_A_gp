# scripts/archive_daily_1m.py
"""CLI for daily 1m minute bar archive task."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from src.datahub import DataHub
from src.jobs.daily_minute_archive import (
    DailyMinuteArchiveService,
    load_symbols_file,
)


def _build_bar_provider_router():
    from src.providers.bar_provider_router_factory import (
        build_default_bar_provider_router,
    )

    def fake_existing_fetcher(**kwargs):
        raise RuntimeError("should not be called")

    return build_default_bar_provider_router(
        existing_fetcher=fake_existing_fetcher,
        include_akshare=False,
        include_free_stockdb=True,
        provider_order=["free_stockdb"],
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Archive daily 1m bars via DataHub.",
    )

    parser.add_argument(
        "--trade-date",
        required=True,
        help="Trade date in YYYY-MM-DD format.",
    )

    parser.add_argument(
        "--symbols-file",
        required=True,
        help="Path to TXT or CSV file with stock symbols.",
    )

    parser.add_argument(
        "--source",
        default="auto",
        help="Data source name (default: auto).\n"
            "auto uses registered local history providers first, then falls back.",
    )

    parser.add_argument(
        "--state-dir",
        default=None,
        help="State directory for checkpoints and logs. "
             "Defaults to DATAHUB_ARCHIVE_STATE_DIR env var, or Data\archive_state under DATAHUB_DATA_DIR.",
    )

    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=0.5,
        help="Sleep seconds between requests (default: 0.5).",
    )

    parser.add_argument(
        "--max-symbols",
        type=int,
        default=None,
        help="Limit number of symbols to process.",
    )

    parser.add_argument(
        "--skip-provider-health-check",
        action="store_true",
        help="Skip free-stockdb health check before starting archive task.",
    )

    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Disable resume; restart from scratch.",
    )

    parser.add_argument(
        "--no-force-refresh",
        action="store_true",
        help="Disable force refresh; use cache when available.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        symbols = load_symbols_file(args.symbols_file)

        router = _build_bar_provider_router()

        hub = DataHub(
            bar_provider_router=router,
            enable_bar_provider_router=True,
        )

        service = DailyMinuteArchiveService(
            hub=hub,
            source=args.source,
            state_dir=args.state_dir,
            sleep_seconds=args.sleep_seconds,
        )

        summary = service.run(
            symbols=symbols,
            trade_date=args.trade_date,
            resume=not args.no_resume,
            force_refresh=not args.no_force_refresh,
            max_symbols=args.max_symbols,
            skip_provider_health_check=args.skip_provider_health_check,
        )

        print(
            json.dumps(
                {
                    "trade_date": summary.trade_date,
                    "source": summary.source,
                    "total": summary.total,
                    "success": summary.success,
                    "empty": summary.empty,
                    "failed": summary.failed,
                    "skipped": summary.skipped,
                    "result_log_path": summary.result_log_path,
                    "checkpoint_path": summary.checkpoint_path,
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        if summary.failed > 0:
            return 1

        return 0

    except Exception as exc:
        print(
            f"Task failed: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
