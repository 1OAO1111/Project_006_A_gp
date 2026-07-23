"""Build the offline daily archive status dashboard."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, is_dataclass

from src.config import (
    ARCHIVE_STATE_DIR,
    DAILY_ARCHIVE_DASHBOARD_DIR,
    DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS,
)
from src.monitoring.archive_dashboard import ArchiveDashboardBuilder


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the offline daily archive dashboard."
    )
    parser.add_argument("--state-dir", default=str(ARCHIVE_STATE_DIR))
    parser.add_argument("--dashboard-dir", default=str(DAILY_ARCHIVE_DASHBOARD_DIR))
    parser.add_argument(
        "--recent-days",
        type=int,
        default=DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = ArchiveDashboardBuilder(
            archive_state_dir=args.state_dir,
            dashboard_dir=args.dashboard_dir,
            recent_days=args.recent_days,
        ).build()
        if is_dataclass(result):
            result_payload = asdict(result)
        elif hasattr(result, "__dict__"):
            result_payload = dict(vars(result))
        else:
            result_payload = {
                key: getattr(result, key)
                for key in (
                    "output_path", "generated_at", "run_count",
                    "success_count", "failure_count", "latest_status",
                )
                if hasattr(result, key)
            }
        payload = {"status": "success", **result_payload}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:1000],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        print(
            f"Dashboard build failed: {type(exc).__name__}: {str(exc)[:300]}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
