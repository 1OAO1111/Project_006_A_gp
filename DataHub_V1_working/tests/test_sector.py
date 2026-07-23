from __future__ import annotations

import pandas as pd

from src.providers.tdx.sector import TdxSectorProvider
from src.sector import SectorManager
from src.sector_store import SectorStore


def members(version=1):
    rows = [
        {
            "sector_code": "TDX.CONCEPT.A",
            "sector_name": "测试概念",
            "sector_type": "concept",
            "member_symbol": "000001.SZ",
            "member_code": "000001",
            "source": "tdx",
            "updated_at": pd.Timestamp("2026-06-27") + pd.Timedelta(days=version - 1),
        },
        {
            "sector_code": "TDX.CONCEPT.A",
            "sector_name": "测试概念",
            "sector_type": "concept",
            "member_symbol": "600000.SH" if version == 1 else "000002.SZ",
            "member_code": "600000" if version == 1 else "000002",
            "source": "tdx",
            "updated_at": pd.Timestamp("2026-06-27") + pd.Timedelta(days=version - 1),
        },
    ]
    return pd.DataFrame(rows)


class FakeProvider:
    supported_sector_types = ("concept",)

    def __init__(self):
        self.calls = 0
        self.version = 1

    @staticmethod
    def normalize_sector_type(value):
        return TdxSectorProvider.normalize_sector_type(value)

    def fetch_members(self, sector_type=None):
        self.calls += 1
        return members(self.version)

    def close(self):
        pass


def make_manager(tmp_path):
    provider = FakeProvider()
    store = SectorStore(tmp_path / "sector.duckdb")
    manager = SectorManager(
        store=store,
        provider=provider,
        cache_hours=24,
        now_func=lambda: pd.Timestamp("2026-06-27 12:00:00"),
    )
    return manager, provider


def test_first_list_request_refreshes_cache(tmp_path):
    manager, provider = make_manager(tmp_path)
    result = manager.get_sector_list("concept")
    assert provider.calls == 1
    assert len(result) == 1
    assert result.iloc[0]["member_count"] == 2


def test_repeated_request_uses_cache(tmp_path):
    manager, provider = make_manager(tmp_path)
    manager.get_sector_list("concept")
    manager.get_sector_list("concept")
    assert provider.calls == 1


def test_get_members_by_code(tmp_path):
    manager, _ = make_manager(tmp_path)
    result = manager.get_sector_members("TDX.CONCEPT.A", "concept")
    assert set(result["member_symbol"]) == {"000001.SZ", "600000.SH"}


def test_get_members_by_name(tmp_path):
    manager, _ = make_manager(tmp_path)
    result = manager.get_sector_members("测试概念", "concept")
    assert len(result) == 2


def test_get_stock_sectors(tmp_path):
    manager, _ = make_manager(tmp_path)
    result = manager.get_stock_sectors("000001", "concept")
    assert len(result) == 1
    assert result.iloc[0]["sector_name"] == "测试概念"


def test_force_refresh_replaces_old_members(tmp_path):
    manager, provider = make_manager(tmp_path)
    manager.get_sector_list("concept")
    provider.version = 2
    manager.get_sector_list("concept", refresh=True)

    result = manager.get_sector_members("测试概念", "concept")
    assert set(result["member_symbol"]) == {"000001.SZ", "000002.SZ"}
    assert provider.calls == 2


def test_refresh_writes_fetch_log(tmp_path):
    manager, _ = make_manager(tmp_path)
    manager.refresh("concept")
    log = manager.get_fetch_log()
    assert len(log) == 1
    assert log.iloc[0]["status"] == "success"
