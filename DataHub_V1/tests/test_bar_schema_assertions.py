from __future__ import annotations

import pandas as pd
import pytest

from src.providers.bars_base import BAR_OUTPUT_COLUMNS
from tests.helpers.bar_schema_assertions import (
    assert_bar_datetime_normalized,
    assert_bar_frame_contract,
    assert_bar_numeric_columns,
    assert_bar_output_columns,
    assert_bar_source,
)


def make_bar_df(source: str = "dummy") -> pd.DataFrame:
    data = {
        "symbol": ["000001.SZ"],
        "datetime": [pd.Timestamp("2024-01-02")],
        "open": [10.0],
        "high": [11.0],
        "low": [9.5],
        "close": [10.5],
        "volume": [1000],
        "amount": [10000.0],
        "source": [source],
    }

    ordered = {column: data[column] for column in BAR_OUTPUT_COLUMNS if column in data}

    for column, value in data.items():
        if column not in ordered:
            ordered[column] = value

    return pd.DataFrame(ordered)


def test_assert_bar_output_columns_accepts_standard_prefix():
    df = make_bar_df()

    assert_bar_output_columns(df)


def test_assert_bar_output_columns_rejects_wrong_prefix_order():
    df = make_bar_df()
    columns = list(df.columns)
    columns[0], columns[1] = columns[1], columns[0]
    df = df[columns]

    with pytest.raises(AssertionError):
        assert_bar_output_columns(df)


def test_assert_bar_source_accepts_expected_source():
    df = make_bar_df(source="dummy")

    assert_bar_source(df, "dummy")


def test_assert_bar_source_rejects_wrong_source():
    df = make_bar_df(source="akshare")

    with pytest.raises(AssertionError, match="Unexpected source values"):
        assert_bar_source(df, "baostock")


def test_assert_bar_datetime_normalized_accepts_datetime_like_values():
    df = make_bar_df()

    assert_bar_datetime_normalized(df)


def test_assert_bar_datetime_normalized_rejects_invalid_datetime():
    df = make_bar_df()
    df = df.astype({"datetime": object})
    df.loc[0, "datetime"] = "not-a-date"

    with pytest.raises(AssertionError, match="datetime column must be datetime-like"):
        assert_bar_datetime_normalized(df)


def test_assert_bar_numeric_columns_accepts_numeric_like_values():
    df = make_bar_df()
    df = df.astype({"close": object})
    df.loc[0, "close"] = "10.5"

    assert_bar_numeric_columns(df)


def test_assert_bar_numeric_columns_rejects_non_numeric_value():
    df = make_bar_df()
    df = df.astype({"close": object})
    df.loc[0, "close"] = "not-a-number"

    with pytest.raises(AssertionError, match="close column must be numeric-like"):
        assert_bar_numeric_columns(df)


def test_assert_bar_frame_contract_accepts_normalized_bar_frame():
    df = make_bar_df(source="dummy")

    assert_bar_frame_contract(df, expected_source="dummy")
