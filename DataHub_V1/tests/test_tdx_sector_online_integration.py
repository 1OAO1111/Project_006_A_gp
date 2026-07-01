from __future__ import annotations

import pandas as pd
import pytest

from src.providers.tdx.sector import (
    TdxHost,
    TdxSectorConnectionError,
    TdxSectorProvider,
    UnsupportedTdxSectorType,
)


@pytest.mark.integration
def test_concept_online_returns_valid_dataframe():
    """concept 板块仍然可用（回归已有功能）"""
    provider = TdxSectorProvider(
        timeout=5.0,
        max_hosts=12,
    )
    try:
        df = provider.fetch_members("concept")
    finally:
        provider.close()

    assert not df.empty, "concept 返回空 DataFrame"
    assert "sector_name" in df.columns
    assert "member_code" in df.columns or "member_symbol" in df.columns
    assert df["sector_name"].notna().all()
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95, f"股票代码有效比例过低: {valid_ratio:.1%}"
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0, f"存在 {dupes} 条重复 sector_code+member_symbol"


@pytest.mark.integration
def test_style_online_returns_valid_dataframe():
    """style 板块可以真实联网读取"""
    provider = TdxSectorProvider(
        timeout=5.0,
        max_hosts=12,
    )
    try:
        df = provider.fetch_members("style")
    finally:
        provider.close()

    assert not df.empty, "style 返回空 DataFrame"
    assert "sector_name" in df.columns
    assert "member_code" in df.columns or "member_symbol" in df.columns
    assert df["sector_name"].notna().all()
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95, f"股票代码有效比例过低: {valid_ratio:.1%}"
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0, f"存在 {dupes} 条重复 sector_code+member_symbol"


@pytest.mark.integration
def test_index_online_returns_valid_dataframe():
    """index 板块可以真实联网读取"""
    provider = TdxSectorProvider(
        timeout=5.0,
        max_hosts=12,
    )
    try:
        df = provider.fetch_members("index")
    finally:
        provider.close()

    assert not df.empty, "index 返回空 DataFrame"
    assert "sector_name" in df.columns
    assert "member_code" in df.columns or "member_symbol" in df.columns
    assert df["sector_name"].notna().all()
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95, f"股票代码有效比例过低: {valid_ratio:.1%}"
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0, f"存在 {dupes} 条重复 sector_code+member_symbol"


@pytest.mark.integration
def test_default_online_returns_valid_dataframe():
    """default 板块可以真实联网读取"""
    provider = TdxSectorProvider(
        timeout=5.0,
        max_hosts=12,
    )
    try:
        df = provider.fetch_members("default")
    finally:
        provider.close()

    assert not df.empty, "default 返回空 DataFrame"
    assert "sector_name" in df.columns
    assert "member_code" in df.columns or "member_symbol" in df.columns
    assert df["sector_name"].notna().all()
    assert df["sector_name"].str.strip().ne("").all()
    codes = df["member_code"].astype(str).str.strip()
    valid_ratio = codes.str.fullmatch(r"\d{6}").mean()
    assert valid_ratio > 0.95, f"股票代码有效比例过低: {valid_ratio:.1%}"
    dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
    assert dupes == 0, f"存在 {dupes} 条重复 sector_code+member_symbol"


@pytest.mark.integration
def test_industry_raises_unsupported():
    """industry 应明确抛出不支持异常，不应冒充 default"""
    provider = TdxSectorProvider(hosts=[])
    with pytest.raises(UnsupportedTdxSectorType, match="不能可靠提供行业"):
        provider.fetch_members("industry")