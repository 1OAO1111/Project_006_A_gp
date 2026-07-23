from __future__ import annotations

import json
from dataclasses import dataclass

import pandas as pd

import src.jobs.daily_archive_runner as runner_module
from src.jobs.daily_archive_runner import DailyArchiveRunner
from src.jobs.free_stockdb_process import FreeStockDBProcessResult
from src.jobs.trading_day_guard import DataReadinessResult, TradingDayDecision


class FakeProcessManager:
    def __init__(self, result=None):
        self.result = result or FreeStockDBProcessResult(
            status="already_running",
            running=True,
            started_by_runner=False,
            pid=None,
        )
        self.managed_process = object()
        self.stop_calls = []

    def ensure_running(self):
        return self.result

    def stop(self, **kwargs):
        self.stop_calls.append(kwargs)
        return FreeStockDBProcessResult(
            status="stopped",
            running=False,
            started_by_runner=True,
            pid=123,
        )


class FakeGuard:
    def __init__(self, status="trading_day"):
        self.status = status
        self.probe_symbols = ("600519.SH",)
        self.calls = []

    def decide(self, trade_date):
        self.calls.append(trade_date)
        return TradingDayDecision(
            trade_date=trade_date,
            status=self.status,
            reason="test",
        )


class FakeArchiveService:
    def __init__(self, failed=0, raises=None):
        self.source = "auto"
        self.failed = failed
        self.raises = raises
        self.calls = []

    def run(self, **kwargs):
        self.calls.append(kwargs)
        if self.raises:
            raise self.raises

        @dataclass(frozen=True)
        class Summary:
            trade_date: str
            source: str
            total: int
            success: int
            empty: int
            failed: int
            skipped: int
            result_log_path: str
            checkpoint_path: str

        return Summary(
            trade_date=kwargs["trade_date"],
            source=self.source,
            total=1,
            success=0 if self.failed else 1,
            empty=0,
            failed=self.failed,
            skipped=0,
            result_log_path="results.jsonl",
            checkpoint_path="checkpoint.json",
        )


class FakeHub:
    pass


def readiness(status="ready"):
    return DataReadinessResult(
        status=status,
        trade_date="2026-07-20",
        ready_symbols=("600519.SH",) if status == "ready" else (),
        latest_datetime="2026-07-20T15:00:00" if status == "ready" else None,
        reason="test readiness",
    )


def make_runner(tmp_path, *, process=None, guard=None, archive=None):
    return DailyArchiveRunner(
        hub=FakeHub(),
        archive_service=archive or FakeArchiveService(),
        process_manager=process or FakeProcessManager(),
        trading_day_guard=guard or FakeGuard(),
        state_dir=tmp_path / "state",
    )


def test_complete_success(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    runner = make_runner(tmp_path)
    result = runner.run(symbols=["000001.SZ"], trade_date="2026-07-20")
    assert result.status == "success"
    assert result.exit_code == 0
    assert json.loads(open(result.summary_path, encoding="utf-8").read())["status"] == "success"


def test_provider_failure_exit_3(tmp_path):
    process = FakeProcessManager(
        FreeStockDBProcessResult(
            status="failed",
            running=False,
            started_by_runner=False,
            pid=None,
            message="missing exe",
        )
    )
    result = make_runner(tmp_path, process=process).run(
        symbols=["000001.SZ"], trade_date="2026-07-20"
    )
    assert result.status == "provider_failed"
    assert result.exit_code == 3


def test_weekend_skip_exit_0(tmp_path):
    result = make_runner(tmp_path, guard=FakeGuard("non_trading_day")).run(
        symbols=["000001.SZ"], trade_date="2026-07-18"
    )
    assert result.status == "skipped_non_trading_day"
    assert result.exit_code == 0


def test_unknown_exit_4(tmp_path):
    result = make_runner(tmp_path, guard=FakeGuard("unknown")).run(
        symbols=["000001.SZ"], trade_date="2026-07-20"
    )
    assert result.status == "trading_day_unknown"
    assert result.exit_code == 4


def test_not_ready_exit_5(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module,
        "check_minute_data_readiness",
        lambda *a, **k: readiness("not_ready"),
    )
    archive = FakeArchiveService()
    result = make_runner(tmp_path, archive=archive).run(
        symbols=["000001.SZ"], trade_date="2026-07-20"
    )
    assert result.status == "data_not_ready"
    assert result.exit_code == 5
    assert archive.calls == []


def test_partial_failure_exit_1(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    result = make_runner(tmp_path, archive=FakeArchiveService(failed=1)).run(
        symbols=["000001.SZ"], trade_date="2026-07-20"
    )
    assert result.status == "partial_failure"
    assert result.exit_code == 1


def test_skip_guards_calls_archive(tmp_path):
    archive = FakeArchiveService()
    runner = make_runner(tmp_path, guard=FakeGuard("unknown"), archive=archive)
    result = runner.run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        skip_provider_start=True,
        skip_trading_day_guard=True,
        skip_readiness_check=True,
    )
    assert result.status == "success"
    assert len(archive.calls) == 1


def test_stop_only_runner_started_process(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    process = FakeProcessManager(
        FreeStockDBProcessResult(
            status="started",
            running=True,
            started_by_runner=True,
            pid=123,
        )
    )
    result = make_runner(tmp_path, process=process).run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        stop_provider_after_run=True,
    )
    assert result.status == "success"
    assert len(process.stop_calls) == 1


def test_existing_process_is_not_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    process = FakeProcessManager()
    make_runner(tmp_path, process=process).run(
        symbols=["000001.SZ"],
        trade_date="2026-07-20",
        stop_provider_after_run=True,
    )
    assert process.stop_calls == []


def test_task_exception_still_writes_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    result = make_runner(
        tmp_path, archive=FakeArchiveService(raises=RuntimeError("boom"))
    ).run(symbols=["000001.SZ"], trade_date="2026-07-20")
    assert result.status == "task_failed"
    assert result.exit_code == 2
    assert result.error_type == "RuntimeError"
    assert json.loads(open(result.summary_path, encoding="utf-8").read())["error_message"] == "boom"


def test_history_files_do_not_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner_module, "check_minute_data_readiness", lambda *a, **k: readiness()
    )
    runner = make_runner(tmp_path)
    runner.run(symbols=["000001.SZ"], trade_date="2026-07-20")
    runner.run(symbols=["000001.SZ"], trade_date="2026-07-20")
    files = list((tmp_path / "state" / "2026-07-20" / "runs").glob("*.json"))
    assert len(files) == 2
