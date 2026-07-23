import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_job_reconcile import (
    reconcile_minute_bar_job,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


def make_task(
    task_id="task-001",
):
    return MinuteBarBackfillTask(
        task_id=task_id,
        symbol="000001.SZ",
        frequency="5m",
        start=pd.Timestamp(
            "2026-07-17 09:35:00"
        ),
        end=pd.Timestamp(
            "2026-07-17 09:45:00"
        ),
        source="akshare",
        adjust="none",
    )


def make_storage_partition(root):
    partition = (
        root
        / "source=akshare"
        / "adjust=none"
        / "frequency=5m"
        / "symbol=000001.SZ"
    )

    partition.mkdir(
        parents=True,
        exist_ok=True,
    )

    frame = pd.DataFrame(
        [
            {
                "datetime":
                    "2026-07-17 09:35:00",
                "symbol": "000001.SZ",
                "open": 10.0,
                "high": 10.2,
                "low": 9.9,
                "close": 10.1,
                "volume": 100,
            },
            {
                "datetime":
                    "2026-07-17 09:40:00",
                "symbol": "000001.SZ",
                "open": 10.1,
                "high": 10.3,
                "low": 10.0,
                "close": 10.2,
                "volume": 110,
            },
            {
                "datetime":
                    "2026-07-17 09:45:00",
                "symbol": "000001.SZ",
                "open": 10.2,
                "high": 10.4,
                "low": 10.1,
                "close": 10.3,
                "volume": 120,
            },
        ]
    )

    frame.to_parquet(
        partition / "bars.parquet",
        index=False,
    )

    return partition


def test_succeeded_task_matches_storage(
    tmp_path,
):
    job_root = tmp_path / "jobs"
    storage_root = tmp_path / "bars"

    store = MinuteBarJobStore(
        job_root,
        "matched-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_succeeded(
        task,
        row_count=3,
    )

    make_storage_partition(
        storage_root
    )

    result = reconcile_minute_bar_job(
        job_store=store,
        storage_root=storage_root,
    )

    assert result.passed is True
    assert result.mismatch_count == 0
    assert result.matched_tasks == 1


def test_succeeded_missing_partition_is_repaired(
    tmp_path,
):
    store = MinuteBarJobStore(
        tmp_path / "jobs",
        "missing-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_succeeded(
        task,
        row_count=3,
    )

    result = reconcile_minute_bar_job(
        job_store=store,
        storage_root=tmp_path / "bars",
        repair_job_status=True,
    )

    assert result.mismatch_count == 1
    assert result.repaired_statuses == 1

    assert (
        result.mismatches[0].issue
        == "succeeded_but_partition_missing"
    )

    record = store.get_task_record(
        task.task_id
    )

    assert record["status"] == "failed"
    assert "ReconcileError" in (
        record["error"]
    )


def test_failed_task_with_complete_data_is_repaired(
    tmp_path,
):
    job_root = tmp_path / "jobs"
    storage_root = tmp_path / "bars"

    store = MinuteBarJobStore(
        job_root,
        "recover-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_failed(
        task,
        error="process interrupted",
    )

    make_storage_partition(
        storage_root
    )

    result = reconcile_minute_bar_job(
        job_store=store,
        storage_root=storage_root,
        repair_job_status=True,
    )

    assert result.mismatch_count == 1
    assert result.repaired_statuses == 1

    assert (
        result.mismatches[0].issue
        == "failed_but_data_complete"
    )

    record = store.get_task_record(
        task.task_id
    )

    assert record["status"] == "succeeded"
    assert record["row_count"] == 3
