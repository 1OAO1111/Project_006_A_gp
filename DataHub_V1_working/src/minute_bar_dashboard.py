from __future__ import annotations

import uuid
from pathlib import Path
from typing import Iterable

import pandas as pd

from src.minute_bar_job_admin import (
    list_minute_bar_jobs,
    summarize_minute_bar_job,
)
from src.minute_bar_job_store import MinuteBarJobStore


class JobFilter:
    """Minute-bar backfill job filter criteria."""

    def __init__(
        self,
        statuses=None,
        symbols=None,
        min_succeeded=None,
        max_failed=None,
        since_utc=None,
        until_utc=None,
    ):
        self.statuses = frozenset(statuses) if statuses else None
        self.symbols = frozenset(symbols) if symbols else None
        self.min_succeeded = min_succeeded
        self.max_failed = max_failed
        self.since_utc = since_utc
        self.until_utc = until_utc

    def matches(self, overview) -> bool:
        if self.statuses:
            for status in self.statuses:
                if status == "failed" and overview.failed_tasks > 0:
                    return True
                elif status == "pending" and overview.pending_tasks > 0:
                    return True
                elif status == "running" and overview.running_tasks > 0:
                    return True
                elif status == "succeeded" and overview.succeeded_tasks > 0:
                    return True
            # If none of the requested statuses matched, reject
            return False

        if self.min_succeeded is not None:
            if overview.succeeded_tasks < self.min_succeeded:
                return False

        if self.max_failed is not None:
            if overview.failed_tasks > self.max_failed:
                return False

        if self.since_utc:
            since_ts = pd.Timestamp(self.since_utc)
            if since_ts.tzinfo is None:
                since_ts = since_ts.tz_localize("UTC")
            updated = pd.Timestamp(overview.updated_at_utc or "")
            if updated.tzinfo is None:
                updated = updated.tz_localize("UTC")
            if updated < since_ts:
                return False

        if self.until_utc:
            until_ts = pd.Timestamp(self.until_utc)
            if until_ts.tzinfo is None:
                until_ts = until_ts.tz_localize("UTC")
            updated = pd.Timestamp(overview.updated_at_utc or "")
            if updated.tzinfo is None:
                updated = updated.tz_localize("UTC")
            if updated > until_ts:
                return False

        return True


def _build_job_table(jobs) -> pd.DataFrame:
    rows = []
    for job in jobs:
        rows.append({
            "job_id": job.job_id,
            "total_tasks": job.total_tasks,
            "pending_tasks": job.pending_tasks,
            "running_tasks": job.running_tasks,
            "succeeded_tasks": job.succeeded_tasks,
            "failed_tasks": job.failed_tasks,
            "skipped_tasks": job.skipped_tasks,
            "completed_tasks": job.completed_tasks,
            "is_finished": job.is_finished,
            "passed": job.passed,
            "completion_ratio": round(job.completion_ratio, 4),
            "created_at_utc": job.created_at_utc,
            "updated_at_utc": job.updated_at_utc,
            "state_file": str(job.state_file),
        })
    if not rows:
        return pd.DataFrame(columns=[
            "job_id", "total_tasks", "pending_tasks",
            "running_tasks", "succeeded_tasks", "failed_tasks",
            "skipped_tasks", "completed_tasks", "is_finished",
            "passed", "completion_ratio", "created_at_utc",
            "updated_at_utc", "state_file",
        ])
    return pd.DataFrame(rows)


class MinuteBarJobDashboard:
    """
    Dashboard for querying, filtering, and exporting
    minute-bar backfill job summaries.
    """

    def __init__(self, root):
        self.root = Path(root)

    def list_jobs(self, *, strict=True):
        """List all jobs sorted by update time descending."""
        return list_minute_bar_jobs(self.root, strict=strict)

    def filter_jobs(
        self,
        *,
        statuses=None,
        symbols=None,
        min_succeeded=None,
        max_failed=None,
        since_utc=None,
        until_utc=None,
        strict=True,
    ):
        """Filter jobs and return a DataFrame."""
        job_filter = JobFilter(
            statuses=statuses,
            symbols=symbols,
            min_succeeded=min_succeeded,
            max_failed=max_failed,
            since_utc=since_utc,
            until_utc=until_utc,
        )

        jobs = self.list_jobs(strict=strict)
        matched = [job for job in jobs if job_filter.matches(job)]
        return _build_job_table(matched)

    def summary_table(self, job_ids=None, strict=True):
        """Get summary table for specified jobs or all jobs."""
        if job_ids is not None:
            jobs = []
            for job_id in job_ids:
                store = MinuteBarJobStore(self.root, job_id)
                try:
                    overview = summarize_minute_bar_job(store)
                    jobs.append(overview)
                except Exception:
                    if strict:
                        raise
        else:
            jobs = self.list_jobs(strict=strict)

        return _build_job_table(jobs)

    def export_csv(
        self,
        output_file,
        *,
        job_ids=None,
        filter_statuses=None,
    ):
        """Export job summary CSV."""
        df = self.summary_table(job_ids=job_ids)

        if filter_statuses:
            statuses_set = set(filter_statuses)
            if "failed" in statuses_set:
                df = df[df["failed_tasks"] > 0]
            if "succeeded" in statuses_set:
                df = df[df["succeeded_tasks"] > 0]
            if "pending" in statuses_set:
                df = df[df["pending_tasks"] > 0]
            if "running" in statuses_set:
                df = df[df["running_tasks"] > 0]

        destination = Path(output_file)
        destination.parent.mkdir(parents=True, exist_ok=True)

        tmp_name = f"._{destination.name}.{uuid.uuid4().hex}.tmp"
        tmp_file = destination.with_name(tmp_name)
        df.to_csv(str(tmp_file), index=False, encoding="utf-8-sig")
        tmp_file.replace(destination)

        return destination

    def print_summary(self, job_ids=None):
        """Print job summary to console."""
        df = self.summary_table(job_ids=job_ids)
        if df.empty:
            print("No jobs found.")
            return
        print(df.to_string(index=False))
