from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, TextIO
from src.daily_bar_repair_audit_reader import (
    DailyBarRepairAuditError,
    DailyBarRepairAuditNotFoundError,
    get_latest_repair_audit_report_path,
    list_repair_audit_reports,
    load_latest_repair_audit_report,
    load_repair_audit_report,
    summarize_repair_audit_reports,
)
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

from src.daily_bar_ops_checklist import (
    run_and_write_daily_bar_final_checkpoint,
)








def _print_json(payload: object) -> None:
    import json

    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


DEFAULT_DB_PATH = "data/datahub.sqlite"


def build_daily_bar_service(db_path: str):
    from src.baostock_daily_bar_provider import BaostockDailyBarProvider
    from src.daily_bar_service import DailyBarService
    from src.daily_bar_store import DailyBarStore


    return DailyBarService(
        store=DailyBarStore(db_path),
        provider=BaostockDailyBarProvider(),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily-bars",
        description="Daily bars command line tools",
    )
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite database path, default: " + DEFAULT_DB_PATH)
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_batch_update_subcommands(subparsers)

    add_final_checkpoint_subcommands(subparsers)

    update = subparsers.add_parser("update-daily-bars", help="Update daily bars for one symbol")
    update.add_argument("--symbol", required=True)
    update.add_argument("--start")
    update.add_argument("--end")
    update.add_argument("--adjustflag", default="3")
    update.add_argument("--incremental", action="store_true", help="Use local latest trade date and update incrementally")
    update.add_argument("--start-if-empty", help="Start date used when local data is empty during incremental update")

    batch = subparsers.add_parser("update-daily-bars-batch", help="Update daily bars for multiple symbols")
    batch.add_argument("--symbols", nargs="*")
    batch.add_argument("--symbols-file", help="Text file containing symbols, one per line or comma-separated")
    batch.add_argument("--start")
    batch.add_argument("--end")
    batch.add_argument("--adjustflag", default="3")
    batch.add_argument("--incremental", action="store_true", help="Use local latest trade date and update incrementally")
    batch.add_argument("--start-if-empty", help="Start date used when local data is empty during incremental update")
    batch.add_argument("--fail-fast", action="store_true", help="Stop on first failed symbol")

    quality = subparsers.add_parser("check-daily-bars-quality", help="Check locally stored daily bars quality")
    quality.add_argument("--symbol", required=True)
    quality.add_argument("--start", required=True)
    quality.add_argument("--end", required=True)
    quality.add_argument("--adjustflag", default="3")
    quality.add_argument("--expected-trade-dates", help="Comma-separated expected trade dates, e.g. 2024-01-02,2024-01-03")
    quality.add_argument("--expected-trade-dates-file", help="Text file containing expected trade dates, one per line or comma-separated")


    audit_list = subparsers.add_parser('list-repair-reports', help='List Daily Bars repair audit report files.',)
    audit_list.add_argument('--report-dir', required=True)
    audit_list.add_argument('--limit', type=int, default=None)
    audit_list.add_argument('--include-invalid', action='store_true')

    audit_show = subparsers.add_parser('show-repair-report', help='Show one Daily Bars repair audit report.',)
    audit_show.add_argument('--path', default=None)
    audit_show.add_argument('--report-dir', default=None)
    audit_show.add_argument('--latest', action='store_true')
    audit_show.add_argument('--no-validate', action='store_true')

    audit_summarize = subparsers.add_parser('summarize-repair-reports', help='Summarize Daily Bars repair audit reports.',)
    audit_summarize.add_argument('--report-dir', required=True)
    audit_summarize.add_argument('--limit', type=int, default=None)


    adjust = subparsers.add_parser('adjust-daily-bars', help='Get adjusted Daily Bars with qfq/hfq factors.',)
    adjust.add_argument('--symbol', required=True)
    adjust.add_argument('--start-date', required=True)
    adjust.add_argument('--end-date', required=True)
    adjust.add_argument('--adjust', choices=['none','qfq','hfq'], default='qfq')
    adjust.add_argument('--keep-raw', action='store_true')
    adjust.add_argument('--format', choices=['json','csv'], default='json')

    build_factors = subparsers.add_parser('build-adjust-factors', help='Build qfq/hfq adjustment factors from stored Daily Bars.',)
    build_factors.add_argument('--symbol', required=True)
    build_factors.add_argument('--start-date', required=True)
    build_factors.add_argument('--end-date', required=True)

    check_quality = subparsers.add_parser('check-adjustment-quality', help='Check Daily Bars adjustment factor quality.',)
    check_quality.add_argument('--symbol', required=True)
    check_quality.add_argument('--start-date', required=True)
    check_quality.add_argument('--end-date', required=True)
    check_quality.add_argument('--adjust', choices=['qfq','hfq'], default='qfq')

    return parser


def main(argv=None, *, service_factory=build_daily_bar_service, stdout=None, stderr=None):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)

    if hasattr(args, "func"):
        return int(args.func(args))

    service = None
    try:
        service = service_factory(args.db)
        return run_command(args, service, stdout=stdout, stderr=stderr)
    except Exception as exc:
        _write_json({"ok": False, "error": str(exc), "error_type": type(exc).__name__}, stderr)
        return 1
    finally:
        if service is not None:
            _close_service(service)


def run_command(args, service, *, stdout, stderr):
    if args.command == "update-daily-bars":
        return _run_update_daily_bars(args, service, stdout=stdout, stderr=stderr)
    if args.command == "update-daily-bars-batch":
        return _run_update_daily_bars_batch(args, service, stdout=stdout, stderr=stderr)
    if args.command == "check-daily-bars-quality":
        return _run_check_daily_bars_quality(args, service, stdout=stdout, stderr=stderr)

    if args.command == "list-repair-reports":
        return _run_list_repair_reports(args, service, stdout=stdout, stderr=stderr)

    if args.command == "show-repair-report":
        return _run_show_repair_report(args, service, stdout=stdout, stderr=stderr)

    if args.command == "summarize-repair-reports":
        return _run_summarize_repair_reports(args, service, stdout=stdout, stderr=stderr)


    if args.command == "adjust-daily-bars":
        return _run_adjust_daily_bars(args, service, stdout=stdout, stderr=stderr)

    if args.command == "build-adjust-factors":
        return _run_build_adjust_factors(args, service, stdout=stdout, stderr=stderr)

    if args.command == "check-adjustment-quality":
        return _run_check_adjustment_quality(args, service, stdout=stdout, stderr=stderr)

    _write_json({"ok": False, "error": "unknown command: " + args.command}, stderr)
    return 2

def _run_update_daily_bars(args, service, *, stdout, stderr):
    if args.incremental:
        df = service.update_daily_bars_incremental(args.symbol, end=args.end, start_if_empty=args.start_if_empty, adjustflag=args.adjustflag)
        payload = {"ok": True, "command": args.command, "mode": "incremental", "symbol": args.symbol, "end": args.end, "start_if_empty": args.start_if_empty, "adjustflag": args.adjustflag, "rows": int(len(df)), "preview": _dataframe_preview(df)}
        _write_json(payload, stdout)
        return 0
    if not args.start or not args.end:
        _write_json({"ok": False, "error": "--start and --end are required unless --incremental is used"}, stderr)
        return 2
    df = service.update_daily_bars(args.symbol, args.start, args.end, adjustflag=args.adjustflag)
    payload = {"ok": True, "command": args.command, "mode": "range", "symbol": args.symbol, "start": args.start, "end": args.end, "adjustflag": args.adjustflag, "rows": int(len(df)), "preview": _dataframe_preview(df)}
    _write_json(payload, stdout)
    return 0


def _run_update_daily_bars_batch(args, service, *, stdout, stderr):
    symbols = _read_symbols(symbols=args.symbols, symbols_file=args.symbols_file)
    if not symbols:
        _write_json({"ok": False, "error": "at least one symbol is required"}, stderr)
        return 2
    continue_on_error = not args.fail_fast
    if args.incremental:
        result = service.update_daily_bars_incremental_batch(symbols, end=args.end, start_if_empty=args.start_if_empty, adjustflag=args.adjustflag, continue_on_error=continue_on_error)
        result = dict(result)
        result["ok"] = not bool(result.get("failed"))
        result["command"] = args.command
        result["mode"] = "incremental"
        _write_json(result, stdout)
        return 0 if result["ok"] else 1
    if not args.start or not args.end:
        _write_json({"ok": False, "error": "--start and --end are required unless --incremental is used"}, stderr)
        return 2
    result = service.update_daily_bars_batch(symbols, args.start, args.end, adjustflag=args.adjustflag, continue_on_error=continue_on_error)
    result = dict(result)
    result["ok"] = not bool(result.get("failed"))
    result["command"] = args.command
    result["mode"] = "range"
    _write_json(result, stdout)
    return 0 if result["ok"] else 1

def _run_check_daily_bars_quality(args, service, *, stdout, stderr):
    expected_trade_dates = _read_values(inline_value=args.expected_trade_dates, file_path=args.expected_trade_dates_file)
    result = service.get_daily_bar_quality(args.symbol, args.start, args.end, adjustflag=args.adjustflag, expected_trade_dates=expected_trade_dates or None)
    result = dict(result)
    result["command"] = args.command
    result["symbol"] = args.symbol
    result["start"] = args.start
    result["end"] = args.end
    result["adjustflag"] = args.adjustflag
    _write_json(result, stdout)
    return 0 if result.get("ok") else 1


def _read_symbols(*, symbols=None, symbols_file=None):
    values = []
    if symbols: values.extend(symbols)
    if symbols_file: values.extend(_read_split_text_file(symbols_file))
    result = []
    seen = set()
    for value in values:
        symbol = str(value).strip()
        if not symbol or symbol in seen: continue
        seen.add(symbol)
        result.append(symbol)
    return result


def _read_values(*, inline_value=None, file_path=None):
    values = []
    if inline_value: values.extend(_split_values(inline_value))
    if file_path: values.extend(_read_split_text_file(file_path))
    result = []
    seen = set()
    for value in values:
        normalized = str(value).strip()
        if not normalized or normalized in seen: continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _read_split_text_file(file_path):
    return _split_values(Path(file_path).read_text(encoding="utf-8"))


def _split_values(text):
    result = []
    for line in str(text).splitlines():
        for value in line.split(","):
            value = value.strip()
            if value: result.append(value)
    return result


def _dataframe_preview(df, *, limit=5):
    if df is None or not hasattr(df, "head") or not hasattr(df, "to_dict"): return []
    return df.head(limit).to_dict("records")


def _write_json(payload, stream):
    stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default))


def _json_default(value):
    if isinstance(value, (datetime, date)): return value.isoformat()
    item = getattr(value, "item", None)
    if callable(item): return item()
    return str(value)


def _close_service(service):
    for obj in [getattr(service, "store", None), getattr(service, "provider", None)]:
        close = getattr(obj, "close", None)
        if callable(close):
            try: close()
            except Exception: pass




def _run_list_repair_reports(args, service, *, stdout, stderr):
    try:
        payload = list_repair_audit_reports(
            args.report_dir,
            limit=args.limit,
            include_invalid=args.include_invalid,
        )
        _write_json(payload, stdout)
        return 0
    except DailyBarRepairAuditError as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1


def _run_show_repair_report(args, service, *, stdout, stderr):
    try:
        if args.latest:
            if not args.report_dir:
                _write_json(dict(ok=False, error="--report-dir is required when --latest is used"), stderr)
                return 2
            payload = load_latest_repair_audit_report(args.report_dir)
        else:
            if not args.path:
                _write_json(dict(ok=False, error="--path is required unless --latest is used"), stderr)
                return 2
            payload = load_repair_audit_report(
                args.path,
                validate=not args.no_validate,
            )
        _write_json(payload, stdout)
        return 0
    except DailyBarRepairAuditNotFoundError as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1
    except DailyBarRepairAuditError as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1


def _run_summarize_repair_reports(args, service, *, stdout, stderr):
    try:
        payload = summarize_repair_audit_reports(
            args.report_dir,
            limit=args.limit,
        )
        _write_json(payload, stdout)
        return 0
    except DailyBarRepairAuditError as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1




def _run_adjust_daily_bars(args, service, *, stdout, stderr):
    try:
        bars = service.store.get_daily_bars(
            symbol=args.symbol,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        adjusted = apply_daily_bar_adjustment(
            bars, adjust=args.adjust, keep_raw=args.keep_raw,
        )
        if args.format == "csv":
            stdout.write(adjusted.to_csv(index=False))
        else:
            payload = {
                "ok": True,
                "symbol": args.symbol,
                "start_date": args.start_date,
                "end_date": args.end_date,
                "adjust": args.adjust,
                "rows": int(len(adjusted)),
                "data": adjusted.to_dict(orient="records"),
            }
            _write_json(payload, stdout)
        return 0
    except Exception as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1


def _run_build_adjust_factors(args, service, *, stdout, stderr):
    try:
        bars = service.store.get_daily_bars(
            symbol=args.symbol,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        factors = build_daily_bar_adjustment_factors(bars)
        payload = {
            "ok": True,
            "symbol": args.symbol,
            "start_date": args.start_date,
            "end_date": args.end_date,
            "rows": int(len(factors)),
            "data": factors.to_dict(orient="records"),
        }
        _write_json(payload, stdout)
        return 0
    except Exception as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1


def _run_check_adjustment_quality(args, service, *, stdout, stderr):
    try:
        bars = service.store.get_daily_bars(
            symbol=args.symbol,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        report = evaluate_daily_bar_adjustment_quality(bars, adjust=args.adjust)
        _write_json(report, stdout)
        return 0 if report.get("ok") else 1
    except Exception as exc:
        _write_json(dict(ok=False, error=str(exc)), stderr)
        return 1



def add_batch_update_subcommands(subparsers) -> None:
    p = subparsers.add_parser(
        "batch-update-daily-bars",
        help="Batch update Daily Bars for multiple symbols.",
    )

    p.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols, e.g. 000001.SZ,600000.SH",
    )
    p.add_argument(
        "--symbols-file",
        default=None,
        help="Text file containing one symbol per line or comma-separated symbols.",
    )
    p.add_argument("--start-date", required=True)
    p.add_argument("--end-date", required=True)
    p.add_argument("--batch-size", type=int, default=100)
    p.add_argument("--max-retries", type=int, default=2)
    p.add_argument("--retry-backoff-seconds", type=float, default=0.0)
    p.add_argument("--rate-limit-seconds", type=float, default=0.0)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--stop-on-error", action="store_true")
    p.add_argument("--report-json", default=None)

    p.set_defaults(func=handle_batch_update_daily_bars)


def _collect_symbols_from_args(args) -> list[str]:
    symbols: list[str] = []

    if args.symbols:
        symbols.extend(part.strip() for part in args.symbols.split(","))

    if args.symbols_file:
        symbols.extend(load_symbols_file(args.symbols_file))

    normalized: list[str] = []
    seen: set[str] = set()

    for symbol in symbols:
        symbol = str(symbol).strip()
        if not symbol:
            continue

        if symbol in seen:
            continue

        seen.add(symbol)
        normalized.append(symbol)

    return normalized


def handle_batch_update_daily_bars(args) -> int:
    try:
        symbols = _collect_symbols_from_args(args)

        if not symbols:
            _print_json(
                {
                    "ok": False,
                    "error": "either --symbols or --symbols-file is required",
                }
            )
            return 2

        if args.dry_run:
            update_func = lambda **kwargs: {"rows": 0, "dry_run": True}
            report = run_daily_bar_batch_update(
                symbols=symbols,
                start_date=args.start_date,
                end_date=args.end_date,
                update_func=update_func,
                batch_size=args.batch_size,
                max_retries=args.max_retries,
                retry_backoff_seconds=args.retry_backoff_seconds,
                rate_limit_seconds=args.rate_limit_seconds,
                dry_run=True,
                stop_on_error=args.stop_on_error,
            )

            if args.report_json:
                report["report_json"] = write_daily_bar_batch_update_report(
                    report,
                    args.report_json,
                )

            _print_json(report)
            return 0 if report.get("ok") else 1

        from src.datahub import DataHub

        h = DataHub()

        try:
            update_func = make_datahub_daily_bar_update_func(h)

            report = run_daily_bar_batch_update(
                symbols=symbols,
                start_date=args.start_date,
                end_date=args.end_date,
                update_func=update_func,
                batch_size=args.batch_size,
                max_retries=args.max_retries,
                retry_backoff_seconds=args.retry_backoff_seconds,
                rate_limit_seconds=args.rate_limit_seconds,
                dry_run=False,
                stop_on_error=args.stop_on_error,
            )

            if args.report_json:
                report["report_json"] = write_daily_bar_batch_update_report(
                    report,
                    args.report_json,
                )

            _print_json(report)
            return 0 if report.get("ok") else 1

        finally:
            close = getattr(h, "close", None)
            if callable(close):
                close()

    except DailyBarBatchUpdateError as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 2
    except Exception as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1





def add_final_checkpoint_subcommands(subparsers) -> None:
    p = subparsers.add_parser(
        "daily-bars-final-checkpoint",
        help="Run Daily Bars final checkpoint and generate ops guide.",
    )

    p.add_argument("--report-json", default=None)
    p.add_argument("--report-md", default=None)

    p.set_defaults(func=handle_daily_bars_final_checkpoint)


def handle_daily_bars_final_checkpoint(args) -> int:
    try:
        report = run_and_write_daily_bar_final_checkpoint(
            report_json=args.report_json,
            report_md=args.report_md,
        )

        _print_json(report)
        return 0 if report.get("ok") else 1

    except Exception as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

def _write_json(payload, stream):
    stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default))
    stream.write(chr(10))


def _json_default(value):
    if isinstance(value, (datetime, date)): return value.isoformat()
    item = getattr(value, "item", None)
    if callable(item): return item()
    return str(value)


def _close_service(service):
    for obj in [getattr(service, "store", None), getattr(service, "provider", None)]:
        close = getattr(obj, "close", None)
        if callable(close):
            try: close()
            except Exception: pass


if __name__ == "__main__":
    raise SystemExit(main())
