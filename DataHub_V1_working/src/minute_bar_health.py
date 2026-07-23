from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

import pandas as pd

from src.minute_bar_job_reconcile import (
    MinuteBarJobReconcileResult,
    reconcile_minute_bar_job,
)
from src.minute_bar_job_store import MinuteBarJobStore
from src.minute_bar_storage_audit import (
    MinuteBarStorageAuditSummary,
    audit_minute_bar_storage,
)
from src.minute_bar_storage_maintenance import (
    MinuteBarStorageMaintenanceResult,
    maintain_minute_bar_storage,
)


FAILURE_SEVERITIES = {
    "error",
    "critical",
}


@dataclass(frozen=True)
class MinuteBarHealthPolicy:
    """
    分钟线统一健康检查判定策略。

    默认策略：
    - 损坏 Parquet 分区导致失败；
    - 缺失 Parquet 文件的分区导致失败；
    - degraded 分区仅产生 warning；
    - 作业 warning 默认不导致失败；
    - 待执行维护动作默认不导致失败；
    - 默认允许空存储，便于新部署环境运行。
    """

    max_corrupt_partitions: int = 0
    max_missing_data_partitions: int = 0

    fail_on_degraded_partitions: bool = False
    fail_on_job_warnings: bool = False
    fail_on_maintenance_actions: bool = False

    require_at_least_one_partition: bool = False

    def __post_init__(self) -> None:
        if self.max_corrupt_partitions < 0:
            raise ValueError(
                "max_corrupt_partitions cannot be negative"
            )

        if self.max_missing_data_partitions < 0:
            raise ValueError(
                "max_missing_data_partitions cannot be negative"
            )


@dataclass(frozen=True)
class MinuteBarHealthFinding:
    """统一健康检查产生的单条发现。"""

    component: str
    severity: str
    code: str
    message: str
    job_id: str | None = None
    path: Path | None = None

    @property
    def failed(self) -> bool:
        return self.severity in FAILURE_SEVERITIES


@dataclass(frozen=True)
class MinuteBarJobHealth:
    """单个分钟线回填作业的对账健康摘要。"""

    job_id: str
    total_tasks: int
    checked_tasks: int
    matched_tasks: int
    mismatch_count: int
    error_mismatches: int
    warning_mismatches: int
    repaired_statuses: int

    @property
    def passed(self) -> bool:
        return self.error_mismatches == 0


@dataclass(frozen=True)
class MinuteBarHealthReport:
    """分钟线统一健康检查报告。"""

    generated_at_utc: datetime
    storage_root: Path
    checked_job_ids: tuple[str, ...]
    policy: MinuteBarHealthPolicy
    storage: MinuteBarStorageAuditSummary
    jobs: tuple[MinuteBarJobHealth, ...]
    maintenance: MinuteBarStorageMaintenanceResult | None
    findings: tuple[MinuteBarHealthFinding, ...]

    @property
    def passed(self) -> bool:
        return not any(
            finding.failed
            for finding in self.findings
        )

    @property
    def status(self) -> str:
        if not self.passed:
            return "failed"

        if any(
            finding.severity == "warning"
            for finding in self.findings
        ):
            return "warning"

        return "healthy"

    @property
    def error_count(self) -> int:
        return sum(
            finding.severity in FAILURE_SEVERITIES
            for finding in self.findings
        )

    @property
    def warning_count(self) -> int:
        return sum(
            finding.severity == "warning"
            for finding in self.findings
        )

    @property
    def total_job_tasks(self) -> int:
        return sum(
            job.total_tasks
            for job in self.jobs
        )

    @property
    def total_job_mismatches(self) -> int:
        return sum(
            job.mismatch_count
            for job in self.jobs
        )

    def to_dict(self) -> dict[str, object]:
        payload = _to_json_safe(self)

        if not isinstance(payload, dict):
            raise TypeError(
                "Health report serialization "
                "did not produce an object"
            )

        payload["status"] = self.status
        payload["passed"] = self.passed
        payload["error_count"] = self.error_count
        payload["warning_count"] = self.warning_count
        payload["total_job_tasks"] = (
            self.total_job_tasks
        )
        payload["total_job_mismatches"] = (
            self.total_job_mismatches
        )

        return payload


def _to_json_safe(value: object) -> object:
    """将报告对象转换为可安全写入 JSON 的结构。"""
    if is_dataclass(value):
        return {
            field.name: _to_json_safe(
                getattr(value, field.name)
            )
            for field in fields(value)
        }

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, pd.Timestamp):
        return value.isoformat()

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, Mapping):
        return {
            str(key): _to_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (tuple, list, set)):
        return [
            _to_json_safe(item)
            for item in value
        ]

    if value is pd.NA:
        return None

    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    return value


def _append_finding(
    findings: list[MinuteBarHealthFinding],
    *,
    component: str,
    severity: str,
    code: str,
    message: str,
    job_id: str | None = None,
    path: Path | None = None,
) -> None:
    if severity not in {
        "info",
        "warning",
        "error",
        "critical",
    }:
        raise ValueError(
            f"Unsupported severity: {severity}"
        )

    findings.append(
        MinuteBarHealthFinding(
            component=component,
            severity=severity,
            code=code,
            message=message,
            job_id=job_id,
            path=path,
        )
    )


def _storage_findings(
    *,
    audit: MinuteBarStorageAuditSummary,
    policy: MinuteBarHealthPolicy,
) -> list[MinuteBarHealthFinding]:
    findings: list[MinuteBarHealthFinding] = []

    if (
        policy.require_at_least_one_partition
        and audit.total_partitions == 0
    ):
        _append_finding(
            findings,
            component="storage",
            severity="error",
            code="storage_empty",
            message=(
                "No minute-bar storage partitions "
                "were discovered."
            ),
            path=audit.root,
        )

    if (
        audit.corrupt_partitions
        > policy.max_corrupt_partitions
    ):
        _append_finding(
            findings,
            component="storage",
            severity="critical",
            code="corrupt_partitions_exceeded",
            message=(
                "Corrupt minute-bar partitions "
                f"exceeded policy threshold: "
                f"actual={audit.corrupt_partitions}, "
                f"allowed="
                f"{policy.max_corrupt_partitions}."
            ),
            path=audit.root,
        )

    if (
        audit.missing_data_partitions
        > policy.max_missing_data_partitions
    ):
        _append_finding(
            findings,
            component="storage",
            severity="error",
            code="missing_data_partitions_exceeded",
            message=(
                "Partitions with missing Parquet "
                "files exceeded policy threshold: "
                f"actual="
                f"{audit.missing_data_partitions}, "
                f"allowed="
                f"{policy.max_missing_data_partitions}."
            ),
            path=audit.root,
        )

    if audit.degraded_partitions:
        severity = (
            "error"
            if policy.fail_on_degraded_partitions
            else "warning"
        )

        _append_finding(
            findings,
            component="storage",
            severity=severity,
            code="degraded_partitions_found",
            message=(
                "Degraded minute-bar partitions "
                f"were found: "
                f"{audit.degraded_partitions}."
            ),
            path=audit.root,
        )

    return findings


def _job_health_from_reconcile(
    result: MinuteBarJobReconcileResult,
) -> MinuteBarJobHealth:
    error_mismatches = sum(
        mismatch.severity
        in FAILURE_SEVERITIES
        for mismatch in result.mismatches
    )

    warning_mismatches = sum(
        mismatch.severity == "warning"
        for mismatch in result.mismatches
    )

    return MinuteBarJobHealth(
        job_id=result.job_id,
        total_tasks=result.total_tasks,
        checked_tasks=result.checked_tasks,
        matched_tasks=result.matched_tasks,
        mismatch_count=result.mismatch_count,
        error_mismatches=error_mismatches,
        warning_mismatches=warning_mismatches,
        repaired_statuses=result.repaired_statuses,
    )


def _job_findings(
    *,
    result: MinuteBarJobReconcileResult,
    policy: MinuteBarHealthPolicy,
) -> list[MinuteBarHealthFinding]:
    findings: list[MinuteBarHealthFinding] = []

    for mismatch in result.mismatches:
        severity = mismatch.severity

        if (
            severity == "warning"
            and policy.fail_on_job_warnings
        ):
            severity = "error"

        message = (
            f"Task {mismatch.task_id} "
            f"({mismatch.symbol}) has mismatch: "
            f"{mismatch.issue}."
        )

        if mismatch.details:
            message += (
                f" Details: {mismatch.details}"
            )

        _append_finding(
            findings,
            component="job_reconcile",
            severity=severity,
            code=mismatch.issue,
            message=message,
            job_id=result.job_id,
            path=mismatch.partition_dir,
        )

    return findings


def _maintenance_findings(
    *,
    maintenance: MinuteBarStorageMaintenanceResult,
    policy: MinuteBarHealthPolicy,
) -> list[MinuteBarHealthFinding]:
    findings: list[MinuteBarHealthFinding] = []

    if maintenance.planned_actions == 0:
        return findings

    severity = (
        "error"
        if policy.fail_on_maintenance_actions
        else "warning"
    )

    _append_finding(
        findings,
        component="maintenance",
        severity=severity,
        code="maintenance_actions_pending",
        message=(
            "Minute-bar storage maintenance "
            "actions are pending: "
            f"total={maintenance.planned_actions}, "
            f"stale_temp_files="
            f"{maintenance.stale_temp_files}, "
            f"stale_lock_files="
            f"{maintenance.stale_lock_files}, "
            f"corrupt_files="
            f"{maintenance.corrupt_files}."
        ),
        path=maintenance.root,
    )

    return findings


def run_minute_bar_health_check(
    *,
    storage_root: str | Path,
    job_ids: Iterable[str] = (),
    job_store_factory: (
        Callable[[str], MinuteBarJobStore] | None
    ) = None,
    policy: MinuteBarHealthPolicy | None = None,
    repair_job_status: bool = False,
    include_maintenance_preview: bool = True,
    stale_after_seconds: float = 86400.0,
    verify_parquet: bool = True,
    required_columns: Sequence[str] = (
        "datetime",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ),
) -> MinuteBarHealthReport:
    """
    执行分钟线统一健康检查。

    默认行为：

    - 完整读取并检查 Parquet；
    - 对指定作业进行任务—分区对账；
    - 预览过期临时文件和孤儿锁；
    - 不修复作业状态；
    - 不删除或移动任何文件。
    """
    root_path = Path(storage_root)
    effective_policy = (
        policy
        if policy is not None
        else MinuteBarHealthPolicy()
    )

    normalized_job_ids = tuple(
        dict.fromkeys(
            str(job_id).strip()
            for job_id in job_ids
            if str(job_id).strip()
        )
    )

    if (
        normalized_job_ids
        and job_store_factory is None
    ):
        raise ValueError(
            "job_store_factory is required "
            "when job_ids are provided"
        )

    storage_audit = (
        audit_minute_bar_storage(
            root_path,
            required_columns=required_columns,
            verify_parquet=verify_parquet,
        )
    )

    findings = _storage_findings(
        audit=storage_audit,
        policy=effective_policy,
    )

    job_health_results: list[
        MinuteBarJobHealth
    ] = []

    for job_id in normalized_job_ids:
        assert job_store_factory is not None

        try:
            store = job_store_factory(job_id)
        except Exception as exc:
            _append_finding(
                findings,
                component="job_reconcile",
                severity="error",
                code="job_store_open_failed",
                message=(
                    f"Unable to open minute-bar "
                    f"job {job_id}: "
                    f"{type(exc).__name__}: {exc}"
                ),
                job_id=job_id,
            )
            continue

        state_file = getattr(
            store,
            "state_file",
            None,
        )

        if (
            state_file is not None
            and not Path(state_file).exists()
        ):
            _append_finding(
                findings,
                component="job_reconcile",
                severity="error",
                code="job_state_missing",
                message=(
                    "Minute-bar job state file "
                    f"does not exist: {job_id}."
                ),
                job_id=job_id,
                path=Path(state_file),
            )
            continue

        try:
            reconcile_result = (
                reconcile_minute_bar_job(
                    job_store=store,
                    storage_root=root_path,
                    repair_job_status=(
                        repair_job_status
                    ),
                )
            )
        except Exception as exc:
            _append_finding(
                findings,
                component="job_reconcile",
                severity="error",
                code="job_reconcile_failed",
                message=(
                    f"Minute-bar job reconciliation "
                    f"failed for {job_id}: "
                    f"{type(exc).__name__}: {exc}"
                ),
                job_id=job_id,
            )
            continue

        job_health_results.append(
            _job_health_from_reconcile(
                reconcile_result
            )
        )

        findings.extend(
            _job_findings(
                result=reconcile_result,
                policy=effective_policy,
            )
        )

    maintenance_result: (
        MinuteBarStorageMaintenanceResult | None
    ) = None

    if include_maintenance_preview:
        maintenance_result = (
            maintain_minute_bar_storage(
                root_path,
                stale_after_seconds=(
                    stale_after_seconds
                ),
                dry_run=True,
                remove_temp_files=True,
                remove_lock_files=True,
                quarantine_corrupt=False,
                audit=storage_audit,
            )
        )

        findings.extend(
            _maintenance_findings(
                maintenance=maintenance_result,
                policy=effective_policy,
            )
        )

    return MinuteBarHealthReport(
        generated_at_utc=datetime.now(
            timezone.utc
        ),
        storage_root=root_path,
        checked_job_ids=normalized_job_ids,
        policy=effective_policy,
        storage=storage_audit,
        jobs=tuple(job_health_results),
        maintenance=maintenance_result,
        findings=tuple(findings),
    )


def export_minute_bar_health_report_json(
    report: MinuteBarHealthReport,
    output_file: str | Path,
) -> Path:
    """以原子替换方式导出 JSON 健康报告。"""
    destination = Path(output_file)

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_file = (
        destination.with_name(
            f".{destination.name}."
            f"{uuid.uuid4().hex}.tmp"
        )
    )

    temporary_file.write_text(
        json.dumps(
            report.to_dict(),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    os.replace(
        temporary_file,
        destination,
    )

    return destination


def format_minute_bar_health_report(
    report: MinuteBarHealthReport,
) -> str:
    """生成适合终端、日志和 CI 输出的文本摘要。"""
    lines = [
        "Minute-Bar Health Report",
        "=" * 60,
        (
            "Generated at: "
            f"{report.generated_at_utc.isoformat()}"
        ),
        f"Status: {report.status}",
        f"Passed: {report.passed}",
        f"Storage root: {report.storage_root}",
        "",
        "Storage",
        "-" * 60,
        (
            "Partitions: "
            f"{report.storage.total_partitions}"
        ),
        (
            "Healthy: "
            f"{report.storage.healthy_partitions}"
        ),
        (
            "Degraded: "
            f"{report.storage.degraded_partitions}"
        ),
        (
            "Corrupt: "
            f"{report.storage.corrupt_partitions}"
        ),
        (
            "Missing data: "
            f"{report.storage.missing_data_partitions}"
        ),
        (
            "Rows: "
            f"{report.storage.total_rows}"
        ),
        (
            "Size bytes: "
            f"{report.storage.total_size_bytes}"
        ),
        "",
        "Jobs",
        "-" * 60,
        (
            "Checked jobs: "
            f"{len(report.checked_job_ids)}"
        ),
        (
            "Loaded job reports: "
            f"{len(report.jobs)}"
        ),
        (
            "Tasks: "
            f"{report.total_job_tasks}"
        ),
        (
            "Mismatches: "
            f"{report.total_job_mismatches}"
        ),
    ]

    if report.maintenance is not None:
        lines.extend(
            [
                "",
                "Maintenance Preview",
                "-" * 60,
                (
                    "Planned actions: "
                    f"{report.maintenance.planned_actions}"
                ),
                (
                    "Stale temp files: "
                    f"{report.maintenance.stale_temp_files}"
                ),
                (
                    "Stale lock files: "
                    f"{report.maintenance.stale_lock_files}"
                ),
            ]
        )

    lines.extend(
        [
            "",
            "Findings",
            "-" * 60,
            f"Errors: {report.error_count}",
            f"Warnings: {report.warning_count}",
        ]
    )

    if not report.findings:
        lines.append("No findings.")
    else:
        for finding in report.findings:
            location_parts = []

            if finding.job_id:
                location_parts.append(
                    f"job={finding.job_id}"
                )

            if finding.path:
                location_parts.append(
                    f"path={finding.path}"
                )

            location = (
                " ["
                + ", ".join(location_parts)
                + "]"
                if location_parts
                else ""
            )

            lines.append(
                f"- {finding.severity.upper()} "
                f"{finding.component}/"
                f"{finding.code}{location}: "
                f"{finding.message}"
            )

    return "\n".join(lines)
