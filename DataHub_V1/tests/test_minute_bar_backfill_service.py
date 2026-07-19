from datetime import date

import pandas as pd

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
)
from src.minute_bar_backfill_service import (
    execute_minute_bar_backfill,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def make_tasks():
    return build_minute_bar_backfill_plan(
        symbols=["000001.SZ"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        source="akshare",
        is_trade_day=weekday,
    )


def make_frame():
    return pd.DataFrame([
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-17 09:35:00",
            "close": 10.0,
        },
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-17 09:40:00",
            "close": 10.5,
        },
        {
            "symbol": "000001.SZ",
            "datetime": "2026-07-17 09:45:00",
            "close": 11.0,
        },
    ])


def test_backfill_executes_and_persists_success(tmp_path):
    tasks = make_tasks()
    store = MinuteBarJobStore(tmp_path, "backfill-job")
    calls = []

    def run_update(**kwargs):
        calls.append(kwargs)
        return make_frame()

    summary = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
    )
    assert summary.passed is True
    assert summary.total_tasks == 1
    assert summary.executed_tasks == 1
    assert summary.succeeded_tasks == 1
    assert summary.failed_tasks == 0
    assert summary.fetched_rows == 3
    assert len(calls) == 1

    record = store.get_task_record(tasks[0].task_id)
    assert record["status"] == "succeeded"
    assert record["row_count"] == 3


def test_second_run_skips_completed_task(tmp_path):
    tasks = make_tasks()
    store = MinuteBarJobStore(tmp_path, "resume-job")
    calls = []

    def run_update(**kwargs):
        calls.append(kwargs)
        return make_frame()

    first = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
    )
    second = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
    )
    assert first.succeeded_tasks == 1
    assert second.executed_tasks == 0
    assert second.skipped_completed_tasks == 1
    assert len(calls) == 1


def test_transient_failure_is_retried(tmp_path):
    tasks = make_tasks()
    store = MinuteBarJobStore(tmp_path, "retry-job")
    attempts = {"count": 0}

    def run_update(**kwargs):
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise ConnectionError("temporary provider error")
        return make_frame()

    summary = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
        max_attempts=3,
        retry_backoff_seconds=0,
    )
    assert summary.passed is True
    assert summary.succeeded_tasks == 1
    assert attempts["count"] == 2
    result = summary.results[0]
    assert result.attempts_this_run == 2


def test_permanent_failure_is_recorded(tmp_path):
    tasks = make_tasks()
    store = MinuteBarJobStore(tmp_path, "failure-job")

    def run_update(**kwargs):
        raise RuntimeError("permanent provider error")

    summary = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
        max_attempts=2,
        continue_on_error=True,
    )
    assert summary.passed is False
    assert summary.failed_tasks == 1
    record = store.get_task_record(tasks[0].task_id)
    assert record["status"] == "failed"
    assert record["attempts"] == 2
    assert "permanent provider error" in record["error"]


def test_dry_run_does_not_execute_or_write(tmp_path):
    tasks = make_tasks()
    store = MinuteBarJobStore(tmp_path, "dry-run-job")
    calls = []

    def run_update(**kwargs):
        calls.append(kwargs)
        return make_frame()

    summary = execute_minute_bar_backfill(
        tasks=tasks,
        job_store=store,
        run_update=run_update,
        dry_run=True,
    )
    assert summary.planned_tasks == 1
    assert summary.executed_tasks == 0
    assert len(calls) == 0
    assert store.state_file.exists() is False
