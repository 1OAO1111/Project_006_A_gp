"""Production orchestrator for the daily A-share 1m archive."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, is_dataclass
from datetime import date
import pathlib
from types import SimpleNamespace

from src.config import (
    ARCHIVE_STATE_DIR,
    DAILY_ARCHIVE_ALERT_DIR,
    DAILY_ARCHIVE_ALERT_ON_SUCCESS,
    DAILY_ARCHIVE_ALERT_WEBHOOK_TIMEOUT,
    DAILY_ARCHIVE_ALERT_WEBHOOK_URL,
    DAILY_ARCHIVE_DASHBOARD_DIR,
    DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS,
    DAILY_ARCHIVE_LOG_DIR,
    DAILY_ARCHIVE_PROBE_SYMBOLS,
    DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL,
    DAILY_ARCHIVE_PROVIDER_START_TIMEOUT,
    DAILY_ARCHIVE_SYMBOLS_FILE,
    FREE_STOCKDB_BASE_URL,
    FREE_STOCKDB_EXE,
    FREE_STOCKDB_VOLUME_MULTIPLIER,
    FREE_STOCKDB_WORKDIR,
    TRADING_CALENDAR_FILE,
    TRADING_CALENDAR_AUTO_SYNC,
)
from src.jobs.daily_archive_runner import DailyArchiveRunner
from src.jobs.daily_minute_archive import DailyMinuteArchiveService, load_symbols_file
from src.jobs.free_stockdb_process import FreeStockDBProcessManager
from src.jobs.trading_day_guard import TradingDayGuard


def _parse_probe_symbols(value: str) -> tuple[str, ...]:
    result = tuple(part.strip() for part in str(value).split(",") if part.strip())
    if not result:
        raise argparse.ArgumentTypeError("probe symbols cannot be empty")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the guarded daily 1m archive workflow.",
    )
    parser.add_argument(
        "--trade-date",
        default=None,
        help="Target date in YYYY-MM-DD format. Defaults to the local date.",
    )
    parser.add_argument(
        "--symbols-file",
        default=str(DAILY_ARCHIVE_SYMBOLS_FILE),
        help="TXT or CSV symbol file.",
    )
    parser.add_argument("--source", default="auto")
    parser.add_argument("--provider-source", default="free_stockdb")
    parser.add_argument("--state-dir", default=str(ARCHIVE_STATE_DIR))
    parser.add_argument("--calendar-file", default=str(TRADING_CALENDAR_FILE))
    parser.add_argument(
        "--probe-symbols",
        type=_parse_probe_symbols,
        default=tuple(DAILY_ARCHIVE_PROBE_SYMBOLS),
        help="Comma-separated symbols used for guard/readiness probes.",
    )
    parser.add_argument("--max-symbols", type=int, default=None)
    parser.add_argument("--sleep-seconds", type=float, default=0.5)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--no-force-refresh", action="store_true")
    parser.add_argument("--skip-provider-start", action="store_true")
    parser.add_argument("--skip-trading-day-guard", action="store_true")
    parser.add_argument("--skip-readiness-check", action="store_true")
    parser.add_argument("--stop-provider-after-run", action="store_true")
    parser.add_argument(
        "--skip-alerts",
        action="store_true",
        help="Skip local and Webhook archive notifications for this run.",
    )
    parser.add_argument(
        "--skip-dashboard",
        action="store_true",
        help="Skip rebuilding the offline archive dashboard for this run.",
    )
    parser.add_argument(
        "--skip-calendar-sync",
        action="store_true",
        help="Skip trading calendar preflight sync for this run.",
    )
    parser.add_argument(
        "--force-calendar-sync",
        action="store_true",
        help="Force trading calendar sync even if file is fresh.",
    )
    return parser


def _build_runtime(args):
    # Imports are intentionally lazy so --help and argument tests do not require
    # the full storage stack to be imported.
    from src.datahub import DataHub
    from src.providers.akshare_bar_provider import AkShareBarProvider
    from src.providers.free_stockdb_bar_provider import FreeStockDBBarProvider
    from src.providers.health_aware_bar_provider_router import (
        HealthAwareBarProviderRouter,
    )

    free_provider = FreeStockDBBarProvider(
        base_url=FREE_STOCKDB_BASE_URL,
        volume_multiplier=FREE_STOCKDB_VOLUME_MULTIPLIER,
    )
    akshare_provider = AkShareBarProvider()
    router = HealthAwareBarProviderRouter(
        providers=[free_provider, akshare_provider],
        provider_order=["free_stockdb", "akshare"],
    )
    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )
    archive_service = DailyMinuteArchiveService(
        hub=hub,
        source=args.source,
        state_dir=args.state_dir,
        sleep_seconds=args.sleep_seconds,
    )
    process_manager = FreeStockDBProcessManager(
        executable=FREE_STOCKDB_EXE,
        workdir=FREE_STOCKDB_WORKDIR,
        provider=free_provider,
        log_dir=DAILY_ARCHIVE_LOG_DIR,
        start_timeout_seconds=DAILY_ARCHIVE_PROVIDER_START_TIMEOUT,
        poll_interval_seconds=DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL,
    )
    guard = TradingDayGuard(
        hub,
        source=args.provider_source,
        calendar_file=args.calendar_file,
        probe_symbols=args.probe_symbols,
    )
    runner = DailyArchiveRunner(
        hub=hub,
        archive_service=archive_service,
        process_manager=process_manager,
        trading_day_guard=guard,
        state_dir=args.state_dir,
    )
    return runner, hub, free_provider


def _result_payload(result) -> dict:
    if is_dataclass(result):
        return asdict(result)
    if isinstance(result, dict):
        return dict(result)
    if hasattr(result, "__dict__"):
        return dict(vars(result))
    return {
        key: getattr(result, key)
        for key in (
            "trade_date",
            "status",
            "exit_code",
            "started_at",
            "finished_at",
            "duration_ms",
            "provider_status",
            "trading_day_status",
            "readiness_status",
            "archive_summary",
            "error_type",
            "error_message",
            "summary_path",
        )
        if hasattr(result, key)
    }


def _run_monitoring(result, args) -> dict:
    monitoring = {
        "alerts": [],
        "dashboard": {"status": "skipped", "output_path": None},
        "monitoring_errors": [],
    }

    if not args.skip_alerts:
        try:
            from src.monitoring.archive_alerts import (
                ArchiveAlertService,
                JsonlAlertSink,
                WebhookAlertSink,
            )

            sinks = [JsonlAlertSink(DAILY_ARCHIVE_ALERT_DIR)]
            if DAILY_ARCHIVE_ALERT_WEBHOOK_URL:
                sinks.append(
                    WebhookAlertSink(
                        url=DAILY_ARCHIVE_ALERT_WEBHOOK_URL,
                        timeout_seconds=DAILY_ARCHIVE_ALERT_WEBHOOK_TIMEOUT,
                    )
                )
            alert_results = ArchiveAlertService(
                sinks=sinks,
                state_dir=DAILY_ARCHIVE_ALERT_DIR,
                alert_on_success=DAILY_ARCHIVE_ALERT_ON_SUCCESS,
            ).process_run_result(result)
            monitoring["alerts"] = alert_results
            monitoring["monitoring_errors"].extend(
                item for item in alert_results if item.get("status") == "failed"
            )
        except Exception as exc:
            monitoring["monitoring_errors"].append(
                {
                    "component": "alerts",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:500],
                }
            )
    else:
        monitoring["alerts"] = []

    if not args.skip_dashboard:
        try:
            from src.monitoring.archive_dashboard import ArchiveDashboardBuilder

            dashboard_result = ArchiveDashboardBuilder(
                archive_state_dir=args.state_dir,
                dashboard_dir=DAILY_ARCHIVE_DASHBOARD_DIR,
                recent_days=DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS,
            ).build()
            monitoring["dashboard"] = {
                "status": "success",
                **asdict(dashboard_result),
            }
        except Exception as exc:
            error = {
                "component": "dashboard",
                "error_type": type(exc).__name__,
                "error_message": str(exc)[:500],
            }
            monitoring["dashboard"] = {"status": "failed", **error}
            monitoring["monitoring_errors"].append(error)

    return monitoring


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    trade_date = args.trade_date or date.today().isoformat()

    hub = None
    free_provider = None
    try:
        symbols = load_symbols_file(args.symbols_file)

        # Trading calendar preflight sync (before building runtime to avoid starting stockdb)
        preflight = {"trading_calendar": None}
        do_skip_calendar = args.skip_calendar_sync
        do_force_calendar = getattr(args, "force_calendar_sync", False)

        if not do_skip_calendar:
            try:
                from src.trading_calendar_sync import (
                    sync_trading_calendar,
                )

                _auto_sync = getattr(args, "trading_calendar_auto_sync", TRADING_CALENDAR_AUTO_SYNC)
                if do_force_calendar:
                    _auto_sync = False

                # Suppress BaoStock login/logout messages that pollute stdout
                import io as _io
                _old_stdout = sys.stdout
                sys.stdout = _io.StringIO()
                try:
                    from src.config import (
                        TRADING_CALENDAR_SYNC_SOURCE,
                        TRADING_CALENDAR_SYNC_START,
                        TRADING_CALENDAR_FUTURE_DAYS,
                        TRADING_CALENDAR_MAX_AGE_DAYS,
                        TRADING_CALENDAR_SYNC_TIMEOUT,
                    )

                    def _get(args, name, default):
                        value = getattr(args, name.replace("-", "_"), None)
                        return default if value is None else value

                    _lock_path = str(pathlib.Path(args.calendar_file).parent / "trading_calendar.sync.lock")

                    _preflight_result = sync_trading_calendar(
                        output_path=args.calendar_file,
                        auto_sync=_auto_sync,
                        sync_start=_get(args, "start_date", TRADING_CALENDAR_SYNC_START),
                        sync_end=None,
                        future_days=_get(args, "future_days", TRADING_CALENDAR_FUTURE_DAYS),
                        max_age_days=_get(args, "max_age_days", TRADING_CALENDAR_MAX_AGE_DAYS),
                        sync_source=_get(args, "source", TRADING_CALENDAR_SYNC_SOURCE),
                        sync_timeout=_get(args, "timeout", TRADING_CALENDAR_SYNC_TIMEOUT),
                        lock_path=_lock_path,
                    )
                finally:
                    sys.stdout = _old_stdout

                preflight["trading_calendar"] = {
                    "status": _preflight_result.status,
                    "source": _preflight_result.source,
                    "row_count": _preflight_result.row_count,
                    "updated": _preflight_result.updated,
                    "error_type": _preflight_result.error_type,
                    "error_message": (_preflight_result.error_message or "")[:500],
                }
                if _preflight_result.status == "failed":
                    print(
                        f"Calendar sync failed (no existing file): "
                        f"{_preflight_result.error_type}: {_preflight_result.error_message[:200]}",
                        file=sys.stderr,
                    )
            except Exception as _preflight_exc:
                preflight["trading_calendar"] = {
                    "status": "error",
                    "error_type": type(_preflight_exc).__name__,
                    "error_message": str(_preflight_exc)[:500],
                }
                print(
                    f"Calendar sync preflight error: {_preflight_exc}",
                    file=sys.stderr,
                )

        runner, hub, free_provider = _build_runtime(args)
        result = runner.run(
            symbols=symbols,
            trade_date=trade_date,
            source=args.source,
            provider_source=args.provider_source,
            resume=not args.no_resume,
            force_refresh=not args.no_force_refresh,
            max_symbols=args.max_symbols,
            skip_provider_start=args.skip_provider_start,
            skip_trading_day_guard=args.skip_trading_day_guard,
            skip_readiness_check=args.skip_readiness_check,
            stop_provider_after_run=args.stop_provider_after_run,
        )
        result_payload = _result_payload(result)
        result_payload["preflight"] = preflight
        result_payload["monitoring"] = _run_monitoring(result, args)
        print(json.dumps(result_payload, ensure_ascii=False, indent=2))
        if result.exit_code == 2 and result.error_message:
            print(
                f"Task failed: {result.error_type}: {result.error_message}",
                file=sys.stderr,
            )
        return result.exit_code
    except Exception as exc:
        failed_result = SimpleNamespace(
            trade_date=trade_date,
            status="task_failed",
            exit_code=2,
            archive_summary=None,
            error_type=type(exc).__name__,
            error_message=str(exc)[:2000],
            summary_path=None,
        )
        payload = _result_payload(failed_result)
        payload["monitoring"] = _run_monitoring(failed_result, args)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        print(
            f"Task failed: {type(exc).__name__}: {str(exc)[:500]}",
            file=sys.stderr,
        )
        return 2
    finally:
        if hub is not None:
            try:
                hub.close()
            except Exception:
                pass
        elif free_provider is not None:
            try:
                free_provider.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
