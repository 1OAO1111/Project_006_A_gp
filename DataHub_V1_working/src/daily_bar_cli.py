from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import TextIO

from src.daily_bar_adjustment import (
    apply_daily_bar_adjustment,
    build_daily_bar_adjustment_factors,
    evaluate_daily_bar_adjustment_quality,
)
from src.daily_bar_batch_update import (
    DailyBarBatchUpdateError,
    load_symbols_file,
    make_datahub_daily_bar_update_func,
    run_daily_bar_batch_update,
    write_daily_bar_batch_update_report,
)
from src.daily_bar_ops_checklist import run_and_write_daily_bar_final_checkpoint
from src.daily_bar_repair_audit_reader import (
    DailyBarRepairAuditError,
    DailyBarRepairAuditNotFoundError,
    list_repair_audit_reports,
    load_latest_repair_audit_report,
    load_repair_audit_report,
    summarize_repair_audit_reports,
)

DEFAULT_DB_PATH = "data/datahub.sqlite"


def build_daily_bar_service(db_path: str):
    from src.baostock_daily_bar_provider import BaostockDailyBarProvider
    from src.daily_bar_service import DailyBarService
    from src.daily_bar_store import DailyBarStore

    return DailyBarService(
        store=DailyBarStore(db_path),
        provider=BaostockDailyBarProvider(),
    )


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    item = getattr(value, "item", None)
    if callable(item):
        return item()
    return str(value)


def _write_json(payload, stream: TextIO) -> None:
    stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default))
    stream.write("\n")


def _split_values(text) -> list[str]:
    result: list[str] = []
    for line in str(text).splitlines():
        for value in line.split(","):
            value = value.strip()
            if value:
                result.append(value)
    return result


def _read_split_text_file(file_path) -> list[str]:
    return _split_values(Path(file_path).read_text(encoding="utf-8-sig"))


def _read_symbols(*, symbols=None, symbols_file=None) -> list[str]:
    values: list[str] = []
    if symbols:
        values.extend(symbols)
    if symbols_file:
        values.extend(_read_split_text_file(symbols_file))
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        symbol = str(value).strip()
        if symbol and symbol not in seen:
            seen.add(symbol)
            result.append(symbol)
    return result


def _read_values(*, inline_value=None, file_path=None) -> list[str]:
    values: list[str] = []
    if inline_value:
        values.extend(_split_values(inline_value))
    if file_path:
        values.extend(_read_split_text_file(file_path))
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def _dataframe_preview(df, *, limit: int = 5) -> list[dict]:
    if df is None or not hasattr(df, "head") or not hasattr(df, "to_dict"):
        return []
    return df.head(limit).to_dict("records")


def _close_service(service) -> None:
    close = getattr(service, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass
        return
    for obj in (getattr(service, "store", None), getattr(service, "provider", None)):
        close = getattr(obj, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily-bars", description="Daily bars command line tools"
    )
    parser.add_argument(
        "--db", default=DEFAULT_DB_PATH, help=f"SQLite database path (default: {DEFAULT_DB_PATH})"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    update = subparsers.add_parser("update-daily-bars", help="Update daily bars for one symbol")
    update.add_argument("--symbol", required=True)
    update.add_argument("--start")
    update.add_argument("--end")
    update.add_argument("--adjustflag", default="3", choices=["1", "2", "3"])
    update.add_argument("--incremental", action="store_true")
    update.add_argument("--start-if-empty")

    batch = subparsers.add_parser("update-daily-bars-batch", help="Update multiple symbols through DailyBarService")
    batch.add_argument("--symbols", nargs="*")
    batch.add_argument("--symbols-file")
    batch.add_argument("--start")
    batch.add_argument("--end")
    batch.add_argument("--adjustflag", default="3", choices=["1", "2", "3"])
    batch.add_argument("--incremental", action="store_true")
    batch.add_argument("--start-if-empty")
    batch.add_argument("--fail-fast", action="store_true")

    production = subparsers.add_parser("batch-update-daily-bars", help="Production batch updater with retries and report")
    production.add_argument("--symbols")
    production.add_argument("--symbols-file")
    production.add_argument("--start-date", required=True)
    production.add_argument("--end-date", required=True)
    production.add_argument("--batch-size", type=int, default=100)
    production.add_argument("--max-retries", type=int, default=2)
    production.add_argument("--retry-backoff-seconds", type=float, default=0.0)
    production.add_argument("--rate-limit-seconds", type=float, default=0.0)
    production.add_argument("--dry-run", action="store_true")
    production.add_argument("--stop-on-error", action="store_true")
    production.add_argument("--report-json")

    quality = subparsers.add_parser("check-daily-bars-quality", help="Check locally stored daily bars quality")
    quality.add_argument("--symbol", required=True)
    quality.add_argument("--start", required=True)
    quality.add_argument("--end", required=True)
    quality.add_argument("--adjustflag", default="3")
    quality.add_argument("--expected-trade-dates")
    quality.add_argument("--expected-trade-dates-file")

    audit_list = subparsers.add_parser("list-repair-reports", help="List Daily Bars repair audit reports")
    audit_list.add_argument("--report-dir", required=True)
    audit_list.add_argument("--limit", type=int)
    audit_list.add_argument("--include-invalid", action="store_true")

    audit_show = subparsers.add_parser("show-repair-report", help="Show one Daily Bars repair audit report")
    audit_show.add_argument("--path")
    audit_show.add_argument("--report-dir")
    audit_show.add_argument("--latest", action="store_true")
    audit_show.add_argument("--no-validate", action="store_true")

    audit_summary = subparsers.add_parser("summarize-repair-reports", help="Summarize Daily Bars repair audit reports")
    audit_summary.add_argument("--report-dir", required=True)
    audit_summary.add_argument("--limit", type=int)

    adjust = subparsers.add_parser("adjust-daily-bars", help="Generate none/qfq/hfq bars from SQLite raw bars")
    adjust.add_argument("--symbol", required=True)
    adjust.add_argument("--start-date", required=True)
    adjust.add_argument("--end-date", required=True)
    adjust.add_argument("--adjust", choices=["none", "qfq", "hfq"], default="qfq")
    adjust.add_argument("--keep-raw", action="store_true")
    adjust.add_argument("--format", choices=["json", "csv"], default="json")

    factors = subparsers.add_parser("build-adjust-factors", help="Build qfq/hfq adjustment factors")
    factors.add_argument("--symbol", required=True)
    factors.add_argument("--start-date", required=True)
    factors.add_argument("--end-date", required=True)

    adjustment_quality = subparsers.add_parser("check-adjustment-quality", help="Check adjustment factor quality")
    adjustment_quality.add_argument("--symbol", required=True)
    adjustment_quality.add_argument("--start-date", required=True)
    adjustment_quality.add_argument("--end-date", required=True)
    adjustment_quality.add_argument("--adjust", choices=["qfq", "hfq"], default="qfq")

    checkpoint = subparsers.add_parser("daily-bars-final-checkpoint", help="Run Daily Bars final checkpoint")
    checkpoint.add_argument("--report-json")
    checkpoint.add_argument("--report-md")
    return parser


def _collect_production_symbols(args) -> list[str]:
    symbols: list[str] = []
    if args.symbols:
        symbols.extend(_split_values(args.symbols))
    if args.symbols_file:
        symbols.extend(load_symbols_file(args.symbols_file))
    return list(dict.fromkeys(symbols))


def _run_without_service(args, *, stdout: TextIO, stderr: TextIO) -> int | None:
    try:
        if args.command == "batch-update-daily-bars":
            symbols = _collect_production_symbols(args)
            if not symbols:
                _write_json({"ok": False, "error": "either --symbols or --symbols-file is required"}, stderr)
                return 2
            if args.dry_run:
                update_func = lambda **kwargs: {"rows": 0, "dry_run": True}
                hub = None
            else:
                from src.datahub import DataHub

                hub = DataHub()
                update_func = make_datahub_daily_bar_update_func(hub)
            try:
                report = run_daily_bar_batch_update(
                    symbols=symbols,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    update_func=update_func,
                    batch_size=args.batch_size,
                    max_retries=args.max_retries,
                    retry_backoff_seconds=args.retry_backoff_seconds,
                    rate_limit_seconds=args.rate_limit_seconds,
                    dry_run=args.dry_run,
                    stop_on_error=args.stop_on_error,
                )
                if args.report_json:
                    report["report_json"] = write_daily_bar_batch_update_report(report, args.report_json)
                _write_json(report, stdout)
                return 0 if report.get("ok") else 1
            finally:
                if hub is not None:
                    close = getattr(hub, "close", None)
                    if callable(close):
                        close()

        if args.command == "daily-bars-final-checkpoint":
            report = run_and_write_daily_bar_final_checkpoint(
                report_json=args.report_json, report_md=args.report_md
            )
            _write_json(report, stdout)
            return 0 if report.get("ok") else 1

        if args.command == "list-repair-reports":
            _write_json(
                list_repair_audit_reports(
                    args.report_dir,
                    limit=args.limit,
                    include_invalid=args.include_invalid,
                ),
                stdout,
            )
            return 0

        if args.command == "show-repair-report":
            if args.latest:
                if not args.report_dir:
                    _write_json({"ok": False, "error": "--report-dir is required with --latest"}, stderr)
                    return 2
                payload = load_latest_repair_audit_report(args.report_dir)
            else:
                if not args.path:
                    _write_json({"ok": False, "error": "--path is required unless --latest is used"}, stderr)
                    return 2
                payload = load_repair_audit_report(args.path, validate=not args.no_validate)
            _write_json(payload, stdout)
            return 0

        if args.command == "summarize-repair-reports":
            _write_json(
                summarize_repair_audit_reports(args.report_dir, limit=args.limit),
                stdout,
            )
            return 0
    except (DailyBarBatchUpdateError, DailyBarRepairAuditError, DailyBarRepairAuditNotFoundError) as exc:
        _write_json({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, stderr)
        return 2
    except Exception as exc:
        _write_json({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, stderr)
        return 1
    return None


def _run_with_service(args, service, *, stdout: TextIO, stderr: TextIO) -> int:
    if args.command == "update-daily-bars":
        if args.incremental:
            frame = service.update_daily_bars_incremental(
                args.symbol,
                end=args.end,
                start_if_empty=args.start_if_empty,
                adjustflag=args.adjustflag,
            )
            mode = "incremental"
        else:
            if not args.start or not args.end:
                _write_json({"ok": False, "error": "--start and --end are required unless --incremental is used"}, stderr)
                return 2
            frame = service.update_daily_bars(
                args.symbol, args.start, args.end, adjustflag=args.adjustflag
            )
            mode = "range"
        _write_json(
            {
                "ok": True,
                "command": args.command,
                "mode": mode,
                "symbol": args.symbol,
                "rows": int(len(frame)),
                "preview": _dataframe_preview(frame),
            },
            stdout,
        )
        return 0

    if args.command == "update-daily-bars-batch":
        symbols = _read_symbols(symbols=args.symbols, symbols_file=args.symbols_file)
        if not symbols:
            _write_json({"ok": False, "error": "at least one symbol is required"}, stderr)
            return 2
        if args.incremental:
            report = service.update_daily_bars_incremental_batch(
                symbols,
                end=args.end,
                start_if_empty=args.start_if_empty,
                adjustflag=args.adjustflag,
                continue_on_error=not args.fail_fast,
            )
            report["mode"] = "incremental"
        else:
            if not args.start or not args.end:
                _write_json({"ok": False, "error": "--start and --end are required unless --incremental is used"}, stderr)
                return 2
            report = service.update_daily_bars_batch(
                symbols,
                args.start,
                args.end,
                adjustflag=args.adjustflag,
                continue_on_error=not args.fail_fast,
            )
            report["mode"] = "range"
        report["ok"] = not bool(report.get("failed"))
        report["command"] = args.command
        _write_json(report, stdout)
        return 0 if report["ok"] else 1

    if args.command == "check-daily-bars-quality":
        expected = _read_values(
            inline_value=args.expected_trade_dates,
            file_path=args.expected_trade_dates_file,
        )
        report = service.get_daily_bar_quality(
            args.symbol,
            args.start,
            args.end,
            adjustflag=args.adjustflag,
            expected_trade_dates=expected or None,
        )
        report["command"] = args.command
        _write_json(report, stdout)
        return 0 if report.get("ok") else 1

    bars = service.store.get_daily_bars(
        args.symbol, args.start_date, args.end_date, adjustflag="3"
    )
    if args.command == "adjust-daily-bars":
        adjusted = apply_daily_bar_adjustment(
            bars, adjust=args.adjust, keep_raw=args.keep_raw
        )
        if args.format == "csv":
            stdout.write(adjusted.to_csv(index=False))
        else:
            _write_json(
                {
                    "ok": True,
                    "symbol": args.symbol,
                    "start_date": args.start_date,
                    "end_date": args.end_date,
                    "adjust": args.adjust,
                    "rows": int(len(adjusted)),
                    "data": adjusted.to_dict(orient="records"),
                },
                stdout,
            )
        return 0
    if args.command == "build-adjust-factors":
        factors = build_daily_bar_adjustment_factors(bars)
        _write_json(
            {
                "ok": True,
                "symbol": args.symbol,
                "rows": int(len(factors)),
                "data": factors.to_dict(orient="records"),
            },
            stdout,
        )
        return 0
    if args.command == "check-adjustment-quality":
        report = evaluate_daily_bar_adjustment_quality(bars, adjust=args.adjust)
        _write_json(report, stdout)
        return 0 if report.get("ok") else 1
    _write_json({"ok": False, "error": f"unknown command: {args.command}"}, stderr)
    return 2


def main(argv=None, *, service_factory=build_daily_bar_service, stdout=None, stderr=None) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)

    without_service = _run_without_service(args, stdout=stdout, stderr=stderr)
    if without_service is not None:
        return int(without_service)

    service = None
    try:
        service = service_factory(args.db)
        return _run_with_service(args, service, stdout=stdout, stderr=stderr)
    except Exception as exc:
        _write_json({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, stderr)
        return 1
    finally:
        if service is not None:
            _close_service(service)


if __name__ == "__main__":
    raise SystemExit(main())
