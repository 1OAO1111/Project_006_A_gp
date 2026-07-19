import json

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


def make_task() -> MinuteBarBackfillTask:
    return MinuteBarBackfillTask(
        task_id="task-001",
        symbol="000001.SZ",
        frequency="5m",
        start=pd.Timestamp("2026-07-17 09:35:00"),
        end=pd.Timestamp("2026-07-17 09:45:00"),
        source="akshare",
        adjust="none",
    )


def test_job_store_round_trip(tmp_path):
    store = MinuteBarJobStore(tmp_path, "test-job")
    task = make_task()
    store.register_tasks((task,))
    running = store.mark_running(task)
    assert running["status"] == "running"
    assert running["attempts"] == 1
    store.mark_succeeded(task, row_count=3)
    loaded = store.get_task_record(task.task_id)
    assert loaded["status"] == "succeeded"
    assert loaded["row_count"] == 3
    assert loaded["attempts"] == 1


def test_job_store_records_failure(tmp_path):
    store = MinuteBarJobStore(tmp_path, "failed-job")
    task = make_task()
    store.mark_running(task)
    store.mark_failed(task, error="provider unavailable")
    loaded = store.get_task_record(task.task_id)
    assert loaded["status"] == "failed"
    assert loaded["error"] == "provider unavailable"


def test_state_file_is_valid_json(tmp_path):
    store = MinuteBarJobStore(tmp_path, "json-job")
    task = make_task()
    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_succeeded(task, row_count=2)
    content = json.loads(store.state_file.read_text(encoding="utf-8"))
    assert content["job_id"] == "json-job"
    assert content["tasks"]["task-001"]["status"] == "succeeded"
