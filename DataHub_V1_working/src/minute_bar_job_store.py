from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Iterator

import pandas as pd

from src.minute_bar_backfill_plan import (
    MinuteBarBackfillTask,
)


_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")

VALID_TASK_STATUSES = frozenset({
    "pending", "running", "succeeded", "failed", "skipped",
})


class MinuteBarJobStore:
    """
    Persistent job state storage for minute bar backfill.

    Each job saved as a JSON file:
        minute_bar_jobs/<job_id>.json

    Supports:
    - Atomic writes
    - Lock file
    - Resume from checkpoint (skip succeeded tasks)
    - Failure reason recording
    - Cumulative attempt count tracking
    """

    def __init__(
        self,
        root: str | Path,
        job_id: str,
        *,
        lock_timeout: float = 10.0,
        lock_poll_interval: float = 0.05,
    ) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.job_id = self._safe_name(job_id)
        self.lock_timeout = float(lock_timeout)
        self.lock_poll_interval = float(lock_poll_interval)

    @staticmethod
    def _safe_name(value: object) -> str:
        normalized = _SAFE_NAME.sub("_", str(value).strip())
        if not normalized:
            raise ValueError("job_id cannot be empty")
        return normalized

    @property
    def state_file(self) -> Path:
        return self.root / f"{self.job_id}.json"

    @property
    def lock_file(self) -> Path:
        return self.root / f".{self.job_id}.lock"

    @staticmethod
    def _utc_now() -> str:
        return pd.Timestamp.now(tz="UTC").isoformat()

    def _empty_state(self) -> dict[str, object]:
        now = self._utc_now()
        return {
            "version": 1,
            "job_id": self.job_id,
            "created_at_utc": now,
            "updated_at_utc": now,
            "tasks": {},
        }

    @contextmanager
    def _lock(self) -> Iterator[None]:
        deadline = time.monotonic() + self.lock_timeout
        fd: int | None = None
        while fd is None:
            try:
                fd = os.open(
                    self.lock_file,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
                os.write(fd, f"pid={os.getpid()}\n".encode("utf-8"))
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Timed out waiting for job-state lock: {self.lock_file}"
                    )
                time.sleep(self.lock_poll_interval)
        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)
            try:
                self.lock_file.unlink()
            except FileNotFoundError:
                pass

    def _load_unlocked(self) -> dict[str, object]:
        if not self.state_file.exists():
            return self._empty_state()
        content = self.state_file.read_text(encoding="utf-8")
        if not content.strip():
            return self._empty_state()
        state = json.loads(content)
        if state.get("job_id") != self.job_id:
            raise ValueError(
                "Job state file contains a different job_id"
            )
        if not isinstance(state.get("tasks"), dict):
            raise ValueError(
                "Invalid job-state tasks field"
            )
        return state

    def _save_unlocked(self, state: dict[str, object]) -> None:
        state["updated_at_utc"] = self._utc_now()
        temporary_file = self.state_file.with_name(
            f".{self.state_file.name}.{uuid.uuid4().hex}.tmp"
        )
        temporary_file.write_text(
            json.dumps(
                state,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        os.replace(temporary_file, self.state_file)

    def load(self) -> dict[str, object]:
        """Get a copy of the current job state."""
        return deepcopy(self._load_unlocked())

    def get_task_record(self, task_id: str) -> dict[str, object] | None:
        state = self._load_unlocked()
        record = state["tasks"].get(task_id)
        if record is None:
            return None
        return deepcopy(record)

    def get_task_status(self, task_id: str) -> str | None:
        record = self.get_task_record(task_id)
        if record is None:
            return None
        return str(record.get("status"))

    def _ensure_task_record(
        self,
        state: dict[str, object],
        task: MinuteBarBackfillTask,
    ) -> dict[str, object]:
        tasks = state["tasks"]
        record = tasks.get(task.task_id)
        if record is None:
            record = {
                "task": task.to_dict(),
                "status": "pending",
                "attempts": 0,
                "row_count": 0,
                "error": None,
                "started_at_utc": None,
                "finished_at_utc": None,
            }
            tasks[task.task_id] = record
        return record

    def register_tasks(
        self,
        tasks: tuple[MinuteBarBackfillTask, ...],
    ) -> None:
        with self._lock():
            state = self._load_unlocked()
            for task in tasks:
                self._ensure_task_record(state, task)
            self._save_unlocked(state)

    def mark_running(
        self,
        task: MinuteBarBackfillTask,
    ) -> dict[str, object]:
        with self._lock():
            state = self._load_unlocked()
            record = self._ensure_task_record(state, task)
            record["status"] = "running"
            record["attempts"] = int(record.get("attempts", 0)) + 1
            record["error"] = None
            record["started_at_utc"] = self._utc_now()
            record["finished_at_utc"] = None
            self._save_unlocked(state)
            return deepcopy(record)

    def mark_succeeded(
        self,
        task: MinuteBarBackfillTask,
        *,
        row_count: int,
    ) -> dict[str, object]:
        with self._lock():
            state = self._load_unlocked()
            record = self._ensure_task_record(state, task)
            record["status"] = "succeeded"
            record["row_count"] = int(row_count)
            record["error"] = None
            record["finished_at_utc"] = self._utc_now()
            self._save_unlocked(state)
            return deepcopy(record)

    def mark_failed(
        self,
        task: MinuteBarBackfillTask,
        *,
        error: str,
    ) -> dict[str, object]:
        with self._lock():
            state = self._load_unlocked()
            record = self._ensure_task_record(state, task)
            record["status"] = "failed"
            record["error"] = str(error)
            record["finished_at_utc"] = self._utc_now()
            self._save_unlocked(state)
            return deepcopy(record)

    def mark_skipped(
        self,
        task: MinuteBarBackfillTask,
        *,
        reason: str,
    ) -> dict[str, object]:
        with self._lock():
            state = self._load_unlocked()
            record = self._ensure_task_record(state, task)
            record["status"] = "skipped"
            record["error"] = str(reason)
            record["finished_at_utc"] = self._utc_now()
            self._save_unlocked(state)
            return deepcopy(record)

    def reset_task(
        self,
        task: MinuteBarBackfillTask,
    ) -> None:
        with self._lock():
            state = self._load_unlocked()
            record = self._ensure_task_record(state, task)
            record["status"] = "pending"
            record["row_count"] = 0
            record["error"] = None
            record["started_at_utc"] = None
            record["finished_at_utc"] = None
            self._save_unlocked(state)
