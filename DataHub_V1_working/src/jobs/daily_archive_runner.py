from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from src.jobs.daily_minute_archive import (
    ArchiveRunSummary,
    normalize_symbols,
    normalize_trade_date,
    write_json_atomic,
)
from src.jobs.free_stockdb_process import FreeStockDBProcessResult
from src.jobs.trading_day_guard import (
    DataReadinessResult,
    TradingDayDecision,
    check_minute_data_readiness,
)


@dataclass(frozen=True)
class DailyArchiveRunResult:
    trade_date: str
    status: str
    exit_code: int
    started_at: str
    finished_at: str
    duration_ms: int
    provider_status: str
    trading_day_status: str
    readiness_status: str
    archive_summary: dict | None
    error_type: str | None
    error_message: str | None
    summary_path: str


class DailyArchiveRunner:
    def __init__(
        self,
        *,
        hub: Any,
        archive_service: Any,
        process_manager: Any,
        trading_day_guard: Any,
        state_dir: str | Path,
    ) -> None:
        self.hub = hub
        self.archive_service = archive_service
        self.process_manager = process_manager
        self.trading_day_guard = trading_day_guard
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _utc_now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _iso(value: datetime) -> str:
        return value.isoformat()

    def _history_path(self, trade_date: str, started_at: datetime) -> Path:
        directory = self.state_dir / trade_date / "runs"
        directory.mkdir(parents=True, exist_ok=True)
        base = started_at.astimezone().strftime("run_%Y%m%d_%H%M%S")
        candidate = directory / f"{base}.json"
        counter = 1
        while candidate.exists():
            candidate = directory / f"{base}_{counter:02d}.json"
            counter += 1
        return candidate

    @staticmethod
    def _provider_payload(result: FreeStockDBProcessResult) -> dict:
        return asdict(result)

    @staticmethod
    def _trading_day_payload(decision: TradingDayDecision) -> dict:
        return asdict(decision)

    @staticmethod
    def _readiness_payload(result: DataReadinessResult) -> dict:
        return asdict(result)

    @staticmethod
    def _archive_payload(summary: ArchiveRunSummary | dict | None) -> dict | None:
        if summary is None:
            return None
        if isinstance(summary, dict):
            return dict(summary)
        try:
            return asdict(summary)
        except TypeError:
            return {
                key: getattr(summary, key)
                for key in (
                    "trade_date",
                    "source",
                    "total",
                    "success",
                    "empty",
                    "failed",
                    "skipped",
                    "result_log_path",
                    "checkpoint_path",
                )
                if hasattr(summary, key)
            }

    def _write_summary(
        self,
        *,
        trade_date: str,
        started_at: datetime,
        finished_at: datetime,
        status: str,
        exit_code: int,
        provider_result: FreeStockDBProcessResult,
        trading_decision: TradingDayDecision,
        readiness_result: DataReadinessResult,
        archive_summary: ArchiveRunSummary | dict | None,
        error_type: str | None,
        error_message: str | None,
        provider_stop_result: FreeStockDBProcessResult | None,
    ) -> DailyArchiveRunResult:
        duration_ms = max(0, int((finished_at - started_at).total_seconds() * 1000))
        latest_path = self.state_dir / trade_date / "run_summary.json"
        history_path = self._history_path(trade_date, started_at)
        archive_payload = self._archive_payload(archive_summary)

        payload = {
            "trade_date": trade_date,
            "status": status,
            "exit_code": exit_code,
            "started_at": self._iso(started_at),
            "finished_at": self._iso(finished_at),
            "duration_ms": duration_ms,
            "provider": self._provider_payload(provider_result),
            "provider_stop": (
                self._provider_payload(provider_stop_result)
                if provider_stop_result is not None
                else None
            ),
            "trading_day": self._trading_day_payload(trading_decision),
            "readiness": self._readiness_payload(readiness_result),
            "archive_summary": archive_payload,
            "error_type": error_type,
            "error_message": error_message,
            "history_path": str(history_path),
        }
        write_json_atomic(history_path, payload)
        write_json_atomic(latest_path, payload)

        return DailyArchiveRunResult(
            trade_date=trade_date,
            status=status,
            exit_code=exit_code,
            started_at=self._iso(started_at),
            finished_at=self._iso(finished_at),
            duration_ms=duration_ms,
            provider_status=provider_result.status,
            trading_day_status=trading_decision.status,
            readiness_status=readiness_result.status,
            archive_summary=archive_payload,
            error_type=error_type,
            error_message=error_message,
            summary_path=str(latest_path),
        )

    def run(
        self,
        *,
        symbols: Iterable[str],
        trade_date: str,
        source: str = "auto",
        provider_source: str = "free_stockdb",
        resume: bool = True,
        force_refresh: bool = True,
        max_symbols: int | None = None,
        skip_provider_start: bool = False,
        skip_trading_day_guard: bool = False,
        skip_readiness_check: bool = False,
        stop_provider_after_run: bool = False,
    ) -> DailyArchiveRunResult:
        started_at = self._utc_now()
        normalized_date = normalize_trade_date(trade_date)
        normalized_symbols_list = normalize_symbols(symbols)
        normalized_source = str(source).strip().lower()
        normalized_provider_source = str(provider_source).strip().lower()
        if not normalized_source:
            raise ValueError("source cannot be empty.")
        if not normalized_provider_source:
            raise ValueError("provider_source cannot be empty.")

        provider_result = FreeStockDBProcessResult(
            status="not_running",
            running=False,
            started_by_runner=False,
            pid=None,
            message="Provider start was skipped.",
        )
        trading_decision = TradingDayDecision(
            trade_date=normalized_date,
            status="unknown",
            reason="Trading-day guard was not executed.",
        )
        readiness_result = DataReadinessResult(
            status="unknown",
            trade_date=normalized_date,
            ready_symbols=(),
            latest_datetime=None,
            reason="Readiness check was not executed.",
        )
        archive_summary: ArchiveRunSummary | dict | None = None
        status = "task_failed"
        exit_code = 2
        error_type: str | None = None
        error_message: str | None = None
        provider_stop_result: FreeStockDBProcessResult | None = None

        try:
            if not skip_provider_start:
                provider_result = self.process_manager.ensure_running()
                if provider_result.status == "failed" or not provider_result.running:
                    status = "provider_failed"
                    exit_code = 3
                    error_type = "FreeStockDBProcessError"
                    error_message = (provider_result.message or "Provider failed to start.")[:2000]
                    return self._finalize_with_optional_stop(
                        normalized_date,
                        started_at,
                        status,
                        exit_code,
                        provider_result,
                        trading_decision,
                        readiness_result,
                        archive_summary,
                        error_type,
                        error_message,
                        stop_provider_after_run,
                    )

            if skip_trading_day_guard:
                trading_decision = TradingDayDecision(
                    trade_date=normalized_date,
                    status="trading_day",
                    reason="Trading-day guard skipped by CLI option.",
                )
            else:
                trading_decision = self.trading_day_guard.decide(normalized_date)

            if trading_decision.status == "non_trading_day":
                status = "skipped_non_trading_day"
                exit_code = 0
                readiness_result = DataReadinessResult(
                    status="unknown",
                    trade_date=normalized_date,
                    ready_symbols=(),
                    latest_datetime=None,
                    reason="Readiness was not checked for a non-trading day.",
                )
                return self._finalize_with_optional_stop(
                    normalized_date,
                    started_at,
                    status,
                    exit_code,
                    provider_result,
                    trading_decision,
                    readiness_result,
                    archive_summary,
                    None,
                    None,
                    stop_provider_after_run,
                )

            if trading_decision.status != "trading_day":
                status = "trading_day_unknown"
                exit_code = 4
                error_type = "TradingDayUnknown"
                error_message = trading_decision.reason[:2000]
                return self._finalize_with_optional_stop(
                    normalized_date,
                    started_at,
                    status,
                    exit_code,
                    provider_result,
                    trading_decision,
                    readiness_result,
                    archive_summary,
                    error_type,
                    error_message,
                    stop_provider_after_run,
                )

            if skip_readiness_check:
                readiness_result = DataReadinessResult(
                    status="ready",
                    trade_date=normalized_date,
                    ready_symbols=(),
                    latest_datetime=None,
                    reason="Readiness check skipped by CLI option.",
                )
            else:
                readiness_result = check_minute_data_readiness(
                    self.hub,
                    trade_date=normalized_date,
                    source=normalized_provider_source,
                    probe_symbols=self.trading_day_guard.probe_symbols,
                )

            if readiness_result.status != "ready":
                status = "data_not_ready"
                exit_code = 5
                error_type = "DataNotReady"
                error_message = readiness_result.reason[:2000]
                return self._finalize_with_optional_stop(
                    normalized_date,
                    started_at,
                    status,
                    exit_code,
                    provider_result,
                    trading_decision,
                    readiness_result,
                    archive_summary,
                    error_type,
                    error_message,
                    stop_provider_after_run,
                )

            # The existing archive service owns checkpoint and JSONL semantics.
            self.archive_service.source = normalized_source
            archive_summary = self.archive_service.run(
                symbols=normalized_symbols_list,
                trade_date=normalized_date,
                resume=resume,
                force_refresh=force_refresh,
                max_symbols=max_symbols,
                skip_provider_health_check=True,
            )

            failed = int(getattr(archive_summary, "failed", 0))
            if failed > 0:
                status = "partial_failure"
                exit_code = 1
            else:
                status = "success"
                exit_code = 0

        except Exception as exc:
            status = "task_failed"
            exit_code = 2
            error_type = type(exc).__name__
            error_message = str(exc)[:2000]

        return self._finalize_with_optional_stop(
            normalized_date,
            started_at,
            status,
            exit_code,
            provider_result,
            trading_decision,
            readiness_result,
            archive_summary,
            error_type,
            error_message,
            stop_provider_after_run,
        )

    def _finalize_with_optional_stop(
        self,
        trade_date: str,
        started_at: datetime,
        status: str,
        exit_code: int,
        provider_result: FreeStockDBProcessResult,
        trading_decision: TradingDayDecision,
        readiness_result: DataReadinessResult,
        archive_summary: ArchiveRunSummary | dict | None,
        error_type: str | None,
        error_message: str | None,
        stop_provider_after_run: bool,
    ) -> DailyArchiveRunResult:
        provider_stop_result = None
        if stop_provider_after_run and provider_result.started_by_runner:
            try:
                provider_stop_result = self.process_manager.stop(
                    process=self.process_manager.managed_process,
                    started_by_runner=True,
                )
            except Exception as exc:
                provider_stop_result = FreeStockDBProcessResult(
                    status="failed",
                    running=True,
                    started_by_runner=True,
                    pid=provider_result.pid,
                    message=f"Failed to stop provider: {type(exc).__name__}: {exc}",
                )

        finished_at = self._utc_now()
        return self._write_summary(
            trade_date=trade_date,
            started_at=started_at,
            finished_at=finished_at,
            status=status,
            exit_code=exit_code,
            provider_result=provider_result,
            trading_decision=trading_decision,
            readiness_result=readiness_result,
            archive_summary=archive_summary,
            error_type=error_type,
            error_message=error_message,
            provider_stop_result=provider_stop_result,
        )
