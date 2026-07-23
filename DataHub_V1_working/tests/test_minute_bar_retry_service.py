from datetime import date
import json

import pandas as pd

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)
from src.minute_bar_job_store import MinuteBarJobStore
from src.minute_bar_retry_service import retry_minute_bar_job


def weekday(day: date) -> bool:
    return day.weekday() < 5


def make_frame():
    return pd.DataFrame([
        {"symbol": "000001.SZ", "datetime": "2026-07-17 09:35:00", "close": 10.0},
        {"symbol": "000001.SZ", "datetime": "2026-07-17 09:40:00", "close": 10.5},
    ])


def _setup_failed_job(tmp_path):
    """Set up a job where one task has failed."""
    tasks = build_minute_bar_backfill_plan(
        symbols=["000001.SZ"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        source="akshare",
        is_trade_day=weekday,
    )
    job_id = make_backfill_job_id(
        symbols=["000001.SZ"],
        frequency="5m",
        start="2026-07-17",
        end="2026-07-17 15:00:00",
        source="akshare",
        adjust=None,
    )
    store = MinuteBarJobStore(tmp_path, job_id)
    store.register_tasks(tasks)
    store.mark_running(tasks[0])
    store.mark_failed(tasks[0], error="provider error")
    return tasks, store


def test_retry_only_failed_tasks(tmp_path):
    tasks, store = _setup_failed_job(tmp_path)
    call_count = {"count": 0}

    def run_update(**kwargs):
        call_count["count"] += 1
        return make_frame()

    result = retry_minute_bar_job(
        job_store=store,
        run_update=run_update,
        retry_statuses=["failed"],
        dry_run=False,
    )
    assert result.selected_tasks == 1
    assert result.recovered_stale_tasks == 0
    assert result.summary.succeeded_tasks == 1
    assert call_count["count"] == 1


def test_retry_preserves_attempt_count():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _setup_failed_job(tmp)
        call_count = {"count": 0}

        def run_update(**kwargs):
            call_count["count"] += 1
            return make_frame()

        retry_minute_bar_job(
            job_store=store,
            run_update=run_update,
            retry_statuses=["failed"],
        )
        record = store.get_task_record(tasks[0].task_id)
        assert record["attempts"] == 2
        assert call_count["count"] == 1


def test_retry_skips_completed_tasks():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tasks = build_minute_bar_backfill_plan(
            symbols=["000001.SZ"],
            frequency="5m",
            start="2026-07-17 09:35:00",
            end="2026-07-17 09:45:00",
            source="akshare",
            is_trade_day=weekday,
        )
        job_id = make_backfill_job_id(
            symbols=["000001.SZ"],
            frequency="5m",
            start="2026-07-17",
            end="2026-07-17 15:00:00",
            source="akshare",
            adjust=None,
        )
        store = MinuteBarJobStore(tmp, job_id)
        store.register_tasks(tasks)
        store.mark_succeeded(tasks[0], row_count=3)

        call_count = {"count": 0}

        def run_update(**kwargs):
            call_count["count"] += 1
            return make_frame()

        result = retry_minute_bar_job(
            job_store=store,
            run_update=run_update,
            retry_statuses=["failed"],
        )
        assert result.selected_tasks == 0
        assert call_count["count"] == 0


def test_dry_run_does_not_execute():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _setup_failed_job(tmp)
        call_count = {"count": 0}

        def run_update(**kwargs):
            call_count["count"] += 1
            return make_frame()

        result = retry_minute_bar_job(
            job_store=store,
            run_update=run_update,
            retry_statuses=["failed"],
            dry_run=True,
        )
        assert result.selected_tasks == 1
        assert result.summary.planned_tasks == 1
        assert result.summary.executed_tasks == 0
        assert call_count["count"] == 0
        record = store.get_task_record(tasks[0].task_id)
        assert record["status"] == "failed"


def test_retry_recovers_stale_running_tasks():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tasks = build_minute_bar_backfill_plan(
            symbols=["000001.SZ"],
            frequency="5m",
            start="2026-07-17 09:35:00",
            end="2026-07-17 09:45:00",
            source="akshare",
            is_trade_day=weekday,
        )
        job_id = make_backfill_job_id(
            symbols=["000001.SZ"],
            frequency="5m",
            start="2026-07-17",
            end="2026-07-17 15:00:00",
            source="akshare",
            adjust=None,
        )
        store = MinuteBarJobStore(tmp, job_id)
        store.register_tasks(tasks)
        store.mark_running(tasks[0])

        # Inject an old started_at_utc so stale detection triggers
        state = json.loads(store.state_file.read_text(encoding="utf-8"))
        state["tasks"][tasks[0].task_id]["started_at_utc"] = (
            "2026-07-17T08:00:00+00:00"
        )
        store.state_file.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        call_count = {"count": 0}

        def run_update(**kwargs):
            call_count["count"] += 1
            return make_frame()

        now = pd.Timestamp("2026-07-17T12:00:00+00:00")
        result = retry_minute_bar_job(
            job_store=store,
            run_update=run_update,
            retry_statuses=["failed"],
            recover_stale_running=True,
            stale_after_seconds=3600,
        )
        assert result.recovered_stale_tasks == 1
        assert result.summary.succeeded_tasks == 1
        assert call_count["count"] == 1
