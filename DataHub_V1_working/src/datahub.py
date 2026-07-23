# src/datahub.py

from __future__ import annotations

import inspect
from pathlib import Path

import pandas as pd

from src.minute_bar_session import is_minute_frequency

from src.minute_bar_storage import MinuteBarParquetStore

from src.minute_bar_incremental import make_minute_bar_cache_key
from src.minute_bar_repair_service import repair_minute_bar_partition
from src.minute_bar_update_service import (
    MinuteBarUpdateResult,
    update_minute_bar_cache,
)

from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)
from src.minute_bar_backfill_service import execute_minute_bar_backfill
from src.minute_bar_job_store import MinuteBarJobStore
from src.minute_bar_job_admin import (
    export_minute_bar_job_csv,
    list_minute_bar_jobs,
    select_minute_bar_job_tasks,
    summarize_minute_bar_job,
)

from src.minute_bar_health import (
    MinuteBarHealthPolicy,
    export_minute_bar_health_report_json,
    format_minute_bar_health_report as format_health_report,
    run_minute_bar_health_check as build_minute_bar_health_report,
)
from src.minute_bar_retry_service import retry_minute_bar_job

from src.minute_bar_storage_audit import (
    audit_minute_bar_storage,
    export_minute_bar_storage_audit_csv,
)
from src.minute_bar_job_reconcile import (
    reconcile_minute_bar_job,
)
from src.minute_bar_storage_maintenance import (
    maintain_minute_bar_storage,
)

from src.minute_bar_dashboard import (
    MinuteBarJobDashboard,
)

from src.minute_bar_storage import MinuteBarParquetStore
from src.minute_bar_incremental import make_minute_bar_cache_key
from src.minute_bar_repair_service import repair_minute_bar_partition
from src.minute_bar_update_service import (
    MinuteBarUpdateResult,
    update_minute_bar_cache,
)


from src.minute_bar_backfill_plan import (
    build_minute_bar_backfill_plan,
    make_backfill_job_id,
)
from src.minute_bar_backfill_service import (
    execute_minute_bar_backfill,
)
from src.minute_bar_job_store import (
    MinuteBarJobStore,
)
from src.baostock_client import BaoStockClient
from src.config import (
    SOURCE_ENABLED,
    SOURCE_HEALTH_ALPHA,
    SOURCE_FAILURE_THRESHOLD,
    SOURCE_COOLDOWN_SECONDS,
)
from src.coverage import subtract_covered_intervals
from src.frequency import normalize_freq, build_simple_incremental_range, is_minute_freq, is_daily_freq, is_weekly_freq, is_monthly_freq, next_minute_fetch_start, next_week_fetch_start, next_month_fetch_start
from src.health import SourceHealth
from src.manifest import ManifestManager
from src.sector import SectorManager
from src.providers.akshare.industry_sector import AkshareIndustrySectorProvider
from src.router import SourceRouter
from src.providers.bars_base import BarRequest
from src.schemas import BAR_COLUMNS
from src.sources.akshare_source import AKShareSource
from src.sources.baostock_source import BaoStockSource
from src.sources.base import (
    EmptyDataError,
    SourceDataQualityError,
)
from src.storage import StorageManager
from src.symbols import SymbolNormalizer
from src.trade_calendar import TradeCalendar
from src.validation import DataValidator


class DataHubError(Exception):
    """DataHub 统一异常。"""


class BarProviderRouterNotConfiguredError(RuntimeError):
    """Raised when trying to enable bar provider router without a configured router."""


class DataHub:
    """
    策略层唯一数据入口。

    使用方式：

        hub = DataHub()

        df = hub.get_bars(
            symbol="000001.SZ",
            freq="1d",
            start="2026-06-01",
            end="2026-06-25",
            adjust="none",
        )
    """

    def __init__(
        self,
        storage: StorageManager | None = None,
        manifest: ManifestManager | None = None,
        validator: DataValidator | None = None,
        sources: dict | None = None,
        health: SourceHealth | None = None,
        router: SourceRouter | None = None,
        trade_calendar: TradeCalendar | None = None,
        baostock_client: BaoStockClient | None = None,
        sector_manager: SectorManager | None = None,
        bar_provider_router=None,
        enable_bar_provider_router: bool = False,
    ):
        self.storage = storage or StorageManager()
        self.manifest = manifest or ManifestManager()
        self.validator = validator or DataValidator()

        self.baostock_client = (
            baostock_client or BaoStockClient()
        )

        if sources is None:
            self.sources = self._create_default_sources()
        else:
            self.sources = sources

        self.health = health or SourceHealth(
            alpha=SOURCE_HEALTH_ALPHA,
            failure_threshold=SOURCE_FAILURE_THRESHOLD,
            cooldown_seconds=SOURCE_COOLDOWN_SECONDS,
        )

        for source_name in self.sources:
            self.health.register(source_name)

        self.router = router or SourceRouter(
            health=self.health,
        )

        self.trade_calendar = (
            trade_calendar
            or TradeCalendar(client=self.baostock_client)
        )

        # 板块模块采用惰性初始化，避免普通 K 线调用触发通达信连接。
        self.sector_manager = sector_manager

        # 行业板块模块采用惰性初始化，与 TDX 板块隔离。
        self._industry_sector_manager = None

        self._bar_provider_router = bar_provider_router
        self._bar_provider_router_enabled = bool(enable_bar_provider_router)
        # Minute bar persistence store (separate from daily bar storage)
        self.minute_bar_store = MinuteBarParquetStore(
            Path(getattr(self.storage, "processed_dir", Path.cwd())) / "minute_bars"
        )

        if self._bar_provider_router_enabled and self._bar_provider_router is None:
            raise BarProviderRouterNotConfiguredError()


    @property
    def bar_provider_router(self):
        return self._bar_provider_router

    def has_bar_provider_router(self) -> bool:
        return self._bar_provider_router is not None

    def is_bar_provider_router_enabled(self) -> bool:
        return bool(self._bar_provider_router_enabled)

    def enable_bar_provider_router(self) -> None:
        if self._bar_provider_router is None:
            raise BarProviderRouterNotConfiguredError()

        self._bar_provider_router_enabled = True

    def disable_bar_provider_router(self) -> None:
        self._bar_provider_router_enabled = False

    def set_bar_provider_router(self, router) -> None:
        self._bar_provider_router = router

        if router is None:
            self._bar_provider_router_enabled = False

    def get_bar_provider_router_status(self) -> dict:
        router = self._bar_provider_router

        return {
            "configured": router is not None,
            "enabled": bool(self._bar_provider_router_enabled),
            "router_type": type(router).__name__ if router is not None else None,
        }


    def _create_default_sources(self) -> dict:
        sources = {}

        if SOURCE_ENABLED.get("baostock", True):
            sources["baostock"] = BaoStockSource(
                client=self.baostock_client
            )

        if SOURCE_ENABLED.get("akshare", True):
            sources["akshare"] = AKShareSource()

        return sources

    _PROVIDER_ROUTER_ONLY_BAR_SOURCES = frozenset({"baostock"})
    _PROVIDER_ROUTER_OPTIONAL_BAR_SOURCES = frozenset({"akshare", "free_stockdb"})
    _EXPLICIT_BAR_PROVIDER_SOURCES = (
        _PROVIDER_ROUTER_ONLY_BAR_SOURCES | _PROVIDER_ROUTER_OPTIONAL_BAR_SOURCES
    )

    _SOURCE_ALIASES = {
        'free-stockdb': 'free_stockdb',
        'freestockdb': 'free_stockdb',
        'local_stockdb': 'free_stockdb',
    }

    def _normalize_bar_source(self, source):
        if source is None:
            return 'auto'
        normalized = str(source).strip().lower()
        return self._SOURCE_ALIASES.get(normalized, normalized)

    def _is_explicit_bar_provider_router_source(self, source) -> bool:
        normalized = self._normalize_bar_source(source)
        return normalized in self._EXPLICIT_BAR_PROVIDER_SOURCES

    def _is_auto_bar_provider_router_source(self, source) -> bool:
        normalized = self._normalize_bar_source(source)
        return normalized == 'auto'


    def _requires_bar_provider_router(self, source) -> bool:
        normalized = self._normalize_bar_source(source)
        return normalized in self._PROVIDER_ROUTER_ONLY_BAR_SOURCES
    def _should_use_bar_provider_router(self, source) -> bool:
        normalized = self._normalize_bar_source(source)

        # baostock is ProviderRouter-only:
        if normalized in self._PROVIDER_ROUTER_ONLY_BAR_SOURCES:
            return True

        # akshare is dual-mode:
        if normalized in self._PROVIDER_ROUTER_OPTIONAL_BAR_SOURCES:
            return self._bar_provider_router is not None

        # auto requires both router and flag
        if self._is_auto_bar_provider_router_source(normalized):
            return (
                self._bar_provider_router is not None
                and bool(self._bar_provider_router_enabled)
            )

        return False
    def get_bars(
        self,
        symbol: str,
        freq: str = "1d",
        start=None,
        end=None,
        adjust: str = "none",
        source: str = "auto",
        force_refresh: bool = False,
        update_latest: bool = False,
        **kwargs,
    ) -> pd.DataFrame:
        normalized_source = self._normalize_bar_source(source)
        normalized_frequency = normalize_freq(freq)

        # All minute frequency requests go through _get_minute_bars_v1 first.
        if is_minute_frequency(normalized_frequency):
            if (
                self._requires_bar_provider_router(normalized_source)
                and self._bar_provider_router is None
            ):
                raise BarProviderRouterNotConfiguredError()

            return self._get_minute_bars_v1(
                symbol=symbol,
                frequency=normalized_frequency,
                start=start,
                end=end,
                source=normalized_source,
                adjust=adjust,
                force_refresh=force_refresh,
            )

        if self._should_use_bar_provider_router(normalized_source):
            if self._bar_provider_router is None:
                raise BarProviderRouterNotConfiguredError()

            return self._get_bars_via_provider_router(
                symbol=symbol,
                frequency=normalized_frequency,
                start=start,
                end=end,
                source=normalized_source,
                adjust=adjust,
                force_refresh=force_refresh,
                update_latest=update_latest,
                **kwargs,
            )

        return self._get_bars_legacy(
            symbol=symbol,
            frequency=normalized_frequency,
            start=start,
            end=end,
            adjust=adjust,
            source=normalized_source,
            force_refresh=force_refresh,
            update_latest=update_latest,
            **kwargs,
        )


    def _build_bar_provider_request(
        self,
        *,
        symbol,
        frequency="1d",
        start=None,
        end=None,
        source="auto",
        adjust=None,
        force_refresh=False,
        update_latest=False,
        **kwargs,
    ):
        provider_kwargs = dict(kwargs)

        if adjust is not None and adjust != "none":
            provider_kwargs["adjust"] = adjust

        if force_refresh:
            provider_kwargs["force_refresh"] = force_refresh

        if update_latest:
            provider_kwargs["update_latest"] = update_latest

        values = {
            "symbol": symbol,
            "frequency": frequency,
            "start": start,
            "end": end,
            "source": source,
            "adjust": adjust,
            "kwargs": provider_kwargs if provider_kwargs else None,
            "extra": provider_kwargs if provider_kwargs else None,
        }

        try:
            signature = inspect.signature(BarRequest)
            parameters = signature.parameters

            accepts_kwargs = any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in parameters.values()
            )

            if accepts_kwargs:
                filtered = {
                    key: value
                    for key, value in values.items()
                    if value is not None
                }
            else:
                filtered = {
                    key: value
                    for key, value in values.items()
                    if key in parameters and value is not None
                }

            return BarRequest(**filtered)

        except TypeError:
            pass

        try:
            return BarRequest(
                symbol=symbol,
                frequency=frequency,
                start=start,
                end=end,
                source=source,
            )
        except TypeError:
            pass

        return BarRequest(
            symbol=symbol,
            frequency=frequency,
            start=start,
        )


    def _get_bars_via_provider_router(
        self,
        *,
        symbol,
        frequency="1d",
        start=None,
        end=None,
        source="auto",
        adjust=None,
        force_refresh=False,
        update_latest=False,
        **kwargs,
    ):
        if self._bar_provider_router is None:
            raise BarProviderRouterNotConfiguredError()

        request = self._build_bar_provider_request(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            source=source,
            adjust=adjust,
            force_refresh=force_refresh,
            update_latest=update_latest,
            **kwargs,
        )

        router_get_bars = self._bar_provider_router.get_bars

        try:
            return router_get_bars(
                request=request,
                source=source,
            )
        except TypeError as exc:
            message = str(exc)

            if "source" in message and "unexpected keyword argument" in message:
                return router_get_bars(request=request)

            if "request" in message and "unexpected keyword argument" in message:
                return router_get_bars(
                    symbol=symbol,
                    frequency=frequency,
                    start=start,
                    end=end,
                    source=source,
                    adjust=adjust,
                    force_refresh=force_refresh,
                    update_latest=update_latest,
                    **kwargs,
                )

            raise


    def _get_bars_legacy(
        self,
        symbol: str,
        frequency: str = "1d",
        start=None,
        end=None,
        adjust: str = "none",
        source: str = "auto",
        force_refresh: bool = False,
        update_latest: bool = False,
        **kwargs,
    ) -> pd.DataFrame:
        symbol = SymbolNormalizer.to_internal(symbol)
        freq = normalize_freq(frequency)
        adjust = self._normalize_adjust(adjust)

        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)

        if freq == "1d":
            start_ts = start_ts.normalize()
            end_ts = end_ts.normalize()

            trade_range = self.trade_calendar.clip_to_trade_range(
                start=start_ts,
                end=end_ts,
            )

            if trade_range is None:
                cached_df = self.storage.read_bars(
                    symbol=symbol,
                    freq=freq,
                    start=start_ts,
                    end=end_ts,
                    adjust=adjust,
                    source=None,
                    layer="processed",
                )

                if cached_df is None or cached_df.empty:
                    return self._empty_bars()

                return cached_df

            fetch_request_start_ts, fetch_request_end_ts = trade_range
        else:
            fetch_request_start_ts = start_ts
            fetch_request_end_ts = end_ts

        source_names = self._resolve_sources(
            source=source, freq=freq,
        )

        if not source_names:
            raise DataHubError("没有可用的数据源")

        if source == "auto":
            manifest_source = None
        else:
            manifest_source = source

        # 从 fetch_log 获取已成功的覆盖区间集合
        covered_intervals = self._get_success_coverage_intervals(
            symbol=symbol,
            freq=freq,
            adjust=adjust,
            start=fetch_request_start_ts,
            end=fetch_request_end_ts,
        )

        # 统一通过 _build_fetch_ranges_from_intervals 构建待拉取区间
        fetch_ranges = self._build_fetch_ranges_from_intervals(
            freq=freq,
            start=fetch_request_start_ts,
            end=fetch_request_end_ts,
            covered_intervals=covered_intervals,
            force_refresh=force_refresh,
        )


        if not fetch_ranges:
            cached_df = self.storage.read_bars(
                symbol=symbol, freq=freq,
                start=start_ts, end=end_ts,
                adjust=adjust, source=None, layer="processed",
            )

            if cached_df is None or cached_df.empty:
                return self._empty_bars()

            return cached_df

        for fetch_start, fetch_end in fetch_ranges:
            fetched_df, used_source = self._fetch_one_range(
                source_names=source_names,
                symbol=symbol, freq=freq,
                start=fetch_start, end=fetch_end,
                adjust=adjust,
            )

            self.validator.validate_bars(
                fetched_df, symbol=symbol, freq=freq,
                strict_session=False,
            )

            fetched_df = self._ensure_storage_bar_columns(
                fetched_df,
                symbol=symbol,
                frequency=freq,
                adjust=adjust,
            )
            self.storage.save_bars(fetched_df, layer="raw")
            processed_paths = self.storage.save_bars(
                fetched_df, layer="processed",
            )

            file_path = ";".join(str(p) for p in processed_paths)

            self.manifest.record_success(
                symbol=symbol, freq=freq, adjust=adjust,
                source=used_source,
                requested_start=fetch_start,
                requested_end=fetch_end,
                actual_start=fetched_df["datetime"].min(),
                actual_end=fetched_df["datetime"].max(),
                row_count=len(fetched_df),
                file_path=file_path,
                data_layer="processed",
            )

        result = self.storage.read_bars(
            symbol=symbol, freq=freq,
            start=start_ts, end=end_ts,
            adjust=adjust, source=None, layer="processed",
        )

        if result.empty:
            return self._empty_bars()

        source_priority = {
            "baostock": 300,
            "tushare": 250,
            "akshare_em": 200,
            "akshare": 190,
            "akshare_tx": 100,
        }

        result = result.copy()

        result["_amount_quality"] = (
            result["amount"].notna()
            & ((result["volume"] == 0) | (result["amount"] > 0))
        ).astype(int)

        result["_source_priority"] = (
            result["source"].map(source_priority)
            .fillna(0).astype(int)
        )

        result = (
            result.sort_values(
                ["datetime", "_amount_quality", "_source_priority"],
            )
            .drop_duplicates(
                subset=["symbol", "freq", "adjust", "datetime"],
                keep="last",
            )
            .drop(
                columns=["_amount_quality", "_source_priority"],
            )
            .sort_values("datetime")
            .reset_index(drop=True)
        )

        self.validator.validate_bars(
            result, symbol=symbol, freq=freq,
            strict_session=False,
        )

        return result


    @staticmethod
    def _to_shanghai_naive(value=None) -> pd.Timestamp:
        """将时间统一转换为无时区的北京时间。"""
        if value is None:
            return pd.Timestamp.now(tz="Asia/Shanghai").tz_localize(None)

        ts = pd.Timestamp(value)

        if ts.tzinfo is not None:
            return ts.tz_convert("Asia/Shanghai").tz_localize(None)

        return ts

    def _get_auto_latest_end(
        self,
        freq: str,
        now=None,
    ) -> pd.Timestamp:
        """
        计算当前频率最新一根“已经完成”的 K 线结束时间。

        - 日/周/月：取最近交易日。
        - 分钟线：取最近交易日的最后一个已完成分钟周期。
        - 盘前、周末、节假日：回退到前一交易日 15:00。
        - 午间休市：停在 11:30，避免请求不存在的 K 线。
        """
        freq = normalize_freq(freq)
        now_ts = self._to_shanghai_naive(now)
        today = now_ts.normalize()

        trade_range = self.trade_calendar.clip_to_trade_range(
            start=today - pd.Timedelta(days=20),
            end=today,
        )

        if trade_range is None:
            raise DataHubError(
                f"无法确定最近交易日：freq={freq}, now={now_ts}"
            )

        _, latest_trade_day = trade_range
        latest_trade_day = pd.Timestamp(latest_trade_day).normalize()

        if not is_minute_freq(freq):
            return latest_trade_day

        # 最近交易日不是今天，说明当前为周末或节假日。
        if latest_trade_day < today:
            return latest_trade_day + pd.Timedelta(hours=15)

        interval_minutes = int(freq[:-1])
        interval = pd.Timedelta(minutes=interval_minutes)

        morning_start = today + pd.Timedelta(hours=9, minutes=30)
        morning_end = today + pd.Timedelta(hours=11, minutes=30)
        afternoon_start = today + pd.Timedelta(hours=13)
        afternoon_end = today + pd.Timedelta(hours=15)

        # 今天是交易日，但第一根分钟 K 线尚未完成。
        if now_ts < morning_start + interval:
            previous_range = self.trade_calendar.clip_to_trade_range(
                start=today - pd.Timedelta(days=20),
                end=today - pd.Timedelta(days=1),
            )

            if previous_range is None:
                raise DataHubError(
                    f"无法确定前一交易日：freq={freq}, now={now_ts}"
                )

            previous_trade_day = pd.Timestamp(
                previous_range[1]
            ).normalize()
            return previous_trade_day + pd.Timedelta(hours=15)

        if now_ts <= morning_end:
            completed = int(
                (now_ts - morning_start) // interval
            )
            return morning_start + completed * interval

        # 午间休市，以及下午第一根 K 线完成之前。
        if now_ts < afternoon_start + interval:
            return morning_end

        if now_ts <= afternoon_end:
            completed = int(
                (now_ts - afternoon_start) // interval
            )
            return min(
                afternoon_start + completed * interval,
                afternoon_end,
            )

        return afternoon_end

    def _get_latest_cached_datetime(
        self,
        symbol: str,
        freq: str,
        adjust: str = "none",
    ) -> pd.Timestamp | None:
        """
        从成功 fetch_log 中获取本地缓存的最新实际 K 线时间。

        使用 actual_end，而不是 requested_end，避免把尚未产生实际
        K 线的数据区间误认为已经有数据。
        """
        import duckdb

        symbol = SymbolNormalizer.to_internal(symbol)
        freq = normalize_freq(freq)
        adjust = self._normalize_adjust(adjust)

        conn = duckdb.connect(str(self.manifest.duckdb_path))

        try:
            row = conn.execute(
                """
                SELECT MAX(actual_end)
                FROM data_fetch_log
                WHERE symbol = ?
                  AND freq = ?
                  AND adjust = ?
                  AND status = 'success'
                  AND actual_end IS NOT NULL
                """,
                [symbol, freq, adjust],
            ).fetchone()
        finally:
            conn.close()

        if row is None or row[0] is None:
            return None

        return pd.Timestamp(row[0])

    def _get_next_latest_start(
        self,
        freq: str,
        latest_datetime,
        latest_end,
    ) -> pd.Timestamp | None:
        """根据频率计算最新缓存之后的下一次拉取起点。"""
        freq = normalize_freq(freq)
        latest_ts = pd.Timestamp(latest_datetime)
        end_ts = pd.Timestamp(latest_end)

        if is_minute_freq(freq):
            next_start = next_minute_fetch_start(
                freq,
                latest_ts,
            )
        elif is_daily_freq(freq):
            next_start = self.trade_calendar.next_trade_day_after(
                latest_ts.normalize(),
                upper_bound=end_ts.normalize(),
            )
        elif is_weekly_freq(freq):
            next_start = next_week_fetch_start(latest_ts)
        elif is_monthly_freq(freq):
            next_start = next_month_fetch_start(latest_ts)
        else:
            raise ValueError(f"不支持的周期: {freq}")

        if next_start is None:
            return None

        next_start = pd.Timestamp(next_start)

        if next_start > end_ts:
            return None

        return next_start

    @staticmethod
    def _get_latest_refresh_start(
        freq: str,
        latest_datetime,
    ) -> pd.Timestamp:
        """force_refresh_latest=True 时，确定最近周期的刷新起点。"""
        freq = normalize_freq(freq)
        latest_ts = pd.Timestamp(latest_datetime)

        if is_minute_freq(freq):
            return latest_ts

        latest_day = latest_ts.normalize()

        if is_daily_freq(freq):
            return latest_day

        if is_weekly_freq(freq):
            return latest_day - pd.Timedelta(
                days=latest_day.weekday()
            )

        if is_monthly_freq(freq):
            return latest_day.replace(day=1)

        raise ValueError(f"不支持的周期: {freq}")

    def _read_cached_bars_window(
        self,
        symbol: str,
        freq: str,
        start,
        end,
        adjust: str,
    ) -> pd.DataFrame:
        """读取并整理一个本地缓存窗口，不触发数据源请求。"""
        cached_df = self.storage.read_bars(
            symbol=symbol,
            freq=freq,
            start=pd.Timestamp(start),
            end=pd.Timestamp(end),
            adjust=adjust,
            source=None,
            layer="processed",
        )

        if cached_df is None or cached_df.empty:
            return self._empty_bars()

        cached_df = cached_df.copy()
        cached_df["datetime"] = pd.to_datetime(
            cached_df["datetime"],
            errors="coerce",
        )
        cached_df = cached_df.dropna(subset=["datetime"])

        dedupe_columns = [
            column
            for column in ["symbol", "freq", "adjust", "datetime"]
            if column in cached_df.columns
        ]

        if dedupe_columns:
            cached_df = cached_df.drop_duplicates(
                subset=dedupe_columns,
                keep="last",
            )

        return (
            cached_df
            .sort_values("datetime")
            .reset_index(drop=True)
        )

    def update_latest_bars(
        self,
        symbol: str,
        freq: str,
        start=None,
        adjust: str = "none",
        source: str = "auto",
        force_refresh_latest: bool = False,
        now=None,
    ) -> pd.DataFrame:
        """
        将指定股票和频率自动补齐到当前最新可用 K 线。

        该方法是 get_bars() 的薄封装：只负责确定自动更新区间，
        真正的覆盖判断、缺口拉取、缓存写入和 fetch_log 记录仍由
        get_bars() 完成。

        参数：
        - start：首次初始化、本地无成功缓存时必须提供。
        - force_refresh_latest：重新拉取最近一个周期，用于刷新可能
          发生修订的最新分钟/日/周/月 K 线。
        - now：主要供测试使用；正常调用时不要传入。

        返回：
        - 有更新时：返回本次更新区间的数据。
        - 无需更新时：返回本地最新缓存窗口，不新增 fetch_log。
        """
        symbol = SymbolNormalizer.to_internal(symbol)
        freq = normalize_freq(freq)
        adjust = self._normalize_adjust(adjust)

        latest_end = self._get_auto_latest_end(
            freq=freq,
            now=now,
        )
        latest_cached = self._get_latest_cached_datetime(
            symbol=symbol,
            freq=freq,
            adjust=adjust,
        )

        if latest_cached is None:
            if start is None:
                raise ValueError(
                    "首次执行 update_latest_bars() 时，本地没有成功缓存，"
                    "必须提供 start。"
                )

            update_start = pd.Timestamp(start)

            if not is_minute_freq(freq):
                update_start = update_start.normalize()

            if update_start > latest_end:
                raise ValueError(
                    f"start 晚于当前最新可用时间："
                    f"start={update_start}, latest_end={latest_end}"
                )

            return self.get_bars(
                symbol=symbol,
                freq=freq,
                start=update_start,
                end=latest_end,
                adjust=adjust,
                source=source,
                force_refresh=force_refresh_latest,
            )

        latest_cached = pd.Timestamp(latest_cached)

        if force_refresh_latest:
            update_start = self._get_latest_refresh_start(
                freq=freq,
                latest_datetime=latest_cached,
            )
        else:
            update_start = self._get_next_latest_start(
                freq=freq,
                latest_datetime=latest_cached,
                latest_end=latest_end,
            )

        if update_start is None or update_start > latest_end:
            cached_start = (
                pd.Timestamp(start)
                if start is not None
                else latest_cached
            )
            cached_end = max(latest_cached, latest_end)

            return self._read_cached_bars_window(
                symbol=symbol,
                freq=freq,
                start=cached_start,
                end=cached_end,
                adjust=adjust,
            )

        return self.get_bars(
            symbol=symbol,
            freq=freq,
            start=update_start,
            end=latest_end,
            adjust=adjust,
            source=source,
            force_refresh=force_refresh_latest,
        )


    def _fetch_one_range(
        self,
        source_names: list[str],
        symbol: str,
        freq: str,
        start: pd.Timestamp,
        end: pd.Timestamp,
        adjust: str,
    ) -> tuple[pd.DataFrame, str]:
        errors = []

        for source_name in source_names:
            adapter = self.sources.get(source_name)

            if adapter is None:
                errors.append(f"{source_name}: 未注册")
                continue

            try:
                df = adapter.fetch_bars(
                    symbol=symbol, freq=freq,
                    start=start, end=end, adjust=adjust,
                )

                self.health.mark_success(source_name)

                actual_source = source_name
                if "source" in df.columns and not df.empty:
                    actual_source = str(df["source"].iloc[0])

                return df, actual_source

            except EmptyDataError as exc:
                self.health.mark_empty(source_name)
                self.manifest.record_empty(
                    symbol=symbol, freq=freq, adjust=adjust,
                    source=source_name,
                    requested_start=start, requested_end=end,
                )
                errors.append(f"{source_name}: {exc}")

            except SourceDataQualityError as exc:
                self.health.mark_failure(source_name, exc)
                self.manifest.record_failure(
                    symbol=symbol, freq=freq, adjust=adjust,
                    source=source_name,
                    requested_start=start, requested_end=end,
                    error=exc,
                )
                errors.append(f"{source_name}: 数据质量异常：{exc}")

            except Exception as exc:
                self.health.mark_failure(source_name, exc)
                self.manifest.record_failure(
                    symbol=symbol, freq=freq, adjust=adjust,
                    source=source_name,
                    requested_start=start, requested_end=end,
                    error=exc,
                )
                errors.append(f"{source_name}: {exc}")

        error_text = " | ".join(errors)

        raise DataHubError(
            f"所有数据源均获取失败："
            f"{symbol}, {freq}, {start} ~ {end}；"
            f"{error_text}"
        )

    def _resolve_sources(
        self,
        source: str,
        freq: str,
    ) -> list[str]:
        try:
            source_names = self.router.get_sources(
                freq=freq,
                registered_sources=self.sources.keys(),
                requested_source=source,
            )
        except ValueError as exc:
            raise DataHubError(str(exc)) from exc

        if not source_names:
            details = self.router.rank_details(
                freq=freq,
                registered_sources=self.sources.keys(),
            )

            raise DataHubError(
                f"当前没有可用数据源：freq={freq}；"
                f"路由状态={details}"
            )

        return source_names

    def _build_fetch_ranges(
        self,
        freq,
        start,
        end,
        coverage_start=None,
        coverage_end=None,
        force_refresh: bool = False,
    ):
        """
        统一构建不同频率的待拉取区间。

        - 1d 继续使用已验证通过的 _build_daily_fetch_ranges()
        - 分钟线、周线、月线使用 frequency.py 中的新逻辑
        - force_refresh=True 时整段重拉
        """
        freq = normalize_freq(freq)

        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)

        coverage_start_ts = (
            pd.Timestamp(coverage_start)
            if coverage_start is not None
            else None
        )

        coverage_end_ts = (
            pd.Timestamp(coverage_end)
            if coverage_end is not None
            else None
        )

        if freq == "1d":
            return self._build_daily_fetch_ranges(
                start=start_ts,
                end=end_ts,
                coverage_start=coverage_start_ts,
                coverage_end=coverage_end_ts,
                force_refresh=force_refresh,
            )

        return build_simple_incremental_range(
            freq=freq,
            request_start=start_ts,
            request_end=end_ts,
            coverage_start=coverage_start_ts,
            coverage_end=coverage_end_ts,
            force_refresh=force_refresh,
            trade_calendar=self.trade_calendar,
        )

    def _build_fetch_ranges_from_intervals(
        self,
        freq,
        start,
        end,
        covered_intervals,
        force_refresh: bool = False,
    ):
        """
        基于覆盖区间集合计算真正缺失的 fetch ranges。

        统一走 coverage.py 的区间差集逻辑，不再对日线做特殊分支。
        """
        freq = normalize_freq(freq)

        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)

        if force_refresh:
            return [(start_ts, end_ts)]

        return subtract_covered_intervals(
            request_start=start_ts,
            request_end=end_ts,
            covered_intervals=covered_intervals,
            freq=freq,
        )

    def _get_success_coverage_intervals(
        self,
        symbol,
        freq,
        adjust,
        start,
        end,
    ):
        """
        从 fetch_log 中读取成功请求区间，作为本地已覆盖区间集合。

        这里使用 requested_start / requested_end，而不是 actual_start / actual_end。
        原因：
        - BaoStock 5m 请求 09:30 时，实际第一根 K 线可能是 09:35；
        - 但这不代表 09:30-09:35 没有检查过；
        - 成功请求过的 requested 区间应视为已经覆盖。
        """
        import duckdb

        start_ts = pd.Timestamp(start)
        end_ts = pd.Timestamp(end)

        conn = duckdb.connect(str(self.manifest.duckdb_path))

        sql = """
            SELECT requested_start, requested_end
            FROM data_fetch_log
            WHERE symbol = ?
              AND freq = ?
              AND adjust = ?
              AND status = 'success'
              AND requested_end >= ?
              AND requested_start <= ?
            ORDER BY requested_start
        """

        rows = conn.execute(
            sql,
            [
                symbol,
                freq,
                adjust,
                start_ts,
                end_ts,
            ],
        ).fetchall()

        conn.close()

        return [
            (row[0], row[1])
            for row in rows
            if row[0] is not None and row[1] is not None
        ]

    def _build_daily_fetch_ranges(
        self,
        start: pd.Timestamp,
        end: pd.Timestamp,
        coverage_start: pd.Timestamp | None,
        coverage_end: pd.Timestamp | None,
        force_refresh: bool = False,
    ) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
        """
        基于交易日历计算日线拉取区间。
        """

        start = pd.to_datetime(start).normalize()
        end = pd.to_datetime(end).normalize()

        clipped_range = (
            self.trade_calendar.clip_to_trade_range(
                start=start, end=end,
            )
        )

        if clipped_range is None:
            return []

        trade_start, trade_end = clipped_range

        if force_refresh:
            return [(trade_start, trade_end)]

        if coverage_start is None or coverage_end is None:
            return [(trade_start, trade_end)]

        coverage_start = pd.to_datetime(coverage_start).normalize()
        coverage_end = pd.to_datetime(coverage_end).normalize()

        fetch_ranges: list[tuple[pd.Timestamp, pd.Timestamp]] = []

        if trade_start >= coverage_start and trade_end <= coverage_end:
            return []

        if trade_start < coverage_start:
            left_end = (
                self.trade_calendar
                .previous_trade_day_before(
                    coverage_start,
                    lower_bound=trade_start,
                )
            )

            if left_end is not None and trade_start <= left_end:
                fetch_ranges.append((trade_start, left_end))

        if trade_end > coverage_end:
            right_start = (
                self.trade_calendar
                .next_trade_day_after(
                    coverage_end,
                    upper_bound=trade_end,
                )
            )

            if right_start is not None and right_start <= trade_end:
                fetch_ranges.append((right_start, trade_end))

        return fetch_ranges

    @staticmethod
    def _normalize_freq(freq: str) -> str:
        normalized = AKShareSource.normalize_freq(freq)
        valid_freqs = {"1m", "5m", "15m", "30m", "60m", "1d", "1w", "1mo"}
        if normalized not in valid_freqs:
            raise ValueError(f"不支持的周期: {normalized}")
        return normalized

    @staticmethod
    def _normalize_adjust(adjust: str) -> str:
        return AKShareSource.normalize_adjust(adjust)

    @staticmethod
    def _empty_bars() -> pd.DataFrame:
        return pd.DataFrame({
            "symbol": pd.Series(dtype="string"),
            "market": pd.Series(dtype="string"),
            "datetime": pd.Series(dtype="datetime64[ns]"),
            "freq": pd.Series(dtype="string"),
            "open": pd.Series(dtype="float64"),
            "high": pd.Series(dtype="float64"),
            "low": pd.Series(dtype="float64"),
            "close": pd.Series(dtype="float64"),
            "volume": pd.Series(dtype="int64"),
            "amount": pd.Series(dtype="float64"),
            "source": pd.Series(dtype="string"),
            "adjust": pd.Series(dtype="string"),
        })


    # ------------------------------------------------------------------
    # Daily Bars convenience API
    # ------------------------------------------------------------------
    @staticmethod
    def _adjustflag_to_adjust(adjustflag: str | int | None) -> str:
        mapping = {"1": "hfq", "2": "qfq", "3": "none"}
        value = "3" if adjustflag is None else str(adjustflag).strip()
        if value not in mapping:
            raise ValueError("adjustflag must be one of '1', '2', '3'")
        return mapping[value]

    def update_daily_bars(
        self,
        symbol: str,
        start=None,
        end=None,
        *,
        start_date=None,
        end_date=None,
        adjustflag: str = "3",
        source: str = "auto",
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """Fetch and cache one daily-bar range through the existing DataHub path."""
        start = start if start is not None else start_date
        end = end if end is not None else end_date
        if start is None or end is None:
            raise ValueError("start/end (or start_date/end_date) are required")
        return self.get_bars(
            symbol=symbol,
            freq="1d",
            start=start,
            end=end,
            adjust=self._adjustflag_to_adjust(adjustflag),
            source=source,
            force_refresh=force_refresh,
        )

    def load_daily_bars(
        self,
        symbol: str,
        start=None,
        end=None,
        *,
        start_date=None,
        end_date=None,
        adjustflag: str = "3",
        source: str | None = None,
    ) -> pd.DataFrame:
        """Read already cached Daily Bars without triggering a provider request."""
        start = start if start is not None else start_date
        end = end if end is not None else end_date
        return self.storage.read_bars(
            symbol=symbol,
            freq="1d",
            start=start,
            end=end,
            adjust=self._adjustflag_to_adjust(adjustflag),
            source=source,
            layer="processed",
        )

    def get_daily_bar_quality(
        self,
        symbol: str,
        start,
        end,
        *,
        adjustflag: str = "3",
        expected_trade_dates=None,
    ) -> dict:
        from src.daily_bar_service import evaluate_daily_bar_quality

        bars = self.load_daily_bars(
            symbol=symbol,
            start=start,
            end=end,
            adjustflag=adjustflag,
        ).copy()
        if "datetime" in bars.columns and "trade_date" not in bars.columns:
            bars["trade_date"] = pd.to_datetime(bars["datetime"], errors="coerce")
        return evaluate_daily_bar_quality(
            bars,
            symbol=symbol,
            start=start,
            end=end,
            adjustflag=str(adjustflag),
            expected_trade_dates=expected_trade_dates,
        )

    def batch_update_daily_bars(
        self,
        symbols,
        start_date,
        end_date,
        *,
        batch_size: int = 100,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.0,
        rate_limit_seconds: float = 0.0,
        dry_run: bool = False,
        stop_on_error: bool = False,
        report_json=None,
    ) -> dict:
        from src.daily_bar_batch_update import (
            make_datahub_daily_bar_update_func,
            run_daily_bar_batch_update,
            write_daily_bar_batch_update_report,
        )

        report = run_daily_bar_batch_update(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            update_func=make_datahub_daily_bar_update_func(self),
            batch_size=batch_size,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            rate_limit_seconds=rate_limit_seconds,
            dry_run=dry_run,
            stop_on_error=stop_on_error,
        )
        if report_json:
            report["report_json"] = write_daily_bar_batch_update_report(
                report, report_json
            )
        return report

    @staticmethod
    def adjust_daily_bars(bars: pd.DataFrame, *, adjust="qfq", keep_raw=False):
        from src.daily_bar_adjustment import apply_daily_bar_adjustment

        return apply_daily_bar_adjustment(
            bars, adjust=adjust, keep_raw=keep_raw
        )


    def _ensure_sector_manager(self) -> SectorManager:
        """惰性创建通达信板块管理器。"""
        if self.sector_manager is None:
            self.sector_manager = SectorManager.from_datahub(self)
        return self.sector_manager

    def _ensure_industry_sector_manager(self) -> SectorManager:
        """惰性创建行业板块管理器（AKShare）。"""
        if self._industry_sector_manager is None:
            duckdb_path = getattr(
                self.manifest,
                "duckdb_path",
                getattr(self.storage, "duckdb_path", None),
            )
            if duckdb_path is None:
                raise ValueError("无法确定板块缓存使用的 DuckDB 路径")
            from src.sector_store import SectorStore
            from src.sector import SectorManager as SM
            store = SectorStore(duckdb_path=duckdb_path)
            provider = AkshareIndustrySectorProvider()
            self._industry_sector_manager = SM(store=store, provider=provider)
        return self._industry_sector_manager

    def _get_sector_manager_for_sector_type(
        self,
        sector_type: str | None,
    ) -> SectorManager:
        """按板块类型路由到正确的 Provider。"""
        if sector_type is None:
            return self._ensure_sector_manager()
        normalized = sector_type.strip().lower()
        industry_aliases = {"industry", "hy", "行业", "行业板块"}
        if normalized in industry_aliases:
            return self._ensure_industry_sector_manager()
        return self._ensure_sector_manager()

    def refresh_sectors(
        self,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        """
        强制刷新板块快照。

        concept / style / index / default -> TDX
        industry / hy / 行业 / 行业板块 -> AKShare
        """
        return self._get_sector_manager_for_sector_type(
            sector_type,
        ).refresh(sector_type=sector_type)

    def get_sector_list(
        self,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        """返回板块列表及成员数量。"""
        return self._get_sector_manager_for_sector_type(
            sector_type,
        ).get_sector_list(
            sector_type=sector_type,
            refresh=refresh,
        )

    def get_sector_members(
        self,
        sector,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        """按板块代码或板块名称返回成分股。"""
        return self._get_sector_manager_for_sector_type(
            sector_type,
        ).get_sector_members(
            sector=sector,
            sector_type=sector_type,
            refresh=refresh,
        )

    def get_stock_sectors(
        self,
        symbol: str,
        sector_type: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        """返回一只股票所属板块。"""
        return self._get_sector_manager_for_sector_type(
            sector_type,
        ).get_stock_sectors(
            symbol=symbol,
            sector_type=sector_type,
            refresh=refresh,
        )

    def get_manifest(self) -> pd.DataFrame:
        return self.manifest.manifest_df()

    def get_fetch_log(self, limit: int = 100) -> pd.DataFrame:
        return self.manifest.fetch_log_df(limit=limit)

    def get_source_health(self) -> pd.DataFrame:
        rows = self.health.snapshot()

        if not rows:
            return pd.DataFrame()

        return (
            pd.DataFrame(rows)
            .sort_values("source")
            .reset_index(drop=True)
        )

    def get_route_details(self, freq: str) -> pd.DataFrame:
        freq = normalize_freq(freq)

        rows = self.router.rank_details(
            freq=freq,
            registered_sources=self.sources.keys(),
        )

        return pd.DataFrame(rows)


    def _ensure_storage_bar_columns(
        self,
        frame: pd.DataFrame,
        *,
        symbol: str,
        frequency: str,
        adjust: str,
    ) -> pd.DataFrame:
        """Ensure all BAR_COLUMNS fields are present before save_bars."""
        result = frame.copy()

        if "market" not in result.columns:
            try:
                result["market"] = SymbolNormalizer.get_market(symbol)
            except Exception:
                result["market"] = ""

        if "freq" not in result.columns:
            result["freq"] = frequency

        if "adjust" not in result.columns:
            result["adjust"] = adjust

        return result

    def _get_minute_bars_v1(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: str = "auto",
        adjust: object | None = None,
        force_refresh: bool = False,
        refresh_bars: int = 3,
        now: object | None = None,
    ) -> pd.DataFrame:
        """Minute bar Provider -> Cache -> Incremental loop entry."""
        if now is None:
            now = pd.Timestamp.now()

        result = update_minute_bar_cache(
            symbol=symbol,
            frequency=frequency,
            start=start,
            end=end,
            source=source,
            adjust=adjust,
            now=now,
            force_refresh=force_refresh,
            refresh_bars=refresh_bars,
            read_cached=self._read_minute_bar_cache,
            write_cached=self._write_minute_bar_cache,
            fetch_remote=self._fetch_minute_bars_from_router,
            is_trade_day=self._is_trade_day,
        )

        return result.data

    def _fetch_minute_bars_from_router(
        self,
        *,
        symbol: str,
        frequency: str,
        start: object,
        end: object,
        source: str,
        adjust: str,
    ) -> pd.DataFrame:
        """Fetch minute bars via BarProviderRouter or legacy routing."""
        provider_adjust = None if adjust == "none" else adjust
        if self.bar_provider_router is not None:
            return self.bar_provider_router.get_bars(
                symbol=symbol, frequency=frequency,
                start=start, end=end,
                source=source, adjust=provider_adjust,
            )
        # Fallback to legacy routing for tests without router
        return self._get_bars_legacy(
            symbol=symbol, frequency=frequency,
            start=start, end=end,
            adjust=provider_adjust, source=source,
            force_refresh=False, update_latest=False,
        )


    def _is_trade_day(self, day) -> bool:
        """Must use existing TradeCalendar, not just weekday check."""
        value = self.trade_calendar.is_trade_day(pd.Timestamp(day))
        return bool(value)

    def _read_minute_bar_cache(
        self, key, start: pd.Timestamp, end: pd.Timestamp
    ) -> pd.DataFrame:
        # auto can reuse data from any provider that has been cached
        # akshare needs to be compatible with historical cache source labels
        if key.source in {"auto", "akshare", "free_stockdb"}:
            storage_source = None
        else:
            storage_source = key.source

        frame = self.storage.read_bars(
            symbol=key.symbol,
            freq=key.frequency,
            source=storage_source,
            adjust=key.adjust,
            start=start,
            end=end,
        )

        if frame is None or frame.empty:
            return frame

        if key.source == "akshare":
            valid_sources = {
                "akshare",
                "akshare_em",
                "akshare_tx",
            }

            frame = frame[
                frame["source"].astype(str).isin(valid_sources)
            ].copy()

        elif key.source == "free_stockdb":
            valid_sources = {"free_stockdb"}

            frame = frame[
                frame["source"].astype(str).isin(valid_sources)
            ].copy()

        return (
            frame.sort_values("datetime")
            .drop_duplicates(
                subset=[
                    "symbol",
                    "freq",
                    "adjust",
                    "source",
                    "datetime",
                ],
                keep="last",
            )
            .reset_index(drop=True)
        )


    def _write_minute_bar_cache(
        self, key, frame: pd.DataFrame
    ) -> None:
        if frame.empty:
            return

        frame = self._ensure_storage_bar_columns(
            frame,
            symbol=key.symbol,
            frequency=str(key.frequency),
            adjust=str(key.adjust) if key.adjust is not None else "none",
        )

        self.storage.save_bars(
            frame,
            layer="processed",
        )

    def repair_minute_bars(
        self,
        *,
        symbol,
        frequency,
        start,
        end,
        source="akshare",
        adjust=None,
    ):
        """Repair a minute bar partition by detecting gaps and refetching."""
        key = make_minute_bar_cache_key(
            symbol=symbol,
            frequency=frequency,
            source=source,
            adjust=adjust,
        )
        return repair_minute_bar_partition(
            store=self.minute_bar_store,
            key=key,
            start=start,
            end=end,
            fetch_remote=self._fetch_minute_bars_from_router,
            is_trade_day=self._is_trade_day,
        )


    def backfill_minute_bars(
        self,
        *,
        symbols,
        frequency,
        start,
        end,
        source="auto",
        adjust=None,
        job_id=None,
        max_attempts=3,
        retry_backoff_seconds=0.0,
        continue_on_error=True,
        force=False,
        dry_run=False,
    ):
        """Batch backfill minute bars with breakpoint resume support."""
        tasks = build_minute_bar_backfill_plan(
            symbols=symbols,
            frequency=frequency,
            start=start,
            end=end,
            source=source,
            adjust=adjust,
            is_trade_day=self._is_trade_day,
        )

        if job_id is None:
            job_id = make_backfill_job_id(
                symbols=symbols,
                frequency=frequency,
                start=start,
                end=end,
                source=source,
                adjust=adjust,
            )

        job_root = self._minute_bar_job_root()

        job_store = MinuteBarJobStore(job_root, job_id)

        def run_update(
            *, symbol, frequency, start, end, source, adjust
        ):
            return self._get_minute_bars_v1(
                symbol=symbol,
                frequency=frequency,
                start=start,
                end=end,
                source=source,
                adjust=adjust,
                force_refresh=force,
            )

        return execute_minute_bar_backfill(
            tasks=tasks,
            job_store=job_store,
            run_update=run_update,
            max_attempts=max_attempts,
            retry_backoff_seconds=retry_backoff_seconds,
            continue_on_error=continue_on_error,
            force=force,
            dry_run=dry_run,
        )

    @property
    def _minute_bar_job_root(self):
        return Path(self.storage.processed_dir) / "minute_bar_jobs"

    def _get_minute_bar_job_store(self, job_id):
        return MinuteBarJobStore(
            self._minute_bar_job_root(), job_id
        )

    def list_minute_bar_backfill_jobs(self, *, strict=True):
        """List all minute-bar backfill jobs."""
        return list_minute_bar_jobs(
            self._minute_bar_job_root(), strict=strict
        )

    def get_minute_bar_backfill_job(self, job_id):
        """Summarize a single minute-bar backfill job."""
        job_store = self._get_minute_bar_job_store(job_id)
        return summarize_minute_bar_job(job_store)

    def get_minute_bar_backfill_tasks(
        self, job_id, *, statuses=None
    ):
        """Select tasks from a job by status."""
        job_store = self._get_minute_bar_job_store(job_id)
        return select_minute_bar_job_tasks(
            job_store, statuses=statuses
        )

    def retry_minute_bar_backfill_job(
        self,
        job_id,
        *,
        retry_statuses=("failed",),
        max_attempts=3,
        retry_backoff_seconds=0.0,
        continue_on_error=True,
        recover_stale_running=True,
        stale_after_seconds=3600.0,
        dry_run=False,
    ):
        """Retry failed/stale tasks in a minute-bar backfill job."""
        job_store = self._get_minute_bar_job_store(job_id)
        if not job_store.state_file.exists():
            raise FileNotFoundError(
                f"Minute-bar backfill job does not exist: {job_id}"
            )

        def run_update(
            *, symbol, frequency, start, end, source, adjust
        ):
            return self._get_minute_bars_v1(
                symbol=symbol,
                frequency=frequency,
                start=start,
                end=end,
                source=source,
                adjust=adjust,
                force_refresh=True,
            )

        return retry_minute_bar_job(
            job_store=job_store,
            run_update=run_update,
            retry_statuses=retry_statuses,
            max_attempts=max_attempts,
            retry_backoff_seconds=retry_backoff_seconds,
            continue_on_error=continue_on_error,
            recover_stale_running=recover_stale_running,
            stale_after_seconds=stale_after_seconds,
            dry_run=dry_run,
        )

    def export_minute_bar_backfill_job(
        self, job_id, output_file=None
    ):
        """Export a minute-bar backfill job audit CSV."""
        job_store = self._get_minute_bar_job_store(job_id)
        if not job_store.state_file.exists():
            raise FileNotFoundError(
                f"Minute-bar backfill job does not exist: {job_id}"
            )
        if output_file is None:
            output_file = (
                self._minute_bar_job_root()
                / "reports"
                / f"{job_store.job_id}.csv"
            )
        return export_minute_bar_job_csv(job_store, output_file)

    @property
    def _minute_bar_storage_root(self):
        """Get minute-bar Parquet storage root."""
        for attr_name in (
            "root",
            "base_dir",
            "storage_dir",
            "data_dir",
        ):
            value = getattr(
                self.minute_bar_store,
                attr_name,
                None,
            )
            if value is not None:
                return Path(value)
        return (
            Path(self.storage.processed_dir)
            / "minute_bars"
        )

    def audit_minute_bar_storage(
        self,
        *,
        verify_parquet=True,
        required_columns=(
            "datetime",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ),
    ):
        """Audit all minute-bar Parquet partitions."""
        from src.minute_bar_storage_audit import (
            audit_minute_bar_storage as _audit,
        )
        return _audit(
            self._minute_bar_storage_root(),
            verify_parquet=verify_parquet,
            required_columns=required_columns,
        )

    def reconcile_minute_bar_backfill_job(
        self,
        job_id,
        *,
        repair_job_status=False,
    ):
        """Reconcile backfill job status with actual Parquet data."""
        job_store = self._get_minute_bar_job_store(job_id)
        if not job_store.state_file.exists():
            raise FileNotFoundError(
                f"Minute-bar backfill job does not exist: {job_id}"
            )
        return reconcile_minute_bar_job(
            job_store=job_store,
            storage_root=self._minute_bar_storage_root(),
            repair_job_status=repair_job_status,
        )

    def maintain_minute_bar_storage(
        self,
        *,
        stale_after_seconds=86400.0,
        dry_run=True,
        remove_temp_files=True,
        remove_lock_files=True,
        quarantine_corrupt=False,
        quarantine_root=None,
    ):
        """Clean up stale temp/lock files and quarantine corrupt Parquet."""
        audit = self.audit_minute_bar_storage(
            verify_parquet=True,
        )
        return maintain_minute_bar_storage(
            self._minute_bar_storage_root(),
            stale_after_seconds=stale_after_seconds,
            dry_run=dry_run,
            remove_temp_files=remove_temp_files,
            remove_lock_files=remove_lock_files,
            quarantine_corrupt=quarantine_corrupt,
            quarantine_root=quarantine_root,
            audit=audit,
        )

    def export_minute_bar_storage_audit(
        self,
        output_file=None,
        *,
        verify_parquet=True,
    ):
        """Export minute-bar storage audit CSV."""
        audit = self.audit_minute_bar_storage(
            verify_parquet=verify_parquet,
        )
        if output_file is None:
            output_file = (
                self._minute_bar_job_root()
                / "reports"
                / "minute_bar_storage_audit.csv"
            )
        return export_minute_bar_storage_audit_csv(
            audit, output_file
        )


    @property
    def _minute_bar_health_root(self):
        return Path(self.storage.processed_dir) / "minute_bars"

    def _discover_minute_bar_job_ids(self):
        """发现分钟线回填作业根目录下的有效作业。"""
        root = self._minute_bar_job_root()
        if not root.exists():
            return ()
        job_ids = []
        for path in sorted(root.iterdir()):
            if not path.is_dir():
                continue
            job_id = path.name
            try:
                store = self._get_minute_bar_job_store(job_id)
            except Exception:
                continue
            state_file = getattr(store, "state_file", None)
            if state_file is not None and Path(state_file).is_file():
                job_ids.append(job_id)
        return tuple(job_ids)

    def run_minute_bar_health_check(
        self, *,
        job_ids=None, include_all_jobs=True,
        repair_job_status=False,
        include_maintenance_preview=True,
        stale_after_seconds=86400.0,
        verify_parquet=True,
        fail_on_degraded_partitions=False,
        fail_on_job_warnings=False,
        fail_on_maintenance_actions=False,
        require_at_least_one_partition=False,
    ):
        """执行分钟线统一健康检查。默认只读。"""
        if job_ids is None:
            effective_job_ids = (
                self._discover_minute_bar_job_ids()
                if include_all_jobs else ()
            )
        else:
            effective_job_ids = tuple(dict.fromkeys(
                str(j).strip() for j in job_ids if str(j).strip()
            ))
        policy = MinuteBarHealthPolicy(
            fail_on_degraded_partitions=fail_on_degraded_partitions,
            fail_on_job_warnings=fail_on_job_warnings,
            fail_on_maintenance_actions=fail_on_maintenance_actions,
            require_at_least_one_partition=require_at_least_one_partition,
        )
        return build_minute_bar_health_report(
            storage_root=self._minute_bar_storage_root(),
            job_ids=effective_job_ids,
            job_store_factory=self._get_minute_bar_job_store,
            policy=policy,
            repair_job_status=repair_job_status,
            include_maintenance_preview=include_maintenance_preview,
            stale_after_seconds=stale_after_seconds,
            verify_parquet=verify_parquet,
        )

    def export_minute_bar_health_report(
        self, output_file=None, *,
        job_ids=None, include_all_jobs=True,
        repair_job_status=False,
        include_maintenance_preview=True,
        stale_after_seconds=86400.0,
        verify_parquet=True,
        fail_on_degraded_partitions=False,
        fail_on_job_warnings=False,
        fail_on_maintenance_actions=False,
        require_at_least_one_partition=False,
    ):
        """执行健康检查并导出 JSON 报告。"""
        report = self.run_minute_bar_health_check(
            job_ids=job_ids, include_all_jobs=include_all_jobs,
            repair_job_status=repair_job_status,
            include_maintenance_preview=include_maintenance_preview,
            stale_after_seconds=stale_after_seconds,
            verify_parquet=verify_parquet,
            fail_on_degraded_partitions=fail_on_degraded_partitions,
            fail_on_job_warnings=fail_on_job_warnings,
            fail_on_maintenance_actions=fail_on_maintenance_actions,
            require_at_least_one_partition=require_at_least_one_partition,
        )
        if output_file is None:
            output_file = (
                self._minute_bar_job_root()
                / "reports"
                / "minute_bar_health_report.json"
            )
        return export_minute_bar_health_report_json(report, output_file)

    def format_minute_bar_health_report(
        self, report=None, **health_check_kwargs
    ):
        """返回终端/CI 可读的健康报告文本。"""
        if report is None:
            report = self.run_minute_bar_health_check(**health_check_kwargs)
        return format_health_report(report)
    def close_bar_provider_router(self) -> None:
        router = getattr(self, '_bar_provider_router', None)
        if router is None:
            return
        close = getattr(router, 'close', None)
        if callable(close):
            close()

    def close(self):
        if hasattr(self, "sector_manager") and self.sector_manager is not None:
            self.sector_manager.close()

        if hasattr(self, "_industry_sector_manager") and self._industry_sector_manager is not None:
            self._industry_sector_manager.close()

        if hasattr(self, "_bar_provider_router") and self._bar_provider_router is not None:
            close = getattr(self._bar_provider_router, "close", None)
            if callable(close):
                close()

        if hasattr(self, "baostock_client"):
            self.baostock_client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()




