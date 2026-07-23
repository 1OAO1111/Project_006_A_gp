from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
    VALID_TASK_STATUSES,
)


@dataclass(frozen=True)
class MinuteBarJobOverview:
    """Summary info for a minute bar backfill job."""

    job_id: str
    total_tasks: int
    pending_tasks: int
    running_tasks: int
    succeeded_tasks: int
    failed_tasks: int
    skipped_tasks: int
    created_at_utc: str | None
    updated_at_utc: str | None
    state_file: Path

    @property
    def completed_tasks(self) -> int:
        return self.succeeded_tasks + self.skipped_tasks

    @property
    def is_finished(self) -> bool:
        return self.pending_tasks == 0 and self.running_tasks == 0

    @property
    def passed(self) -> bool:
        return self.is_finished and self.failed_tasks == 0

    @property
    def completion_ratio(self) -> float:
        if self.total_tasks == 0:
            return 1.0
        return self.completed_tasks / self.total_tasks


def normalize_job_statuses(
    statuses: Iterable[str] | None,
) -> frozenset[str] | None:
    """Validate and normalize task statuses. None means no filter."""
    if statuses is None:
        return None
    normalized = frozenset(
        str(status).strip().lower() for status in statuses
    )
    invalid = normalized.difference(VALID_TASK_STATUSES)
    if invalid:
        raise ValueError(
            f"Unsupported minute-bar task statuses: {sorted(invalid)}"
        )
    return normalized


def task_from_job_record(
    record: Mapping[str, object],
) -> MinuteBarBackfillTask:
    """Recover a backfill task object from a job state record."""
    task_payload = record.get("task")
    if not isinstance(task_payload, Mapping):
        raise ValueError(
            "Job task record is missing the task payload"
        )
    required_fields = (
        "task_id", "symbol", "frequency",
        "start", "end", "source", "adjust",
    )
    missing = [f for f in required_fields if f not in task_payload]
    if missing:
        raise ValueError(
            f"Job task payload is missing fields: {missing}"
        )
    return MinuteBarBackfillTask(
        task_id=str(task_payload["task_id"]),
        symbol=str(task_payload["symbol"]),
        frequency=str(task_payload["frequency"]),
        start=pd.Timestamp(task_payload["start"]),
        end=pd.Timestamp(task_payload["end"]),
        source=str(task_payload["source"]),
        adjust=str(task_payload["adjust"]),
    )


def summarize_minute_bar_job(
    job_store: MinuteBarJobStore,
) -> MinuteBarJobOverview:
    """Summarize a single minute bar backfill job."""
    state = job_store.load()
    task_records = state.get("tasks", {})
    if not isinstance(task_records, Mapping):
        raise ValueError("Invalid minute-bar job state")

    counts = {status: 0 for status in VALID_TASK_STATUSES}
    for record in task_records.values():
        if not isinstance(record, Mapping):
            raise ValueError("Invalid minute-bar task record")
        status = str(record.get("status", "pending")).strip().lower()
        if status not in VALID_TASK_STATUSES:
            raise ValueError(
                f"Invalid minute-bar task status: {status!r}"
            )
        counts[status] += 1

    return MinuteBarJobOverview(
        job_id=job_store.job_id,
        total_tasks=len(task_records),
        pending_tasks=counts["pending"],
        running_tasks=counts["running"],
        succeeded_tasks=counts["succeeded"],
        failed_tasks=counts["failed"],
        skipped_tasks=counts["skipped"],
        created_at_utc=state.get("created_at_utc"),
        updated_at_utc=state.get("updated_at_utc"),
        state_file=job_store.state_file,
    )


def list_minute_bar_jobs(
    root: str | Path,
    *,
    strict: bool = True,
) -> tuple[MinuteBarJobOverview, ...]:
    """
    List all minute bar backfill jobs in a directory.

    strict=True: raise on corrupted state files.
    strict=False: skip corrupted state files.
    """
    root_path = Path(root)
    if not root_path.exists():
        return ()

    overviews: list[MinuteBarJobOverview] = []
    for state_file in root_path.glob("*.json"):
        job_id = state_file.stem
        try:
            store = MinuteBarJobStore(root_path, job_id)
            overview = summarize_minute_bar_job(store)
            overviews.append(overview)
        except Exception:
            if strict:
                raise

    def sort_key(ov: MinuteBarJobOverview) -> pd.Timestamp:
        value = ov.updated_at_utc
        if not value:
            return pd.Timestamp.min.tz_localize("UTC")
        ts = pd.Timestamp(value)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        return ts

    return tuple(sorted(overviews, key=sort_key, reverse=True))


def select_minute_bar_job_tasks(
    job_store: MinuteBarJobStore,
    *,
    statuses: Iterable[str] | None = None,
) -> tuple[MinuteBarBackfillTask, ...]:
    """Select tasks from a job filtered by status."""
    normalized_statuses = normalize_job_statuses(statuses)
    state = job_store.load()
    task_records = state.get("tasks", {})
    if not isinstance(task_records, Mapping):
        raise ValueError("Invalid minute-bar job state")

    selected: list[MinuteBarBackfillTask] = []
    for record in task_records.values():
        if not isinstance(record, Mapping):
            raise ValueError("Invalid minute-bar task record")
        status = str(record.get("status", "pending")).strip().lower()
        if status not in VALID_TASK_STATUSES:
            raise ValueError(
                f"Invalid minute-bar task status: {status!r}"
            )
        if normalized_statuses is not None and status not in normalized_statuses:
            continue
        selected.append(task_from_job_record(record))

    selected.sort(
        key=lambda t: (t.start, t.symbol, t.frequency, t.task_id)
    )
    return tuple(selected)


def _to_utc_timestamp(value: object) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def recover_stale_running_tasks(
    job_store: MinuteBarJobStore,
    *,
    stale_after_seconds: float,
    now: object | None = None,
) -> tuple[MinuteBarBackfillTask, ...]:
    """
    Mark running tasks that have been stuck longer than stale_after_seconds as failed.

    Use cases:
    - Process was force-killed
    - Host lost power
    - Provider request permanently hung
    - Previous run did not complete cleanly
    """
    if stale_after_seconds < 0:
        raise ValueError("stale_after_seconds cannot be negative")

    now_ts = pd.Timestamp.now(tz="UTC") if now is None else _to_utc_timestamp(now)
    state = job_store.load()
    task_records = state.get("tasks", {})
    if not isinstance(task_records, Mapping):
        raise ValueError("Invalid minute-bar job state")

    recovered: list[MinuteBarBackfillTask] = []
    for record in task_records.values():
        if not isinstance(record, Mapping):
            continue
        status = str(record.get("status", "")).strip().lower()
        if status != "running":
            continue

        started_at = record.get("started_at_utc")
        is_stale = False
        if not started_at:
            is_stale = True
        else:
            try:
                started_ts = _to_utc_timestamp(started_at)
                elapsed = (now_ts - started_ts).total_seconds()
                is_stale = elapsed >= stale_after_seconds
            except Exception:
                is_stale = True

        if not is_stale:
            continue

        task = task_from_job_record(record)
        job_store.mark_failed(
            task,
            error=(
                f"StaleRunningTask: task remained in running state "
                f"for at least {stale_after_seconds} seconds"
            ),
        )
        recovered.append(task)

    return tuple(recovered)


def export_minute_bar_job_csv(
    job_store: MinuteBarJobStore,
    output_file: str | Path,
) -> Path:
    """Export minute bar backfill job audit details to CSV."""
    state = job_store.load()
    task_records = state.get("tasks", {})
    if not isinstance(task_records, Mapping):
        raise ValueError("Invalid minute-bar job state")

    rows: list[dict[str, object]] = []
    for task_id, record in task_records.items():
        if not isinstance(record, Mapping):
            raise ValueError("Invalid minute-bar task record")
        task = task_from_job_record(record)
        rows.append({
            "job_id": job_store.job_id,
            "task_id": task_id,
            "symbol": task.symbol,
            "frequency": task.frequency,
            "start": task.start.isoformat(),
            "end": task.end.isoformat(),
            "source": task.source,
            "adjust": task.adjust,
            "status": record.get("status"),
            "attempts": int(record.get("attempts", 0)),
            "row_count": int(record.get("row_count", 0)),
            "error": record.get("error"),
            "started_at_utc": record.get("started_at_utc"),
            "finished_at_utc": record.get("finished_at_utc"),
            "job_created_at_utc": state.get("created_at_utc"),
            "job_updated_at_utc": state.get("updated_at_utc"),
        })

    columns = [
        "job_id", "task_id", "symbol", "frequency",
        "start", "end", "source", "adjust",
        "status", "attempts", "row_count", "error",
        "started_at_utc", "finished_at_utc",
        "job_created_at_utc", "job_updated_at_utc",
    ]
    frame = pd.DataFrame(rows, columns=columns)
    if not frame.empty:
        frame = frame.sort_values(
            ["start", "symbol", "frequency", "task_id"],
            kind="stable",
        ).reset_index(drop=True)

    destination = Path(output_file)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_file = destination.with_name(
        f".{destination.name}.{uuid.uuid4().hex}.tmp"
    )
    frame.to_csv(temporary_file, index=False, encoding="utf-8-sig")
    os.replace(temporary_file, destination)
    return destination
