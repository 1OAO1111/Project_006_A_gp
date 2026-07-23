from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import pandas as pd


DEFAULT_REQUIRED_COLUMNS = (
    "datetime",
    "open",
    "high",
    "low",
    "close",
    "volume",
)


@dataclass(frozen=True)
class MinuteBarPartitionAudit:
    """单个分钟线存储分区巡检结果。"""

    source: str
    adjust: str
    frequency: str
    symbol: str
    partition_dir: Path
    data_file: Path | None
    metadata_file: Path
    status: str
    row_count: int
    min_datetime: pd.Timestamp | None
    max_datetime: pd.Timestamp | None
    file_size_bytes: int
    issues: tuple[str, ...]

    @property
    def healthy(self) -> bool:
        return self.status == "healthy"

    @property
    def readable(self) -> bool:
        return self.status not in {
            "missing_data",
            "corrupt",
        }


@dataclass(frozen=True)
class MinuteBarStorageAuditSummary:
    """分钟线存储根目录巡检汇总。"""

    root: Path
    total_partitions: int
    healthy_partitions: int
    degraded_partitions: int
    corrupt_partitions: int
    missing_data_partitions: int
    total_rows: int
    total_size_bytes: int
    partitions: tuple[
        MinuteBarPartitionAudit,
        ...
    ]

    @property
    def passed(self) -> bool:
        return (
            self.corrupt_partitions == 0
            and self.missing_data_partitions == 0
        )


def _extract_partition_values(
    path: Path,
) -> dict[str, str]:
    values: dict[str, str] = {}

    for part in path.parts:
        for key in (
            "source",
            "adjust",
            "frequency",
            "symbol",
        ):
            prefix = f"{key}="

            if part.startswith(prefix):
                value = part[len(prefix):].strip()

                if value:
                    values[key] = value

    required = {
        "source",
        "adjust",
        "frequency",
        "symbol",
    }

    missing = required.difference(values)

    if missing:
        raise ValueError(
            "Invalid minute-bar partition path; "
            f"missing keys: {sorted(missing)}; "
            f"path={path}"
        )

    return values


def discover_minute_bar_partitions(
    root: str | Path,
) -> tuple[Path, ...]:
    """发现标准分钟线 symbol 分区。"""
    root_path = Path(root)

    if not root_path.exists():
        return ()

    partitions: set[Path] = set()

    for path in root_path.rglob("symbol=*"):
        if not path.is_dir():
            continue

        try:
            _extract_partition_values(path)
        except ValueError:
            continue

        partitions.add(path)

    return tuple(sorted(partitions))


def _resolve_data_file(
    partition_dir: Path,
    issues: list[str],
) -> Path | None:
    preferred = partition_dir / "bars.parquet"

    if preferred.exists():
        return preferred

    candidates = sorted(
        path
        for path in partition_dir.glob("*.parquet")
        if path.is_file()
        and ".tmp" not in path.name
    )

    if not candidates:
        return None

    if len(candidates) > 1:
        issues.append(
            "multiple_parquet_files:"
            + ",".join(
                path.name
                for path in candidates
            )
        )

    return candidates[0]


def _normalize_timestamp(
    value: object,
) -> pd.Timestamp | None:
    if value is None:
        return None

    timestamp = pd.Timestamp(value)

    if pd.isna(timestamp):
        return None

    return timestamp


def _timestamps_equal(
    left: object,
    right: object,
) -> bool:
    try:
        left_timestamp = (
            _normalize_timestamp(left)
        )
        right_timestamp = (
            _normalize_timestamp(right)
        )
    except Exception:
        return False

    return left_timestamp == right_timestamp


def _check_partition_column(
    frame: pd.DataFrame,
    *,
    column: str,
    expected: str,
    issues: list[str],
) -> None:
    if column not in frame.columns:
        return

    actual_values = {
        str(value).strip()
        for value in frame[column].dropna()
    }

    if not actual_values:
        return

    if actual_values != {expected}:
        issues.append(
            f"{column}_partition_mismatch:"
            f"expected={expected},"
            f"actual={sorted(actual_values)}"
        )


def _read_metadata(
    metadata_file: Path,
    issues: list[str],
) -> Mapping[str, object] | None:
    if not metadata_file.exists():
        return None

    try:
        payload = json.loads(
            metadata_file.read_text(
                encoding="utf-8"
            )
        )
    except Exception as exc:
        issues.append(
            "metadata_invalid:"
            f"{type(exc).__name__}:"
            f"{exc}"
        )
        return None

    if not isinstance(payload, Mapping):
        issues.append(
            "metadata_not_object"
        )
        return None

    return payload


def _check_metadata(
    metadata: Mapping[str, object] | None,
    *,
    source: str,
    adjust: str,
    frequency: str,
    symbol: str,
    row_count: int,
    min_datetime: pd.Timestamp | None,
    max_datetime: pd.Timestamp | None,
    issues: list[str],
) -> None:
    if metadata is None:
        return

    expected_values = {
        "source": source,
        "adjust": adjust,
        "frequency": frequency,
        "symbol": symbol,
    }

    for key, expected in (
        expected_values.items()
    ):
        if key not in metadata:
            continue

        actual = str(
            metadata[key]
        ).strip()

        if actual != expected:
            issues.append(
                f"metadata_{key}_mismatch:"
                f"expected={expected},"
                f"actual={actual}"
            )

    if "row_count" in metadata:
        try:
            metadata_row_count = int(
                metadata["row_count"]
            )
        except Exception:
            issues.append(
                "metadata_row_count_invalid"
            )
        else:
            if metadata_row_count != row_count:
                issues.append(
                    "metadata_row_count_mismatch:"
                    f"expected={row_count},"
                    f"actual={metadata_row_count}"
                )

    metadata_min = (
        metadata.get("min_datetime")
        if "min_datetime" in metadata
        else metadata.get("start")
    )

    metadata_max = (
        metadata.get("max_datetime")
        if "max_datetime" in metadata
        else metadata.get("end")
    )

    if (
        metadata_min is not None
        and not _timestamps_equal(
            metadata_min,
            min_datetime,
        )
    ):
        issues.append(
            "metadata_min_datetime_mismatch"
        )

    if (
        metadata_max is not None
        and not _timestamps_equal(
            metadata_max,
            max_datetime,
        )
    ):
        issues.append(
            "metadata_max_datetime_mismatch"
        )


def inspect_minute_bar_partition(
    partition_dir: str | Path,
    *,
    required_columns: Sequence[str] = (
        DEFAULT_REQUIRED_COLUMNS
    ),
    verify_parquet: bool = True,
) -> MinuteBarPartitionAudit:
    """检查单个分钟线 Parquet 分区。"""
    partition_path = Path(partition_dir)

    values = _extract_partition_values(
        partition_path
    )

    source = values["source"]
    adjust = values["adjust"]
    frequency = values["frequency"]
    symbol = values["symbol"]

    issues: list[str] = []

    data_file = _resolve_data_file(
        partition_path,
        issues,
    )

    metadata_file = (
        partition_path / "metadata.json"
    )

    if data_file is None:
        return MinuteBarPartitionAudit(
            source=source,
            adjust=adjust,
            frequency=frequency,
            symbol=symbol,
            partition_dir=partition_path,
            data_file=None,
            metadata_file=metadata_file,
            status="missing_data",
            row_count=0,
            min_datetime=None,
            max_datetime=None,
            file_size_bytes=0,
            issues=("parquet_file_missing",),
        )

    try:
        file_size_bytes = (
            data_file.stat().st_size
        )
    except OSError:
        file_size_bytes = 0

    if not verify_parquet:
        return MinuteBarPartitionAudit(
            source=source,
            adjust=adjust,
            frequency=frequency,
            symbol=symbol,
            partition_dir=partition_path,
            data_file=data_file,
            metadata_file=metadata_file,
            status=(
                "degraded"
                if issues
                else "healthy"
            ),
            row_count=0,
            min_datetime=None,
            max_datetime=None,
            file_size_bytes=file_size_bytes,
            issues=tuple(issues),
        )

    try:
        frame = pd.read_parquet(data_file)
    except Exception as exc:
        issues.append(
            "parquet_unreadable:"
            f"{type(exc).__name__}:"
            f"{exc}"
        )

        return MinuteBarPartitionAudit(
            source=source,
            adjust=adjust,
            frequency=frequency,
            symbol=symbol,
            partition_dir=partition_path,
            data_file=data_file,
            metadata_file=metadata_file,
            status="corrupt",
            row_count=0,
            min_datetime=None,
            max_datetime=None,
            file_size_bytes=file_size_bytes,
            issues=tuple(issues),
        )

    row_count = len(frame)

    if frame.empty:
        issues.append("empty_partition")

    missing_columns = [
        column
        for column in required_columns
        if column not in frame.columns
    ]

    if missing_columns:
        issues.append(
            "missing_columns:"
            + ",".join(missing_columns)
        )

    min_datetime: pd.Timestamp | None = None
    max_datetime: pd.Timestamp | None = None

    if "datetime" not in frame.columns:
        issues.append("datetime_column_missing")
    else:
        parsed_datetime = pd.to_datetime(
            frame["datetime"],
            errors="coerce",
        )

        invalid_count = int(
            parsed_datetime.isna().sum()
        )

        if invalid_count:
            issues.append(
                "datetime_invalid:"
                f"count={invalid_count}"
            )

        valid_datetime = (
            parsed_datetime.dropna()
        )

        if not valid_datetime.empty:
            min_datetime = pd.Timestamp(
                valid_datetime.min()
            )
            max_datetime = pd.Timestamp(
                valid_datetime.max()
            )

            if not valid_datetime.is_monotonic_increasing:
                issues.append(
                    "datetime_not_sorted"
                )

            duplicate_count = int(
                valid_datetime.duplicated(
                    keep=False
                ).sum()
            )

            if duplicate_count:
                issues.append(
                    "datetime_duplicates:"
                    f"count={duplicate_count}"
                )

    _check_partition_column(
        frame,
        column="symbol",
        expected=symbol,
        issues=issues,
    )

    _check_partition_column(
        frame,
        column="source",
        expected=source,
        issues=issues,
    )

    _check_partition_column(
        frame,
        column="frequency",
        expected=frequency,
        issues=issues,
    )

    _check_partition_column(
        frame,
        column="adjust",
        expected=adjust,
        issues=issues,
    )

    ohlc_columns = {
        "open",
        "high",
        "low",
        "close",
    }

    if ohlc_columns.issubset(
        frame.columns
    ):
        numeric_ohlc = frame[
            [
                "open",
                "high",
                "low",
                "close",
            ]
        ].apply(
            pd.to_numeric,
            errors="coerce",
        )

        invalid_ohlc = (
            (
                numeric_ohlc["high"]
                < numeric_ohlc[
                    [
                        "open",
                        "low",
                        "close",
                    ]
                ].max(axis=1)
            )
            |
            (
                numeric_ohlc["low"]
                > numeric_ohlc[
                    [
                        "open",
                        "high",
                        "close",
                    ]
                ].min(axis=1)
            )
        )

        invalid_ohlc_count = int(
            invalid_ohlc.fillna(
                False
            ).sum()
        )

        if invalid_ohlc_count:
            issues.append(
                "ohlc_invalid:"
                f"count={invalid_ohlc_count}"
            )

    if "volume" in frame.columns:
        volume = pd.to_numeric(
            frame["volume"],
            errors="coerce",
        )

        negative_volume_count = int(
            (volume < 0).fillna(
                False
            ).sum()
        )

        if negative_volume_count:
            issues.append(
                "negative_volume:"
                f"count={negative_volume_count}"
            )

    metadata = _read_metadata(
        metadata_file,
        issues,
    )

    _check_metadata(
        metadata,
        source=source,
        adjust=adjust,
        frequency=frequency,
        symbol=symbol,
        row_count=row_count,
        min_datetime=min_datetime,
        max_datetime=max_datetime,
        issues=issues,
    )

    status = (
        "healthy"
        if not issues
        else "degraded"
    )

    return MinuteBarPartitionAudit(
        source=source,
        adjust=adjust,
        frequency=frequency,
        symbol=symbol,
        partition_dir=partition_path,
        data_file=data_file,
        metadata_file=metadata_file,
        status=status,
        row_count=row_count,
        min_datetime=min_datetime,
        max_datetime=max_datetime,
        file_size_bytes=file_size_bytes,
        issues=tuple(issues),
    )


def audit_minute_bar_storage(
    root: str | Path,
    *,
    required_columns: Sequence[str] = (
        DEFAULT_REQUIRED_COLUMNS
    ),
    verify_parquet: bool = True,
) -> MinuteBarStorageAuditSummary:
    """巡检整个分钟线持久化目录。"""
    root_path = Path(root)

    partitions = tuple(
        inspect_minute_bar_partition(
            partition,
            required_columns=required_columns,
            verify_parquet=verify_parquet,
        )
        for partition in (
            discover_minute_bar_partitions(
                root_path
            )
        )
    )

    return MinuteBarStorageAuditSummary(
        root=root_path,
        total_partitions=len(partitions),
        healthy_partitions=sum(
            partition.status == "healthy"
            for partition in partitions
        ),
        degraded_partitions=sum(
            partition.status == "degraded"
            for partition in partitions
        ),
        corrupt_partitions=sum(
            partition.status == "corrupt"
            for partition in partitions
        ),
        missing_data_partitions=sum(
            partition.status
            == "missing_data"
            for partition in partitions
        ),
        total_rows=sum(
            partition.row_count
            for partition in partitions
        ),
        total_size_bytes=sum(
            partition.file_size_bytes
            for partition in partitions
        ),
        partitions=partitions,
    )


def export_minute_bar_storage_audit_csv(
    audit: MinuteBarStorageAuditSummary,
    output_file: str | Path,
) -> Path:
    """将存储巡检结果导出为 CSV。"""
    rows = []

    for partition in audit.partitions:
        rows.append(
            {
                "source": partition.source,
                "adjust": partition.adjust,
                "frequency": (
                    partition.frequency
                ),
                "symbol": partition.symbol,
                "partition_dir": str(
                    partition.partition_dir
                ),
                "data_file": (
                    str(partition.data_file)
                    if partition.data_file
                    else None
                ),
                "status": partition.status,
                "row_count": (
                    partition.row_count
                ),
                "min_datetime": (
                    partition.min_datetime
                    .isoformat()
                    if partition.min_datetime
                    is not None
                    else None
                ),
                "max_datetime": (
                    partition.max_datetime
                    .isoformat()
                    if partition.max_datetime
                    is not None
                    else None
                ),
                "file_size_bytes": (
                    partition.file_size_bytes
                ),
                "issues": "|".join(
                    partition.issues
                ),
            }
        )

    columns = [
        "source",
        "adjust",
        "frequency",
        "symbol",
        "partition_dir",
        "data_file",
        "status",
        "row_count",
        "min_datetime",
        "max_datetime",
        "file_size_bytes",
        "issues",
    ]

    frame = pd.DataFrame(
        rows,
        columns=columns,
    )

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

    frame.to_csv(
        temporary_file,
        index=False,
        encoding="utf-8-sig",
    )

    os.replace(
        temporary_file,
        destination,
    )

    return destination
