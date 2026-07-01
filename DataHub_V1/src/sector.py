# src/sector.py

from __future__ import annotations

from typing import Callable

import pandas as pd

from src.config import (
    TDX_SECTOR_CACHE_HOURS,
    TDX_SECTOR_HOST,
    TDX_SECTOR_MAX_HOSTS,
    TDX_SECTOR_PORT,
    TDX_SECTOR_TIMEOUT,
)
from src.providers.tdx.sector import TdxSectorProvider
from src.sector_store import SectorStore


class SectorManager:
    """板块数据的刷新、缓存和查询服务。"""

    def __init__(
        self,
        store: SectorStore,
        provider: TdxSectorProvider,
        cache_hours: float = TDX_SECTOR_CACHE_HOURS,
        now_func: Callable[[], pd.Timestamp] | None = None,
    ):
        self.store = store
        self.provider = provider
        self.cache_hours = float(cache_hours)
        self._now_func = now_func or pd.Timestamp.now

    @classmethod
    def from_datahub(cls, hub) -> "SectorManager":
        duckdb_path = getattr(
            hub.manifest,
            "duckdb_path",
            getattr(hub.storage, "duckdb_path", None),
        )
        if duckdb_path is None:
            raise ValueError("无法确定板块缓存使用的 DuckDB 路径")

        store = SectorStore(duckdb_path=duckdb_path)
        provider = TdxSectorProvider(
            host=TDX_SECTOR_HOST,
            port=TDX_SECTOR_PORT,
            timeout=TDX_SECTOR_TIMEOUT,
            max_hosts=TDX_SECTOR_MAX_HOSTS,
        )
        return cls(store=store, provider=provider)

    def refresh(
        self,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        normalized = self._normalize_optional_type(sector_type)
        try:
            members = self.provider.fetch_members(normalized)
            if members is None or members.empty:
                raise ValueError("通达信返回了空板块数据")
            self.store.replace_snapshot(members)
            self.store.record_fetch(
                sector_type=normalized,
                row_count=len(members),
                status="success",
            )
        except Exception as exc:
            self.store.record_fetch(
                sector_type=normalized,
                row_count=0,
                status="failed",
                error=exc,
            )
            raise

        return self.store.get_sector_list(normalized)

    def get_sector_list(
        self,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        normalized = self._normalize_optional_type(sector_type)
        self._ensure_cache(normalized, force=refresh)
        return self.store.get_sector_list(normalized)

    def get_sector_members(
        self,
        sector,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        normalized = self._normalize_optional_type(sector_type)
        self._ensure_cache(normalized, force=refresh)
        return self.store.get_sector_members(
            sector=sector,
            sector_type=normalized,
        )

    def get_stock_sectors(
        self,
        symbol: str,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        normalized = self._normalize_optional_type(sector_type)
        self._ensure_cache(normalized, force=refresh)
        return self.store.get_stock_sectors(
            symbol=symbol,
            sector_type=normalized,
        )

    def get_fetch_log(self, limit: int = 100) -> pd.DataFrame:
        return self.store.get_fetch_log(limit=limit)

    def _ensure_cache(
        self,
        sector_type: str | None,
        force: bool,
    ):
        if force or self._cache_is_stale(sector_type):
            self.refresh(sector_type)

    def _cache_is_stale(
        self,
        sector_type: str | None,
    ) -> bool:
        if sector_type is None:
            expected = set(self.provider.supported_sector_types)
            if not expected.issubset(self.store.cached_types()):
                return True

        latest = self.store.latest_updated_at(sector_type)
        if latest is None:
            return True

        age = pd.Timestamp(self._now_func()) - pd.Timestamp(latest)
        return age > pd.Timedelta(hours=self.cache_hours)

    def _normalize_optional_type(
        self,
        sector_type: str | None,
    ) -> str | None:
        if sector_type is None:
            return None
        return self.provider.normalize_sector_type(sector_type)

    def close(self):
        self.provider.close()
        self.store.close()
