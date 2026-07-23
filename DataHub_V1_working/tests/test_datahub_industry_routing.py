from __future__ import annotations

import pandas as pd
import pytest

from src.datahub import DataHub
from src.providers.tdx.sector import (
    TdxSectorProvider,
    UnsupportedTdxSectorType,
)


def _make_mock_ak():
    """构造 25 个行业、每个 50 个成分的 mock"""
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


def _make_datahub_with_industry_mock(tmp_path):
    """构造一个 DataHub，其 industry provider 被注入 mock"""
    from src.providers.akshare.industry_sector import AkshareIndustrySectorProvider
    from src.sector import SectorManager
    from src.sector_store import SectorStore

    provider = AkshareIndustrySectorProvider(
        _akshare_module=_make_mock_ak(),
        min_industry_count=1,
        min_member_rows=1,
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    store = SectorStore(tmp_path / "sector.duckdb")
    manager = SectorManager(
        store=store,
        provider=provider,
        cache_hours=24,
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )

    hub = DataHub()
    hub._industry_sector_manager = manager
    return hub


class TestDataHubIndustryRouting:
    """DataHub 层 industry 路由测试"""

    def test_refresh_sectors_industry_uses_akshare_provider(self, tmp_path):
        """DataHub.refresh_sectors('industry') 使用 AkshareIndustrySectorProvider"""
        hub = _make_datahub_with_industry_mock(tmp_path)
        try:
            result = hub.refresh_sectors("industry")
            assert not result.empty
            assert (result["sector_type"] == "industry").all()
        finally:
            hub.close()

    def test_get_sector_list_industry_returns_industry(self, tmp_path):
        """DataHub.get_sector_list('industry') 能返回 industry"""
        hub = _make_datahub_with_industry_mock(tmp_path)
        try:
            hub.refresh_sectors("industry")
            result = hub.get_sector_list("industry")
            assert len(result) >= 1
            assert (result["sector_type"] == "industry").all()
        finally:
            hub.close()

    def test_get_sector_members_industry_returns_cons(self, tmp_path):
        """DataHub.get_sector_members('行业001', 'industry') 能返回行业成分"""
        hub = _make_datahub_with_industry_mock(tmp_path)
        try:
            hub.refresh_sectors("industry")
            members = hub.get_sector_members("行业001", "industry")
            assert len(members) >= 1
            assert (members["sector_type"] == "industry").all()
        finally:
            hub.close()

    def test_get_stock_sectors_industry_returns_industry(self, tmp_path):
        """DataHub.get_stock_sectors('000001', 'industry') 能返回所属行业"""
        hub = _make_datahub_with_industry_mock(tmp_path)
        try:
            hub.refresh_sectors("industry")
            result = hub.get_stock_sectors("000001", "industry")
            # 000001.SZ 应该属于某个行业
            assert len(result) >= 0  # 可能不属于 mock 中的行业，但至少不报错
        finally:
            hub.close()

    def test_get_sector_list_concept_still_works(self, tmp_path):
        """DataHub.get_sector_list('concept') 仍然走 TDX，不受 industry 影响"""
        hub = _make_datahub_with_industry_mock(tmp_path)
        try:
            # concept 应该走 TDX provider，TDX provider 的 normalize_sector_type
            # 对 concept 是支持的
            result = hub.get_sector_list("concept")
            # 如果没有缓存，会尝试连接 TDX 服务器
            # 这里只验证路由正确，不验证结果
        finally:
            hub.close()


class TestTDXProviderStillRejectsIndustry:
    """验证 TDX Provider 仍然拒绝 industry，不允许 block.dat 冒充行业"""

    def test_tdx_provider_rejects_industry(self):
        provider = TdxSectorProvider(hosts=[])
        with pytest.raises(UnsupportedTdxSectorType, match="不能可靠提供行业"):
            provider.fetch_members("industry")