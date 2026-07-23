import json
import os
import time

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_health import (
    MinuteBarHealthPolicy,
    export_minute_bar_health_report_json,
    format_minute_bar_health_report,
    run_minute_bar_health_check,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


def make_partition(
    root,
    *,
    with_data=True,
    symbol="000001.SZ",
):
    partition = (
        root
        / "source=akshare"
        / "adjust=none"
        / "frequency=5m"
        / f"symbol={symbol}"
    )

    partition.mkdir(
        parents=True,
        exist_ok=True,
    )

    if with_data:
        frame = pd.DataFrame(
            [
                {
                    "datetime":
                        "2026-07-17 09:35:00",
                    "symbol": symbol,
                    "open": 10.0,
                    "high": 10.2,
                    "low": 9.9,
                    "close": 10.1,
                    "volume": 100,
                },
                {
                    "datetime":
                        "2026-07-17 09:40:00",
                    "symbol": symbol,
                    "open": 10.1,
                    "high": 10.3,
                    "low": 10.0,
                    "close": 10.2,
                    "volume": 110,
                },
                {
                    "datetime":
                        "2026-07-17 09:45:00",
                    "symbol": symbol,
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


def make_job_store_factory(
    job_root,
):
    def factory(job_id):
        return MinuteBarJobStore(
            job_root,
            job_id,
        )

    return factory


def test_healthy_storage_and_job_pass(
    tmp_path,
):
    storage_root = tmp_path / "bars"
    job_root = tmp_path / "jobs"

    make_partition(storage_root)

    store = MinuteBarJobStore(
        job_root,
        "healthy-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_succeeded(
        task,
        row_count=3,
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        job_ids=("healthy-job",),
        job_store_factory=(
            make_job_store_factory(
                job_root
            )
        ),
    )

    assert report.passed is True
    assert report.status == "healthy"
    assert report.error_count == 0
    assert report.warning_count == 0

    assert (
        report.storage.healthy_partitions
        == 1
    )

    assert len(report.jobs) == 1
    assert report.jobs[0].passed is True


def test_missing_parquet_causes_failure(
    tmp_path,
):
    storage_root = tmp_path / "bars"

    make_partition(
        storage_root,
        with_data=False,
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        include_maintenance_preview=False,
    )

    assert report.passed is False
    assert report.status == "failed"

    codes = {
        finding.code
        for finding in report.findings
    }

    assert (
        "missing_data_partitions_exceeded"
        in codes
    )


def test_succeeded_job_without_partition_fails(
    tmp_path,
):
    storage_root = tmp_path / "bars"
    job_root = tmp_path / "jobs"

    store = MinuteBarJobStore(
        job_root,
        "missing-storage-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_succeeded(
        task,
        row_count=3,
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        job_ids=("missing-storage-job",),
        job_store_factory=(
            make_job_store_factory(
                job_root
            )
        ),
        include_maintenance_preview=False,
    )

    assert report.passed is False
    assert report.status == "failed"

    codes = {
        finding.code
        for finding in report.findings
    }

    assert (
        "succeeded_but_partition_missing"
        in codes
    )


def test_failed_but_complete_is_warning_by_default(
    tmp_path,
):
    storage_root = tmp_path / "bars"
    job_root = tmp_path / "jobs"

    make_partition(storage_root)

    store = MinuteBarJobStore(
        job_root,
        "recoverable-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_failed(
        task,
        error="process interrupted",
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        job_ids=("recoverable-job",),
        job_store_factory=(
            make_job_store_factory(
                job_root
            )
        ),
        include_maintenance_preview=False,
    )

    assert report.passed is True
    assert report.status == "warning"
    assert report.warning_count == 1

    assert (
        report.findings[0].code
        == "failed_but_data_complete"
    )


def test_strict_job_warning_policy_fails(
    tmp_path,
):
    storage_root = tmp_path / "bars"
    job_root = tmp_path / "jobs"

    make_partition(storage_root)

    store = MinuteBarJobStore(
        job_root,
        "strict-job",
    )

    task = make_task()

    store.register_tasks((task,))
    store.mark_running(task)
    store.mark_failed(
        task,
        error="process interrupted",
    )

    policy = MinuteBarHealthPolicy(
        fail_on_job_warnings=True,
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        job_ids=("strict-job",),
        job_store_factory=(
            make_job_store_factory(
                job_root
            )
        ),
        policy=policy,
        include_maintenance_preview=False,
    )

    assert report.passed is False
    assert report.status == "failed"
    assert report.error_count == 1


def test_stale_temp_file_generates_warning(
    tmp_path,
):
    storage_root = tmp_path / "bars"

    make_partition(storage_root)

    temporary_file = (
        storage_root
        / ".bars.parquet.tmp"
    )

    temporary_file.write_text(
        "stale",
        encoding="utf-8",
    )

    old_timestamp = (
        time.time() - 7200
    )

    os.utime(
        temporary_file,
        (
            old_timestamp,
            old_timestamp,
        ),
    )

    report = run_minute_bar_health_check(
        storage_root=storage_root,
        stale_after_seconds=3600,
    )

    assert report.passed is True
    assert report.status == "warning"

    assert report.maintenance is not None
    assert (
        report.maintenance.stale_temp_files
        == 1
    )

    codes = {
        finding.code
        for finding in report.findings
    }

    assert (
        "maintenance_actions_pending"
        in codes
    )


def test_export_json_and_format_text(
    tmp_path,
):
    storage_root = tmp_path / "bars"

    make_partition(storage_root)

    report = run_minute_bar_health_check(
        storage_root=storage_root,
    )

    output_file = (
        tmp_path
        / "reports"
        / "health.json"
    )

    exported = (
        export_minute_bar_health_report_json(
            report,
            output_file,
        )
    )

    assert exported == output_file
    assert output_file.exists()

    payload = json.loads(
        output_file.read_text(
            encoding="utf-8"
        )
    )

    assert payload["status"] == "healthy"
    assert payload["passed"] is True
    assert (
        payload["storage"]
        ["total_partitions"]
        == 1
    )

    text = format_minute_bar_health_report(
        report
    )

    assert (
        "Minute-Bar Health Report"
        in text
    )
    assert "Status: healthy" in text
    assert "Passed: True" in text
