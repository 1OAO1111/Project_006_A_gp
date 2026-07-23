from __future__ import annotations

import os

import pandas as pd
import pytest

from src.providers.akshare.industry_sector import (
    AkshareIndustrySectorError,
    AkshareIndustrySectorProvider,
)


def _run_akshare_industry_online() -> bool:
    return os.getenv("DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE") == "1"


def _is_transient_akshare_error(exc: Exception) -> bool:
    msg = str(exc)
    transient_keywords = [
        "Connection aborted",
        "Connection reset",
        "RemoteDisconnected",
        "Read timed out",
        "Max retries exceeded",
        "temporarily unavailable",
        "timed out",
        "\u83b7\u53d6\u884c\u4e1a",
        "\u6210\u5206\u80a1\u5931\u8d25",
    ]
    return any(keyword in msg for keyword in transient_keywords)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow_integration,
    pytest.mark.skipif(
        not _run_akshare_industry_online(),
        reason=(
            "Set DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE=1 "
            "to run AKShare industry online tests."
        ),
    ),
]


def _fetch_with_transient_handling(provider):
    """Wrap the real AKShare network call; skip on transient errors."""
    try:
        return provider.fetch_members()
    except AkshareIndustrySectorError as exc:
        if _is_transient_akshare_error(exc):
            pytest.skip(
                f"AKShare industry online endpoint is temporarily unavailable: {exc}"
            )
        raise


@pytest.mark.integration
def test_industry_online_smoke_returns_valid_dataframe():
    """\u8f7b\u91cf smoke test\uff1a\u53ea\u53d6\u524d 5 \u4e2a\u884c\u4e1a\u9a8c\u8bc1\u6570\u636e\u7ed3\u6784"""
    provider = AkshareIndustrySectorProvider(
        max_sectors=5,
        min_industry_count=1,
        min_member_rows=1,
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    try:
        df = _fetch_with_transient_handling(provider)
    finally:
        provider.close()

    assert not df.empty
    assert df["sector_name"].nunique() >= 1
    assert len(df) >= 1
    assert "sector_name" in df.columns
    assert "member_symbol" in df.columns
    assert "member_code" in df.columns
    assert (df["sector_type"] == "industry").all()
    assert (df["source"] == "akshare_em").all()
    assert df["sector_name"].notna().all()
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95, f"\u80a1\u7968\u4ee3\u7801\u6709\u6548\u6bd4\u4f8b\u8fc7\u4f4e: {valid_ratio:.1%}"
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0


@pytest.mark.integration
def test_industry_online_full_quality():
    """\u5168\u91cf\u8d28\u91cf\u6d4b\u8bd5\uff1a\u53d6\u6240\u6709\u884c\u4e1a\uff0c\u65ad\u8a00\u884c\u4e1a\u6570\u548c\u6210\u5458\u6570\u9608\u503c\u3002"""
    provider = AkshareIndustrySectorProvider(
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    try:
        df = _fetch_with_transient_handling(provider)
    finally:
        provider.close()

    assert not df.empty
    industry_count = df["sector_name"].nunique()
    assert industry_count >= 20, f"\u884c\u4e1a\u6570\u91cf\u4e0d\u8db3: {industry_count}"
    assert len(df) >= 1000, f"\u6210\u5458\u884c\u6570\u4e0d\u8db3: {len(df)}"
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0


@pytest.mark.integration
def test_industry_online_first_sector_has_members():
    """\u5168\u91cf\uff1a\u53d6\u7b2c\u4e00\u4e2a\u884c\u4e1a\u9a8c\u8bc1\u6709\u6210\u5458\u3002"""
    provider = AkshareIndustrySectorProvider(
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    try:
        df = _fetch_with_transient_handling(provider)
    finally:
        provider.close()

    assert not df.empty
    first_sector = df["sector_name"].iloc[0]
    sector_df = df[df["sector_name"] == first_sector]
    assert len(sector_df) >= 1, f"\u884c\u4e1a [{first_sector}] \u65e0\u6210\u5458"
    codes = sector_df["member_code"].astype(str).str.strip()
    valid = codes.str.fullmatch(r"\d{6}").mean()
    assert valid > 0.95
