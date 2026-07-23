from __future__ import annotations

import pandas as pd
import pytest

from http.client import RemoteDisconnected

from scripts.smoke_provider_router_utils import (
    is_transient_online_error,
    print_and_validate_provider_router_result,
)


def test_transient_online_error_detects_remote_disconnected():
    exc = RemoteDisconnected("Remote end closed connection without response")

    assert is_transient_online_error(exc)


def test_transient_online_error_detects_wrapped_protocol_error():
    inner = RemoteDisconnected("Remote end closed connection without response")
    outer = RuntimeError("AkShare stock_zh_a_hist query failed")
    outer.__cause__ = inner

    assert is_transient_online_error(outer)


def test_validate_provider_router_result_accepts_expected_source(capsys):
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "datetime": ["2024-01-02"],
            "source": ["baostock"],
        }
    )

    print_and_validate_provider_router_result(
        df,
        expected_source="baostock",
        smoke_name="BaoStock ProviderRouter smoke",
    )

    captured = capsys.readouterr()

    assert "rows: 1" in captured.out
    assert "source: baostock" in captured.out


def test_validate_provider_router_result_rejects_wrong_source():
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "datetime": ["2024-01-02"],
            "source": ["akshare"],
        }
    )

    with pytest.raises(AssertionError, match="Unexpected source values"):
        print_and_validate_provider_router_result(
            df,
            expected_source="baostock",
            smoke_name="BaoStock ProviderRouter smoke",
        )


def test_validate_provider_router_result_rejects_empty_dataframe():
    df = pd.DataFrame(
        {
            "symbol": [],
            "datetime": [],
            "source": [],
        }
    )

    with pytest.raises(AssertionError, match="returned empty DataFrame"):
        print_and_validate_provider_router_result(
            df,
            expected_source="baostock",
            smoke_name="BaoStock ProviderRouter smoke",
        )


def test_validate_provider_router_result_rejects_missing_source_column():
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "datetime": ["2024-01-02"],
        }
    )

    with pytest.raises(AssertionError, match="missing source column"):
        print_and_validate_provider_router_result(
            df,
            expected_source="baostock",
            smoke_name="BaoStock ProviderRouter smoke",
        )
