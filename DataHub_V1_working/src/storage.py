# src/storage.py

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.config import PROCESSED_DIR, RAW_DIR, DUCKDB_PATH
from src.schemas import BAR_COLUMNS, BAR_SCHEMA
from src.symbols import SymbolNormalizer


class StorageManager:
    """
    负责：
    1. 标准 K线数据保存为 Parquet
    2. 从 Parquet 读取标准 K线数据
    3. DuckDB 查询入口

    默认：
    processed 层用于策略读取。
    raw 层用于保留原始源数据。
    """

    def __init__(
        self,
        processed_dir: Path = PROCESSED_DIR,
        raw_dir: Path = RAW_DIR,
        duckdb_path: Path = DUCKDB_PATH,
    ):
        self.processed_dir = Path(processed_dir)
        self.raw_dir = Path(raw_dir)
        self.duckdb_path = Path(duckdb_path)

        self.processed_dir.mkdir(parents=True, exist_ok=True)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)

    def _bars_root(self, layer: str = "processed") -> Path:
        if layer == "processed":
            return self.processed_dir / "bars"

        if layer == "raw":
            return self.raw_dir / "bars"

        raise ValueError(f"未知数据层: {layer}")

    def _bar_partition_dir(
        self,
        symbol: str,
        freq: str,
        adjust: str,
        source: str,
        layer: str = "processed",
    ) -> Path:
        symbol = SymbolNormalizer.to_internal(symbol)

        return (
            self._bars_root(layer)
            / f"freq={freq}"
            / f"symbol={symbol}"
            / f"adjust={adjust}"
            / f"source={source}"
        )

    def _normalize_before_save(self, df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            raise ValueError("不能保存空 DataFrame")

        missing = set(BAR_COLUMNS) - set(df.columns)
        if missing:
            raise ValueError(f"保存前缺少字段: {missing}")

        result = df[BAR_COLUMNS].copy()

        result["datetime"] = pd.to_datetime(result["datetime"])

        for col in ["open", "high", "low", "close"]:
            result[col] = pd.to_numeric(result[col], errors="coerce").astype("float64")

        result["volume"] = pd.to_numeric(result["volume"], errors="coerce").fillna(0).astype("int64")
        result["amount"] = pd.to_numeric(result["amount"], errors="coerce").astype("float64")

        for col in ["symbol", "market", "freq", "source", "adjust"]:
            result[col] = result[col].astype(str)

        result = result.sort_values("datetime").reset_index(drop=True)

        return result

    def save_bars(
        self,
        df: pd.DataFrame,
        layer: str = "processed",
        deduplicate: bool = True,
    ) -> list[Path]:
        """
        保存标准 K线数据。

        分区方式：
        data/processed/bars/
            freq=1m/
                symbol=000001.SZ/
                    adjust=none/
                        source=akshare/
                            part-2026-06.parquet

        如果同一个 month 文件已存在，会读取旧文件、合并、去重后再写回。
        """

        df = self._normalize_before_save(df)

        saved_paths: list[Path] = []

        group_keys = ["symbol", "freq", "adjust", "source"]
        for (symbol, freq, adjust, source), group in df.groupby(group_keys):
            group = group.copy()
            group["year_month"] = group["datetime"].dt.strftime("%Y-%m")

            partition_dir = self._bar_partition_dir(
                symbol=symbol,
                freq=freq,
                adjust=adjust,
                source=source,
                layer=layer,
            )

            partition_dir.mkdir(parents=True, exist_ok=True)

            for year_month, month_df in group.groupby("year_month"):
                month_df = month_df.drop(columns=["year_month"]).copy()
                file_path = partition_dir / f"part-{year_month}.parquet"

                if file_path.exists():
                    old_df = pd.read_parquet(file_path)
                    combined = pd.concat([old_df, month_df], ignore_index=True)
                else:
                    combined = month_df

                if deduplicate:
                    combined = (
                        combined
                        .sort_values("datetime")
                        .drop_duplicates(
                            subset=["symbol", "freq", "adjust", "source", "datetime"],
                            keep="last",
                        )
                        .reset_index(drop=True)
                    )

                combined = combined[BAR_COLUMNS].copy()

                table = pa.Table.from_pandas(
                    combined,
                    schema=BAR_SCHEMA,
                    preserve_index=False,
                )

                pq.write_table(table, file_path)
                saved_paths.append(file_path)

        return saved_paths

    def save_bars_batch(
        self,
        dfs: Iterable[pd.DataFrame],
        layer: str = "processed",
    ) -> list[Path]:
        saved: list[Path] = []

        for df in dfs:
            if df is None or df.empty:
                continue

            saved.extend(self.save_bars(df, layer=layer))

        return saved

    def read_bars(
        self,
        symbol: str,
        freq: str,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
        adjust: str = "none",
        source: str | None = None,
        layer: str = "processed",
    ) -> pd.DataFrame:
        """
        从 Parquet 读取标准 K线数据。

        source=None 时，读取该 symbol/freq/adjust 下所有 source。
        第一版通常只会有 akshare。
        """

        symbol = SymbolNormalizer.to_internal(symbol)

        base_dir = (
            self._bars_root(layer)
            / f"freq={freq}"
            / f"symbol={symbol}"
            / f"adjust={adjust}"
        )

        if source:
            search_dir = base_dir / f"source={source}"
        else:
            search_dir = base_dir

        if not search_dir.exists():
            return pd.DataFrame(columns=BAR_COLUMNS)

        files = list(search_dir.rglob("*.parquet"))
        if not files:
            return pd.DataFrame(columns=BAR_COLUMNS)

        frames = []
        for file in files:
            frames.append(pd.read_parquet(file))

        df = pd.concat(frames, ignore_index=True)
        df["datetime"] = pd.to_datetime(df["datetime"])

        if start is not None:
            start_ts = pd.to_datetime(start)
            df = df[df["datetime"] >= start_ts]

        if end is not None:
            end_ts = pd.to_datetime(end)
            df = df[df["datetime"] <= end_ts]

        df = (
            df[BAR_COLUMNS]
            .sort_values("datetime")
            .drop_duplicates(
                subset=["symbol", "freq", "adjust", "source", "datetime"],
                keep="last",
            )
            .reset_index(drop=True)
        )

        return df

    def query(self, sql: str) -> pd.DataFrame:
        """
        DuckDB 查询入口。
        主要用于后续查询 manifest、fetch log 或直接扫 parquet。
        """

        with duckdb.connect(str(self.duckdb_path)) as conn:
            return conn.execute(sql).fetchdf()

    def bars_glob_path(
        self,
        freq: str = "*",
        symbol: str = "*",
        adjust: str = "*",
        source: str = "*",
        layer: str = "processed",
    ) -> str:
        """
        返回 DuckDB 可读的 parquet glob 路径。
        """

        root = self._bars_root(layer)

        path = (
            root
            / f"freq={freq}"
            / f"symbol={symbol}"
            / f"adjust={adjust}"
            / f"source={source}"
            / "*.parquet"
        )

        return str(path).replace("\\", "/")

