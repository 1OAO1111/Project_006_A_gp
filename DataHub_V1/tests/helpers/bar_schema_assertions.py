from __future__ import annotations

import pandas as pd

from src.providers.bars_base import BAR_OUTPUT_COLUMNS


def assert_bar_output_columns(df: pd.DataFrame) -> None:
    expected_columns = list(BAR_OUTPUT_COLUMNS)

    assert list(df.columns[: len(expected_columns)]) == expected_columns


def assert_bar_source(df: pd.DataFrame, expected_source: str) -> None:
    assert "source" in df.columns, "bar result missing source column"

    sources = set(df["source"].dropna().astype(str))

    assert sources == {expected_source}, f"Unexpected source values: {sources}"


def assert_bar_datetime_normalized(df: pd.DataFrame) -> None:
    assert "datetime" in df.columns, "bar result missing datetime column"

    converted = pd.to_datetime(df["datetime"], errors="coerce")

    assert converted.notna().all(), "datetime column must be datetime-like"


def assert_bar_numeric_columns(df: pd.DataFrame) -> None:
    for column in ["open", "high", "low", "close", "volume", "amount"]:
        if column not in df.columns:
            continue

        if df[column].isna().all():
            continue

        converted = pd.to_numeric(df[column], errors="coerce")

        assert converted.notna().all(), f"{column} column must be numeric-like"


def assert_bar_frame_contract(
    df: pd.DataFrame,
    *,
    expected_source: str | None = None,
) -> None:
    assert_bar_output_columns(df)
    assert_bar_datetime_normalized(df)
    assert_bar_numeric_columns(df)

    if expected_source is not None:
        assert_bar_source(df, expected_source)
