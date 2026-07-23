from datetime import date, timedelta

import json
import tempfile

import pandas as pd

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)
from src.minute_bar_job_admin import (
    MinuteBarJobOverview,
    export_minute_bar_job_csv,
    list_minute_bar_jobs,
    normalize_job_statuses,
    recover_stale_running_tasks,
    select_minute_bar_job_tasks,
    summarize_minute_bar_job,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def _make_test_job(tmp_path, with_running=False):
    """Create a test job with mixed statuses."""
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
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        source="akshare",
        adjust=None,
    )
    store = MinuteBarJobStore(tmp_path, job_id)
    store.register_tasks(tasks)

    if with_running:
        store.mark_running(tasks[0])

    return tasks, store


def test_summarize_job_counts_correctly():
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _make_test_job(tmp, with_running=False)
        store.mark_succeeded(tasks[0], row_count=3)
        overview = summarize_minute_bar_job(store)
        assert overview.total_tasks == 1
        assert overview.succeeded_tasks == 1
        assert overview.pending_tasks == 0
        assert overview.is_finished is True
        assert overview.passed is True
        assert overview.completion_ratio == 1.0


def test_summarize_with_running_task():
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _make_test_job(tmp, with_running=True)
        overview = summarize_minute_bar_job(store)
        assert overview.running_tasks == 1
        assert overview.is_finished is False
        assert overview.passed is False


def test_list_minute_bar_jobs():
    with tempfile.TemporaryDirectory() as tmp:
        tasks1 = build_minute_bar_backfill_plan(
            symbols=["000001.SZ"], frequency="5m",
            start="2026-07-17 09:35:00",
            end="2026-07-17 09:45:00",
            source="akshare", is_trade_day=weekday,
        )
        job_id1 = make_backfill_job_id(
            symbols=["000001.SZ"], frequency="5m",
            start="2026-07-17", end="2026-07-17 15:00:00",
            source="akshare", adjust=None,
        )
        store1 = MinuteBarJobStore(tmp, job_id1)
        store1.register_tasks(tasks1)

        tasks2 = build_minute_bar_backfill_plan(
            symbols=["600000.SH"], frequency="5m",
            start="2026-07-17 09:35:00",
            end="2026-07-17 09:45:00",
            source="akshare", is_trade_day=weekday,
        )
        job_id2 = make_backfill_job_id(
            symbols=["600000.SH"], frequency="5m",
            start="2026-07-17", end="2026-07-17 15:00:00",
            source="akshare", adjust=None,
        )
        store2 = MinuteBarJobStore(tmp, job_id2)
        store2.register_tasks(tasks2)

        jobs = list_minute_bar_jobs(tmp)
        assert len(jobs) == 2


def test_select_tasks_by_status():
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _make_test_job(tmp, with_running=False)
        store.mark_succeeded(tasks[0], row_count=3)
        selected = select_minute_bar_job_tasks(store, statuses=["succeeded"])
        assert len(selected) == 1
        assert selected[0].symbol == "000001.SZ"
        selected_none = select_minute_bar_job_tasks(store, statuses=None)
        assert len(selected_none) == 1


def test_normalize_job_statuses():
    result = normalize_job_statuses(["failed", "PENDING"])
    assert result == frozenset({"failed", "pending"})
    try:
        normalize_job_statuses(["invalid_status"])
        assert False, "Should have raised"
    except ValueError:
        pass
    assert normalize_job_statuses(None) is None


def test_recover_stale_running_tasks():
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _make_test_job(tmp, with_running=True)
        # Manually set an old started_at_utc so stale detection works
        state = json.loads(store.state_file.read_text(encoding="utf-8"))
        state["tasks"][tasks[0].task_id]["started_at_utc"] = (
            "2026-07-17T08:00:00+00:00"
        )
        store.state_file.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        now = pd.Timestamp("2026-07-17T12:00:00+00:00")
        recovered = recover_stale_running_tasks(
            store, stale_after_seconds=3600, now=now,
        )
        assert len(recovered) == 1
        assert recovered[0].symbol == "000001.SZ"
        record = store.get_task_record(tasks[0].task_id)
        assert record["status"] == "failed"


def test_export_job_csv(tmp_path):
    with tempfile.TemporaryDirectory() as tmp:
        tasks, store = _make_test_job(tmp, with_running=False)
        store.mark_succeeded(tasks[0], row_count=3)
        output = tmp_path / "report.csv"
        dest = export_minute_bar_job_csv(store, output)
        assert dest.exists()
        df = pd.read_csv(dest)
        assert len(df) == 1
        assert df.iloc[0]["job_id"] == "24f7fb72d8d2f408d647" or df.iloc[0]["job_id"] == make_backfill_job_id(
            symbols=["000001.SZ"], frequency="5m",
            start="2026-07-17 09:35:00",
            end="2026-07-17 09:45:00",
            source="akshare", adjust=None,
        )
        assert df.iloc[0]["status"] == "succeeded"
        assert df.iloc[0]["row_count"] == 3
