from __future__ import annotations

import pandas as pd
import pytest

from src.sector import SectorManager
from src.sector_store import SectorStore
from src.providers.akshare.industry_sector import (
    AkshareIndustrySectorProvider,
)


def _make_mock_ak():
    """构造 25 个行业、每个 50 个成分的 mock，满足 provider 质量校验"""
    industry_names = [f"行业{i:03d}" for i in range(1, 26)]
    board_codes = [f"BK{1000 + i:04d}" for i in range(1, 26)]

    class MockAK:
        @staticmethod
        def stock_board_industry_name_em():
            return pd.DataFrame({
                "板块名称": industry_names,
                "板块代码": board_codes,
            })

        @staticmethod
        def stock_board_industry_cons_em(symbol):
            idx = int(symbol.replace("行业", "")) - 1
            n = 50
            codes = []
            for i in range(n):
                prefix_idx = (idx * n + i) % 7
                if prefix_idx < 4:
                    code = ["00", "01", "02", "30"][prefix_idx] + f"{i:04d}"
                elif prefix_idx < 6:
                    code = ["60", "688"][prefix_idx - 4] + f"{i:04d}"
                else:
                    code = "43" + f"{i:04d}"
                codes.append(code)
            return pd.DataFrame({"代码": codes, "名称": [f"股票{i}" for i in range(n)]})

    return MockAK()


def make_industry_manager(tmp_path):
    provider = AkshareIndustrySectorProvider(
        _akshare_module=_make_mock_ak(),
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    store = SectorStore(tmp_path / "sector.duckdb")
    manager = SectorManager(
        store=store,
        provider=provider,
        cache_hours=24,
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    return manager, provider


def test_industry_can_be_refreshed_via_sector_manager(tmp_path):
    manager, _ = make_industry_manager(tmp_path)
    result = manager.refresh("industry")
    assert not result.empty
    assert set(result["sector_type"]) == {"industry"}


def test_industry_sector_list_after_refresh(tmp_path):
    manager, _ = make_industry_manager(tmp_path)
    manager.refresh("industry")
    sectors = manager.get_sector_list("industry")
    assert len(sectors) == 25
    assert sectors["sector_name"].nunique() == 25


def test_industry_get_sector_members(tmp_path):
    manager, _ = make_industry_manager(tmp_path)
    manager.refresh("industry")
    members = manager.get_sector_members("行业001", "industry")
    assert len(members) >= 40


def test_industry_get_stock_sectors(tmp_path):
    manager, _ = make_industry_manager(tmp_path)
    manager.refresh("industry")
    result = manager.get_stock_sectors("000001", "industry")
    assert len(result) >= 1


def test_concept_not_affected_by_industry_provider(tmp_path):
    """验证 industry Provider 不接受 concept 类型（隔离）"""
    manager, _ = make_industry_manager(tmp_path)
    manager.refresh("industry")
    with pytest.raises(ValueError, match="不支持的行业板块类型"):
        manager.get_sector_list("concept")


def test_industry_caching_works(tmp_path):
    """验证 industry 缓存生效"""
    manager, provider = make_industry_manager(tmp_path)
    manager.refresh("industry")
    result2 = manager.get_sector_list("industry")
    assert len(result2) == 25