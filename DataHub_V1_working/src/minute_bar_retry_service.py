from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from src.minute_bar_backfill_service import (
    MinuteBarBackfillSummary,
    execute_minute_bar_backfill,
)
from src.minute_bar_job_admin import (
    normalize_job_statuses,
    recover_stale_running_tasks,
    select_minute_bar_job_tasks,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)


RunUpdate = Callable[..., object]


@dataclass(frozen=True)
class MinuteBarRetryResult:
    """Result of retrying a minute bar backfill job."""

    job_id: str
    selected_tasks: int
    recovered_stale_tasks: int
    retry_statuses: tuple[str, ...]
    summary: MinuteBarBackfillSummary

    @property
    def passed(self) -> bool:
        return self.summary.passed


def retry_minute_bar_job(
    *,
    job_store: MinuteBarJobStore,
    run_update: RunUpdate,
    retry_statuses: Iterable[str] = ("failed",),
    max_attempts: int = 3,
    retry_backoff_seconds: float = 0.0,
    continue_on_error: bool = True,
    recover_stale_running: bool = True,
    stale_after_seconds: float = 3600.0,
    dry_run: bool = False,
) -> MinuteBarRetryResult:
    """
    Targeted retry for minute bar backfill jobs.

    Default behavior:
    - Recover running tasks stuck > 1 hour
    - Only select failed tasks by default
    - Succeeded tasks are NOT re-executed
    - Preserves historical attempt counts
    - dry_run shows plan without modifying state
    """
    normalized_statuses = normalize_job_statuses(retry_statuses)
    if not normalized_statuses:
        raise ValueError("retry_statuses cannot be empty")

    recovered_tasks = ()
    if recover_stale_running and not dry_run:
        recovered_tasks = recover_stale_running_tasks(
            job_store, stale_after_seconds=stale_after_seconds
        )

    selected_tasks = select_minute_bar_job_tasks(
        job_store, statuses=normalized_statuses
    )

    if not dry_run:
        for task in selected_tasks:
            status = job_store.get_task_status(task.task_id)
            if status != "pending":
                job_store.reset_task(task)

    force = "succeeded" in normalized_statuses

    summary = execute_minute_bar_backfill(
        tasks=selected_tasks,
        job_store=job_store,
        run_update=run_update,
        max_attempts=max_attempts,
        retry_backoff_seconds=retry_backoff_seconds,
        continue_on_error=continue_on_error,
        force=force,
        dry_run=dry_run,
    )

    return MinuteBarRetryResult(
        job_id=job_store.job_id,
        selected_tasks=len(selected_tasks),
        recovered_stale_tasks=len(recovered_tasks),
        retry_statuses=tuple(sorted(normalized_statuses)),
        summary=summary,
    )
