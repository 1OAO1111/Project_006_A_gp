from datetime import date

import pandas as pd

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)
from src.minute_bar_job_store import MinuteBarJobStore
from src.minute_bar_dashboard import (
    MinuteBarJobDashboard,
    JobFilter,
)


def weekday(day: date) -> bool:
    return day.weekday() < 5


def _setup_jobs(tmp_path):
    tasks1 = build_minute_bar_backfill_plan(
        symbols=["000001.SZ"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        source="akshare",
        is_trade_day=weekday,
    )
    job_id1 = make_backfill_job_id(
        symbols=["000001.SZ"],
        frequency="5m",
        start="2026-07-17",
        end="2026-07-17 15:00:00",
        source="akshare",
        adjust=None,
    )
    store1 = MinuteBarJobStore(tmp_path, job_id1)
    store1.register_tasks(tasks1)
    store1.mark_succeeded(tasks1[0], row_count=3)

    tasks2 = build_minute_bar_backfill_plan(
        symbols=["600000.SH"],
        frequency="5m",
        start="2026-07-17 09:35:00",
        end="2026-07-17 09:45:00",
        source="akshare",
        is_trade_day=weekday,
    )
    job_id2 = make_backfill_job_id(
        symbols=["600000.SH"],
        frequency="5m",
        start="2026-07-17",
        end="2026-07-17 15:00:00",
        source="akshare",
        adjust=None,
    )
    store2 = MinuteBarJobStore(tmp_path, job_id2)
    store2.register_tasks(tasks2)
    store2.mark_running(tasks2[0])
    store2.mark_failed(tasks2[0], error="provider error")

    return job_id1, job_id2


def test_list_jobs_returns_all(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    jobs = dashboard.list_jobs()
    assert len(jobs) == 2
    job_ids = {j.job_id for j in jobs}
    assert job_id1 in job_ids
    assert job_id2 in job_ids


def test_filter_by_status(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    df = dashboard.filter_jobs(statuses=["failed"])
    assert len(df) == 1
    assert df.iloc[0]["failed_tasks"] > 0


def test_summary_table_specific_jobs(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    df = dashboard.summary_table(job_ids=[job_id1])
    assert len(df) == 1
    assert df.iloc[0]["job_id"] == job_id1
    assert df.iloc[0]["succeeded_tasks"] == 1


def test_export_csv(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    output = tmp_path / "reports" / "summary.csv"
    result = dashboard.export_csv(output)
    assert result.exists()
    df = pd.read_csv(result)
    assert len(df) == 2


def test_print_summary_empty(capsys):
    dashboard = MinuteBarJobDashboard("/nonexistent/path")
    dashboard.print_summary()
    captured = capsys.readouterr()
    assert "No jobs found." in captured.out


def test_job_filter_min_succeeded(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    df = dashboard.filter_jobs(min_succeeded=1)
    assert len(df) == 1
    assert df.iloc[0]["job_id"] == job_id1


def test_job_filter_max_failed(tmp_path):
    job_id1, job_id2 = _setup_jobs(tmp_path)
    dashboard = MinuteBarJobDashboard(tmp_path)
    df = dashboard.filter_jobs(max_failed=0)
    assert len(df) == 1
    assert df.iloc[0]["job_id"] == job_id1
