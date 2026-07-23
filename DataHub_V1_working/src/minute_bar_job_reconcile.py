from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_job_admin import (
    task_from_job_record,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)
from src.minute_bar_storage_audit import (
    MinuteBarPartitionAudit,
    inspect_minute_bar_partition,
)


@dataclass(frozen=True)
class MinuteBarJobPartitionMismatch:
    """回填任务状态与实际存储之间的不一致。"""

    task_id: str
    symbol: str
    job_status: str
    issue: str
    severity: str
    partition_dir: Path | None
    details: str | None = None


@dataclass(frozen=True)
class MinuteBarJobReconcileResult:
    """分钟线回填作业对账结果。"""

    job_id: str
    total_tasks: int
    checked_tasks: int
    matched_tasks: int
    mismatch_count: int
    repaired_statuses: int
    mismatches: tuple[
        MinuteBarJobPartitionMismatch,
        ...
    ]

    @property
    def passed(self) -> bool:
        return self.mismatch_count == 0


def _normalize_compare_timestamp(
    value: object,
) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is not None:
        timestamp = (
            timestamp.tz_convert("UTC")
            .tz_localize(None)
        )

    return timestamp


def _resolve_task_partitions(
    storage_root: Path,
    task: MinuteBarBackfillTask,
) -> tuple[Path, ...]:
    """
    根据任务内容定位对应分区。

    source=auto 时，将 source 视为通配项。
    """
    if task.source == "auto":
        pattern = (
            "source=*/"
            f"adjust={task.adjust}/"
            f"frequency={task.frequency}/"
            f"symbol={task.symbol}"
        )

        return tuple(
            sorted(
                path
                for path in storage_root.glob(
                    pattern
                )
                if path.is_dir()
            )
        )

    expected = (
        storage_root
        / f"source={task.source}"
        / f"adjust={task.adjust}"
        / f"frequency={task.frequency}"
        / f"symbol={task.symbol}"
    )

    if expected.is_dir():
        return (expected,)

    return ()


def _load_task_range(
    partition: MinuteBarPartitionAudit,
    task: MinuteBarBackfillTask,
) -> tuple[int, bool, bool]:
    if partition.data_file is None:
        return 0, False, False

    frame = pd.read_parquet(
        partition.data_file
    )

    if "datetime" not in frame.columns:
        return 0, False, False

    normalized_datetimes = frame["datetime"].map(
        _normalize_compare_timestamp
    )

    start = _normalize_compare_timestamp(
        task.start
    )
    end = _normalize_compare_timestamp(
        task.end
    )

    selected = normalized_datetimes[
        (
            normalized_datetimes >= start
        )
        & (
            normalized_datetimes <= end
        )
    ]

    start_present = bool(
        (normalized_datetimes == start).any()
    )

    end_present = bool(
        (normalized_datetimes == end).any()
    )

    return (
        len(selected),
        start_present,
        end_present,
    )


def _append_mismatch(
    mismatches: list[
        MinuteBarJobPartitionMismatch
    ],
    *,
    task: MinuteBarBackfillTask,
    job_status: str,
    issue: str,
    severity: str,
    partition_dir: Path | None,
    details: str | None = None,
) -> None:
    mismatches.append(
        MinuteBarJobPartitionMismatch(
            task_id=task.task_id,
            symbol=task.symbol,
            job_status=job_status,
            issue=issue,
            severity=severity,
            partition_dir=partition_dir,
            details=details,
        )
    )


def reconcile_minute_bar_job(
    *,
    job_store: MinuteBarJobStore,
    storage_root: str | Path,
    repair_job_status: bool = False,
) -> MinuteBarJobReconcileResult:
    """
    核对作业状态与实际 Parquet 数据。

    自动识别：

    - succeeded_but_partition_missing
    - succeeded_but_partition_ambiguous
    - succeeded_but_data_unreadable
    - succeeded_but_range_missing
    - succeeded_but_boundary_missing
    - failed_but_data_complete
    - running_but_data_complete
    """
    root_path = Path(storage_root)

    state = job_store.load()
    task_records = state.get("tasks", {})

    if not isinstance(
        task_records,
        Mapping,
    ):
        raise ValueError(
            "Invalid minute-bar job state"
        )

    mismatches: list[
        MinuteBarJobPartitionMismatch
    ] = []

    checked_tasks = 0
    matched_tasks = 0
    repaired_statuses = 0

    for record in task_records.values():
        if not isinstance(record, Mapping):
            raise ValueError(
                "Invalid minute-bar task record"
            )

        task = task_from_job_record(record)

        job_status = str(
            record.get(
                "status",
                "pending",
            )
        ).strip().lower()

        checked_tasks += 1

        partition_paths = (
            _resolve_task_partitions(
                root_path,
                task,
            )
        )

        if not partition_paths:
            if job_status == "succeeded":
                _append_mismatch(
                    mismatches,
                    task=task,
                    job_status=job_status,
                    issue=(
                        "succeeded_but_"
                        "partition_missing"
                    ),
                    severity="error",
                    partition_dir=None,
                )

                if repair_job_status:
                    job_store.mark_failed(
                        task,
                        error=(
                            "ReconcileError: "
                            "succeeded task has no "
                            "matching storage partition"
                        ),
                    )
                    repaired_statuses += 1
            else:
                matched_tasks += 1

            continue

        if len(partition_paths) > 1:
            _append_mismatch(
                mismatches,
                task=task,
                job_status=job_status,
                issue=(
                    "task_partition_ambiguous"
                ),
                severity="error",
                partition_dir=None,
                details=";".join(
                    str(path)
                    for path in partition_paths
                ),
            )
            continue

        partition_path = partition_paths[0]

        partition = (
            inspect_minute_bar_partition(
                partition_path
            )
        )

        if partition.status in {
            "missing_data",
            "corrupt",
        }:
            if job_status == "succeeded":
                issue = (
                    "succeeded_but_"
                    "data_unreadable"
                    if partition.status
                    == "corrupt"
                    else
                    "succeeded_but_"
                    "data_missing"
                )

                _append_mismatch(
                    mismatches,
                    task=task,
                    job_status=job_status,
                    issue=issue,
                    severity="error",
                    partition_dir=(
                        partition_path
                    ),
                    details="|".join(
                        partition.issues
                    ),
                )

                if repair_job_status:
                    job_store.mark_failed(
                        task,
                        error=(
                            "ReconcileError: "
                            f"{issue}"
                        ),
                    )
                    repaired_statuses += 1
            else:
                matched_tasks += 1

            continue

        try:
            (
                range_row_count,
                start_present,
                end_present,
            ) = _load_task_range(
                partition,
                task,
            )
        except Exception as exc:
            _append_mismatch(
                mismatches,
                task=task,
                job_status=job_status,
                issue=(
                    "task_range_read_failed"
                ),
                severity="error",
                partition_dir=(
                    partition_path
                ),
                details=(
                    f"{type(exc).__name__}:"
                    f"{exc}"
                ),
            )
            continue

        data_complete = (
            range_row_count > 0
            and start_present
            and end_present
        )

        if job_status == "succeeded":
            if range_row_count == 0:
                _append_mismatch(
                    mismatches,
                    task=task,
                    job_status=job_status,
                    issue=(
                        "succeeded_but_"
                        "range_missing"
                    ),
                    severity="error",
                    partition_dir=(
                        partition_path
                    ),
                )

                if repair_job_status:
                    job_store.mark_failed(
                        task,
                        error=(
                            "ReconcileError: "
                            "task time range is "
                            "missing from partition"
                        ),
                    )
                    repaired_statuses += 1

            elif not data_complete:
                missing_boundaries = []

                if not start_present:
                    missing_boundaries.append(
                        "start"
                    )

                if not end_present:
                    missing_boundaries.append(
                        "end"
                    )

                _append_mismatch(
                    mismatches,
                    task=task,
                    job_status=job_status,
                    issue=(
                        "succeeded_but_"
                        "boundary_missing"
                    ),
                    severity="error",
                    partition_dir=(
                        partition_path
                    ),
                    details=",".join(
                        missing_boundaries
                    ),
                )

                if repair_job_status:
                    job_store.mark_failed(
                        task,
                        error=(
                            "ReconcileError: "
                            "task boundary bars "
                            "are missing: "
                            + ",".join(
                                missing_boundaries
                            )
                        ),
                    )
                    repaired_statuses += 1

            else:
                matched_tasks += 1

        elif (
            job_status in {
                "failed",
                "running",
            }
            and data_complete
        ):
            issue = (
                f"{job_status}_but_"
                "data_complete"
            )

            _append_mismatch(
                mismatches,
                task=task,
                job_status=job_status,
                issue=issue,
                severity="warning",
                partition_dir=(
                    partition_path
                ),
                details=(
                    f"row_count="
                    f"{range_row_count}"
                ),
            )

            if repair_job_status:
                job_store.mark_succeeded(
                    task,
                    row_count=range_row_count,
                )
                repaired_statuses += 1

        else:
            matched_tasks += 1

    return MinuteBarJobReconcileResult(
        job_id=job_store.job_id,
        total_tasks=len(task_records),
        checked_tasks=checked_tasks,
        matched_tasks=matched_tasks,
        mismatch_count=len(mismatches),
        repaired_statuses=(
            repaired_statuses
        ),
        mismatches=tuple(mismatches),
    )
