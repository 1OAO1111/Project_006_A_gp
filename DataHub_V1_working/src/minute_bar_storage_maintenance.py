from __future__ import annotations

import os
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from src.minute_bar_storage_audit import (
    MinuteBarStorageAuditSummary,
    audit_minute_bar_storage,
)


@dataclass(frozen=True)
class MinuteBarMaintenanceAction:
    """单个存储维护动作。"""

    action: str
    path: Path
    reason: str
    executed: bool
    destination: Path | None = None


@dataclass(frozen=True)
class MinuteBarStorageMaintenanceResult:
    """分钟线存储维护结果。"""

    root: Path
    dry_run: bool
    stale_temp_files: int
    stale_lock_files: int
    corrupt_files: int
    planned_actions: int
    executed_actions: int
    actions: tuple[
        MinuteBarMaintenanceAction,
        ...
    ]


def _file_age_seconds(
    path: Path,
    *,
    now_timestamp: float,
) -> float:
    return max(
        0.0,
        now_timestamp
        - path.stat().st_mtime,
    )


def _discover_matching_files(
    root: Path,
    patterns: tuple[str, ...],
) -> tuple[Path, ...]:
    discovered: set[Path] = set()

    for pattern in patterns:
        for path in root.rglob(pattern):
            if path.is_file():
                discovered.add(path)

    return tuple(sorted(discovered))


def _build_quarantine_destination(
    *,
    root: Path,
    quarantine_root: Path,
    source_file: Path,
) -> Path:
    try:
        relative_path = (
            source_file.relative_to(root)
        )
    except ValueError:
        relative_path = Path(
            source_file.name
        )

    destination = (
        quarantine_root
        / relative_path
    )

    if destination.exists():
        destination = (
            destination.with_name(
                f"{destination.stem}."
                f"{uuid.uuid4().hex}"
                f"{destination.suffix}"
            )
        )

    return destination


def maintain_minute_bar_storage(
    root: str | Path,
    *,
    stale_after_seconds: float = 86400.0,
    dry_run: bool = True,
    remove_temp_files: bool = True,
    remove_lock_files: bool = True,
    quarantine_corrupt: bool = False,
    quarantine_root: str | Path | None = None,
    audit: MinuteBarStorageAuditSummary | None = None,
    now_timestamp: float | None = None,
) -> MinuteBarStorageMaintenanceResult:
    """
    安全维护分钟线存储。

    默认只预览，不真正修改文件。

    可执行：

    - 删除过期临时文件；
    - 删除过期孤儿锁文件；
    - 将损坏 Parquet 移入隔离区；
    - 永不直接删除 Parquet。
    """
    if stale_after_seconds < 0:
        raise ValueError(
            "stale_after_seconds cannot "
            "be negative"
        )

    root_path = Path(root)

    current_timestamp = (
        time.time()
        if now_timestamp is None
        else float(now_timestamp)
    )

    if audit is None:
        audit = audit_minute_bar_storage(
            root_path
        )

    if quarantine_root is None:
        quarantine_path = (
            root_path / "quarantine"
        )
    else:
        quarantine_path = Path(
            quarantine_root
        )

    actions: list[
        MinuteBarMaintenanceAction
    ] = []

    stale_temp_files = 0
    stale_lock_files = 0
    corrupt_files = 0

    temp_files = _discover_matching_files(
        root_path,
        (
            "*.tmp",
            ".*.tmp",
            "*.partial",
            ".*.partial",
        ),
    )

    if remove_temp_files:
        for path in temp_files:
            try:
                age = _file_age_seconds(
                    path,
                    now_timestamp=(
                        current_timestamp
                    ),
                )
            except FileNotFoundError:
                continue

            if age < stale_after_seconds:
                continue

            stale_temp_files += 1
            executed = False

            if not dry_run:
                try:
                    path.unlink()
                    executed = True
                except FileNotFoundError:
                    executed = False

            actions.append(
                MinuteBarMaintenanceAction(
                    action=(
                        "delete_temp_file"
                    ),
                    path=path,
                    reason=(
                        "temporary file age "
                        f"{age:.0f}s exceeds "
                        f"{stale_after_seconds:.0f}s"
                    ),
                    executed=executed,
                )
            )

    lock_files = _discover_matching_files(
        root_path,
        (
            "*.lock",
            ".*.lock",
        ),
    )

    if remove_lock_files:
        for path in lock_files:
            try:
                age = _file_age_seconds(
                    path,
                    now_timestamp=(
                        current_timestamp
                    ),
                )
            except FileNotFoundError:
                continue

            if age < stale_after_seconds:
                continue

            stale_lock_files += 1
            executed = False

            if not dry_run:
                try:
                    path.unlink()
                    executed = True
                except FileNotFoundError:
                    executed = False

            actions.append(
                MinuteBarMaintenanceAction(
                    action=(
                        "delete_stale_lock"
                    ),
                    path=path,
                    reason=(
                        "lock file age "
                        f"{age:.0f}s exceeds "
                        f"{stale_after_seconds:.0f}s"
                    ),
                    executed=executed,
                )
            )

    if quarantine_corrupt:
        for partition in audit.partitions:
            if partition.status != "corrupt":
                continue

            if partition.data_file is None:
                continue

            source_file = (
                partition.data_file
            )

            if not source_file.exists():
                continue

            corrupt_files += 1

            destination = (
                _build_quarantine_destination(
                    root=root_path,
                    quarantine_root=(
                        quarantine_path
                    ),
                    source_file=source_file,
                )
            )

            executed = False

            if not dry_run:
                destination.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                shutil.move(
                    str(source_file),
                    str(destination),
                )

                executed = True

            actions.append(
                MinuteBarMaintenanceAction(
                    action=(
                        "quarantine_corrupt_"
                        "parquet"
                    ),
                    path=source_file,
                    reason="|".join(
                        partition.issues
                    ),
                    executed=executed,
                    destination=destination,
                )
            )

    return MinuteBarStorageMaintenanceResult(
        root=root_path,
        dry_run=dry_run,
        stale_temp_files=(
            stale_temp_files
        ),
        stale_lock_files=(
            stale_lock_files
        ),
        corrupt_files=corrupt_files,
        planned_actions=len(actions),
        executed_actions=sum(
            action.executed
            for action in actions
        ),
        actions=tuple(actions),
    )
