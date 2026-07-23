import os
import time

from src.minute_bar_storage_audit import (
    audit_minute_bar_storage,
)
from src.minute_bar_storage_maintenance import (
    maintain_minute_bar_storage,
)


def make_old_file(
    path,
    *,
    age_seconds=7200,
):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        "stale",
        encoding="utf-8",
    )

    timestamp = (
        time.time() - age_seconds
    )

    os.utime(
        path,
        (
            timestamp,
            timestamp,
        ),
    )

    return path


def test_maintenance_dry_run_does_not_delete(
    tmp_path,
):
    temp_file = make_old_file(
        tmp_path / ".bars.parquet.tmp"
    )

    lock_file = make_old_file(
        tmp_path / ".partition.lock"
    )

    result = maintain_minute_bar_storage(
        tmp_path,
        stale_after_seconds=3600,
        dry_run=True,
    )

    assert result.stale_temp_files == 1
    assert result.stale_lock_files == 1
    assert result.planned_actions == 2
    assert result.executed_actions == 0

    assert temp_file.exists()
    assert lock_file.exists()


def test_maintenance_deletes_stale_artifacts(
    tmp_path,
):
    temp_file = make_old_file(
        tmp_path / ".bars.parquet.tmp"
    )

    lock_file = make_old_file(
        tmp_path / ".partition.lock"
    )

    result = maintain_minute_bar_storage(
        tmp_path,
        stale_after_seconds=3600,
        dry_run=False,
    )

    assert result.executed_actions == 2
    assert temp_file.exists() is False
    assert lock_file.exists() is False


def test_corrupt_parquet_is_quarantined(
    tmp_path,
):
    partition = (
        tmp_path
        / "source=akshare"
        / "adjust=none"
        / "frequency=5m"
        / "symbol=000001.SZ"
    )

    partition.mkdir(
        parents=True,
        exist_ok=True,
    )

    data_file = (
        partition / "bars.parquet"
    )

    data_file.write_bytes(
        b"not-a-valid-parquet-file"
    )

    audit = audit_minute_bar_storage(
        tmp_path
    )

    assert audit.corrupt_partitions == 1

    quarantine_root = (
        tmp_path / "quarantine-output"
    )

    result = maintain_minute_bar_storage(
        tmp_path,
        dry_run=False,
        quarantine_corrupt=True,
        quarantine_root=quarantine_root,
        audit=audit,
    )

    assert result.corrupt_files == 1
    assert result.executed_actions == 1
    assert data_file.exists() is False

    quarantined_files = list(
        quarantine_root.rglob(
            "*.parquet"
        )
    )

    assert len(quarantined_files) == 1
