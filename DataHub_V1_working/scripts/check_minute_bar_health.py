from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(
        0,
        str(PROJECT_ROOT),
    )


from src.datahub import DataHub


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the unified minute-bar "
            "production health check."
        )
    )

    parser.add_argument(
        "--strict",
        action="store_true",
        help=(
            "Fail on degraded partitions, "
            "job warnings and pending "
            "maintenance actions."
        ),
    )

    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help=(
            "Allow a storage root with no "
            "minute-bar partitions."
        ),
    )

    parser.add_argument(
        "--no-jobs",
        action="store_true",
        help=(
            "Skip automatic discovery and "
            "reconciliation of backfill jobs."
        ),
    )

    parser.add_argument(
        "--no-maintenance-preview",
        action="store_true",
        help=(
            "Skip the dry-run maintenance preview."
        ),
    )

    parser.add_argument(
        "--stale-after-seconds",
        type=float,
        default=86400.0,
        help=(
            "Age threshold for stale temporary "
            "and lock files. Default: 86400."
        ),
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=(
            "Optional JSON report output path."
        ),
    )

    return parser


def create_datahub() -> DataHub:
    """
    按项目现有 DataHub 构造方式初始化。

    如果 DataHub 当前需要配置对象或路径参数，
    只修改本函数即可。
    """
    return DataHub()


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.stale_after_seconds < 0:
        parser.error(
            "--stale-after-seconds cannot "
            "be negative"
        )

    hub = create_datahub()

    report = (
        hub.run_minute_bar_health_check(
            include_all_jobs=(
                not args.no_jobs
            ),
            include_maintenance_preview=(
                not args.no_maintenance_preview
            ),
            stale_after_seconds=(
                args.stale_after_seconds
            ),
            fail_on_degraded_partitions=(
                args.strict
            ),
            fail_on_job_warnings=(
                args.strict
            ),
            fail_on_maintenance_actions=(
                args.strict
            ),
            require_at_least_one_partition=(
                not args.allow_empty
            ),
        )
    )

    print(
        hub.format_minute_bar_health_report(
            report
        )
    )

    if args.output is not None:
        output_file = (
            hub.export_minute_bar_health_report(
                output_file=args.output,
                include_all_jobs=(
                    not args.no_jobs
                ),
                include_maintenance_preview=(
                    not args.no_maintenance_preview
                ),
                stale_after_seconds=(
                    args.stale_after_seconds
                ),
                fail_on_degraded_partitions=(
                    args.strict
                ),
                fail_on_job_warnings=(
                    args.strict
                ),
                fail_on_maintenance_actions=(
                    args.strict
                ),
                require_at_least_one_partition=(
                    not args.allow_empty
                ),
            )
        )

        print(
            f"JSON report: {output_file}"
        )

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
