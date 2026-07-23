from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Iterable

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


RunUpdate = Callable[..., object]
SleepFunction = Callable[[float], None]


@dataclass(frozen=True)
class MinuteBarTaskExecutionResult:
    task: MinuteBarBackfillTask
    status: str
    attempts_this_run: int
    row_count: int
    error: str | None


@dataclass(frozen=True)
class MinuteBarBackfillSummary:
    job_id: str
    total_tasks: int
    executed_tasks: int
    succeeded_tasks: int
    failed_tasks: int
    skipped_completed_tasks: int
    planned_tasks: int
    fetched_rows: int
    results: tuple[MinuteBarTaskExecutionResult, ...]

    @property
    def passed(self) -> bool:
        return self.failed_tasks == 0


def _extract_row_count(result: object) -> int:
    """Extract row count from common return types."""
    if result is None:
        return 0
    if isinstance(result, pd.DataFrame):
        return len(result)
    data = getattr(result, "data", None)
    if isinstance(data, pd.DataFrame):
        return len(data)
    fetched_rows = getattr(result, "fetched_rows", None)
    if fetched_rows is not None:
        return int(fetched_rows)
    if isinstance(result, dict):
        for key in ("row_count", "fetched_rows", "rows"):
            if key in result:
                return int(result[key])
    return 0


def execute_minute_bar_backfill(
    *,
    tasks: Iterable[MinuteBarBackfillTask],
    job_store: MinuteBarJobStore,
    run_update: RunUpdate,
    max_attempts: int = 3,
    retry_backoff_seconds: float = 0.0,
    continue_on_error: bool = True,
    force: bool = False,
    dry_run: bool = False,
    sleep_function: SleepFunction = time.sleep,
) -> MinuteBarBackfillSummary:
    """
    Execute minute bar backfill tasks with breakpoint resume support.

    Rules:
    - Succeeded tasks are skipped by default
    - Failed tasks are retried on next run
    - force=True re-executes succeeded tasks
    - dry_run=True only shows plan without modifying state
    - Each task retries up to max_attempts times
    """
    task_list = tuple(tasks)
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    if retry_backoff_seconds < 0:
        raise ValueError("retry_backoff_seconds cannot be negative")

    if not dry_run:
        job_store.register_tasks(task_list)

    results: list[MinuteBarTaskExecutionResult] = []
    executed_tasks = 0
    succeeded_tasks = 0
    failed_tasks = 0
    skipped_completed_tasks = 0
    planned_tasks = 0
    fetched_rows = 0

    for task in task_list:
        if dry_run:
            planned_tasks += 1
            results.append(MinuteBarTaskExecutionResult(
                task=task,
                status="planned",
                attempts_this_run=0,
                row_count=0,
                error=None,
            ))
            continue

        existing_status = job_store.get_task_status(task.task_id)

        if existing_status == "succeeded" and not force:
            skipped_completed_tasks += 1
            existing_record = job_store.get_task_record(task.task_id) or {}
            row_count = int(existing_record.get("row_count", 0))
            results.append(MinuteBarTaskExecutionResult(
                task=task,
                status="skipped_completed",
                attempts_this_run=0,
                row_count=row_count,
                error=None,
            ))
            continue

        executed_tasks += 1
        attempts_this_run = 0
        final_error: str | None = None
        task_succeeded = False
        task_row_count = 0

        for attempt_index in range(1, max_attempts + 1):
            attempts_this_run += 1
            job_store.mark_running(task)

            try:
                update_result = run_update(
                    symbol=task.symbol,
                    frequency=task.frequency,
                    start=task.start,
                    end=task.end,
                    source=task.source,
                    adjust=(
                        None
                        if task.adjust == "none"
                        else task.adjust
                    ),
                )
                task_row_count = _extract_row_count(update_result)
                job_store.mark_succeeded(
                    task,
                    row_count=task_row_count,
                )
                task_succeeded = True
                final_error = None
                break

            except Exception as exc:
                final_error = f"{type(exc).__name__}: {exc}"
                job_store.mark_failed(
                    task,
                    error=final_error,
                )
                if attempt_index < max_attempts:
                    delay = retry_backoff_seconds * attempt_index
                    if delay > 0:
                        sleep_function(delay)

        if task_succeeded:
            succeeded_tasks += 1
            fetched_rows += task_row_count
            results.append(MinuteBarTaskExecutionResult(
                task=task,
                status="succeeded",
                attempts_this_run=attempts_this_run,
                row_count=task_row_count,
                error=None,
            ))
        else:
            failed_tasks += 1
            results.append(MinuteBarTaskExecutionResult(
                task=task,
                status="failed",
                attempts_this_run=attempts_this_run,
                row_count=0,
                error=final_error,
            ))
            if not continue_on_error:
                raise RuntimeError(
                    f"Minute-bar backfill task failed: {task.task_id}; {final_error}"
                )

    return MinuteBarBackfillSummary(
        job_id=job_store.job_id,
        total_tasks=len(task_list),
        executed_tasks=executed_tasks,
        succeeded_tasks=succeeded_tasks,
        failed_tasks=failed_tasks,
        skipped_completed_tasks=skipped_completed_tasks,
        planned_tasks=planned_tasks,
        fetched_rows=fetched_rows,
        results=tuple(results),
    )
