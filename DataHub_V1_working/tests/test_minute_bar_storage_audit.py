import json

import pandas as pd

from src.minute_bar_storage_audit import (
    audit_minute_bar_storage,
    inspect_minute_bar_partition,
)


def make_partition(
    root,
    *,
    source="akshare",
    adjust="none",
    frequency="5m",
    symbol="000001.SZ",
):
    partition = (
        root
        / f"source={source}"
        / f"adjust={adjust}"
        / f"frequency={frequency}"
        / f"symbol={symbol}"
    )

    partition.mkdir(
        parents=True,
        exist_ok=True,
    )

    return partition


def make_frame(
    symbol="000001.SZ",
):
    return pd.DataFrame(
        [
            {
                "datetime":
                    "2026-07-17 09:35:00",
                "symbol": symbol,
                "open": 10.0,
                "high": 10.5,
                "low": 9.8,
                "close": 10.2,
                "volume": 100,
            },
            {
                "datetime":
                    "2026-07-17 09:40:00",
                "symbol": symbol,
                "open": 10.2,
                "high": 10.8,
                "low": 10.1,
                "close": 10.6,
                "volume": 120,
            },
        ]
    )


def test_healthy_partition(tmp_path):
    partition = make_partition(
        tmp_path
    )

    frame = make_frame()

    frame.to_parquet(
        partition / "bars.parquet",
        index=False,
    )

    audit = (
        inspect_minute_bar_partition(
            partition
        )
    )

    assert audit.status == "healthy"
    assert audit.healthy is True
    assert audit.row_count == 2
    assert audit.issues == ()


def test_degraded_partition_detects_quality_issues(
    tmp_path,
):
    partition = make_partition(
        tmp_path
    )

    frame = make_frame()

    frame.loc[1, "datetime"] = (
        frame.loc[0, "datetime"]
    )
    frame.loc[1, "volume"] = -1

    frame.to_parquet(
        partition / "bars.parquet",
        index=False,
    )

    audit = (
        inspect_minute_bar_partition(
            partition
        )
    )

    assert audit.status == "degraded"

    assert any(
        issue.startswith(
            "datetime_duplicates"
        )
        for issue in audit.issues
    )

    assert any(
        issue.startswith(
            "negative_volume"
        )
        for issue in audit.issues
    )


def test_missing_partition_data_file(
    tmp_path,
):
    partition = make_partition(
        tmp_path
    )

    audit = (
        inspect_minute_bar_partition(
            partition
        )
    )

    assert audit.status == "missing_data"
    assert audit.row_count == 0


def test_storage_audit_and_metadata_mismatch(
    tmp_path,
):
    partition = make_partition(
        tmp_path
    )

    make_frame().to_parquet(
        partition / "bars.parquet",
        index=False,
    )

    (
        partition / "metadata.json"
    ).write_text(
        json.dumps(
            {
                "symbol": "600000.SH",
                "row_count": 99,
            }
        ),
        encoding="utf-8",
    )

    summary = audit_minute_bar_storage(
        tmp_path
    )

    assert summary.total_partitions == 1
    assert summary.degraded_partitions == 1
    assert summary.passed is True

    issues = summary.partitions[0].issues

    assert any(
        issue.startswith(
            "metadata_symbol_mismatch"
        )
        for issue in issues
    )

    assert any(
        issue.startswith(
            "metadata_row_count_mismatch"
        )
        for issue in issues
    )
