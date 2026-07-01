# src/manifest.py

from __future__ import annotations

import uuid
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DUCKDB_PATH
from src.symbols import SymbolNormalizer


class ManifestManager:
    """
    管理：
    1. data_manifest：本地已经有哪些数据
    2. data_fetch_log：每次数据拉取记录
    3. 缺失区间计算
    """

    def __init__(self, duckdb_path: Path = DUCKDB_PATH):
        self.duckdb_path = Path(duckdb_path)
        self.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_tables()

    def connect(self):
        return duckdb.connect(str(self.duckdb_path))

    def init_tables(self):
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS data_manifest (
                    symbol VARCHAR,
                    freq VARCHAR,
                    adjust VARCHAR,
                    source VARCHAR,
                    start_time TIMESTAMP,
                    end_time TIMESTAMP,
                    row_count INTEGER,
                    file_path VARCHAR,
                    last_updated TIMESTAMP,
                    data_layer VARCHAR,
                    PRIMARY KEY (
                        symbol,
                        freq,
                        adjust,
                        source,
                        start_time,
                        end_time,
                        data_layer
                    )
                );
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS data_fetch_log (
                    fetch_id VARCHAR,
                    symbol VARCHAR,
                    freq VARCHAR,
                    adjust VARCHAR,
                    source VARCHAR,
                    requested_start TIMESTAMP,
                    requested_end TIMESTAMP,
                    actual_start TIMESTAMP,
                    actual_end TIMESTAMP,
                    row_count INTEGER,
                    status VARCHAR,
                    error_message VARCHAR,
                    created_at TIMESTAMP
                );
                """
            )

    def get_existing_ranges(
        self,
        symbol: str,
        freq: str,
        adjust: str = "none",
        source: str | None = None,
        data_layer: str = "processed",
    ) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
        """
        查询本地已有数据区间。
        """

        symbol = SymbolNormalizer.to_internal(symbol)

        params = [symbol, freq, adjust, data_layer]

        sql = """
            SELECT start_time, end_time
            FROM data_manifest
            WHERE symbol = ?
              AND freq = ?
              AND adjust = ?
              AND data_layer = ?
        """

        if source is not None:
            sql += " AND source = ?"
            params.append(source)

        sql += " ORDER BY start_time"

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        ranges = []
        for start_time, end_time in rows:
            ranges.append((pd.to_datetime(start_time), pd.to_datetime(end_time)))

        return self._merge_ranges(ranges)

    def get_missing_ranges(
        self,
        symbol: str,
        freq: str,
        start: str | pd.Timestamp,
        end: str | pd.Timestamp,
        adjust: str = "none",
        source: str | None = None,
        data_layer: str = "processed",
    ) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
        """
        根据 manifest 计算缺失区间。

        说明：
        这里按闭区间思路处理。
        即使边界有少量重复，storage.py 会按 datetime 去重。
        """

        request_start = pd.to_datetime(start)
        request_end = pd.to_datetime(end)

        if request_start > request_end:
            raise ValueError(f"start 不能大于 end: {start} > {end}")

        existing = self.get_existing_ranges(
            symbol=symbol,
            freq=freq,
            adjust=adjust,
            source=source,
            data_layer=data_layer,
        )

        if not existing:
            return [(request_start, request_end)]

        missing: list[tuple[pd.Timestamp, pd.Timestamp]] = []
        cursor = request_start

        for local_start, local_end in existing:
            if local_end < request_start:
                continue

            if local_start > request_end:
                break

            if local_start > cursor:
                missing.append((cursor, min(local_start, request_end)))

            if local_end > cursor:
                cursor = local_end

            if cursor >= request_end:
                break

        if cursor < request_end:
            missing.append((cursor, request_end))

        return missing

    def _merge_ranges(
        self,
        ranges: list[tuple[pd.Timestamp, pd.Timestamp]],
    ) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
        """
        合并重叠区间。
        """

        if not ranges:
            return []

        ranges = sorted(ranges, key=lambda x: x[0])
        merged = [ranges[0]]

        for start, end in ranges[1:]:
            last_start, last_end = merged[-1]

            if start <= last_end:
                merged[-1] = (last_start, max(last_end, end))
            else:
                merged.append((start, end))

        return merged

    def record_success(
        self,
        symbol: str,
        freq: str,
        adjust: str,
        source: str,
        requested_start,
        requested_end,
        actual_start,
        actual_end,
        row_count: int,
        file_path: str = "",
        data_layer: str = "processed",
    ):
        """
        记录成功拉取。
        同时写 data_manifest 和 data_fetch_log。
        """

        symbol = SymbolNormalizer.to_internal(symbol)

        requested_start = pd.to_datetime(requested_start)
        requested_end = pd.to_datetime(requested_end)
        actual_start = pd.to_datetime(actual_start)
        actual_end = pd.to_datetime(actual_end)
        now = pd.Timestamp.now()

        fetch_id = str(uuid.uuid4())

        with self.connect() as conn:
            # 避免重复 manifest 记录
            conn.execute(
                """
                DELETE FROM data_manifest
                WHERE symbol = ?
                  AND freq = ?
                  AND adjust = ?
                  AND source = ?
                  AND start_time = ?
                  AND end_time = ?
                  AND data_layer = ?
                """,
                [
                    symbol,
                    freq,
                    adjust,
                    source,
                    actual_start,
                    actual_end,
                    data_layer,
                ],
            )

            conn.execute(
                """
                INSERT INTO data_manifest (
                    symbol,
                    freq,
                    adjust,
                    source,
                    start_time,
                    end_time,
                    row_count,
                    file_path,
                    last_updated,
                    data_layer
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    symbol,
                    freq,
                    adjust,
                    source,
                    actual_start,
                    actual_end,
                    int(row_count),
                    file_path,
                    now,
                    data_layer,
                ],
            )

            conn.execute(
                """
                INSERT INTO data_fetch_log (
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    requested_start,
                    requested_end,
                    actual_start,
                    actual_end,
                    row_count,
                    status,
                    error_message,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    requested_start,
                    requested_end,
                    actual_start,
                    actual_end,
                    int(row_count),
                    "success",
                    "",
                    now,
                ],
            )

    def record_failure(
        self,
        symbol: str,
        freq: str,
        adjust: str,
        source: str,
        requested_start,
        requested_end,
        error,
    ):
        """
        记录失败拉取。
        """

        symbol = SymbolNormalizer.to_internal(symbol)

        now = pd.Timestamp.now()
        fetch_id = str(uuid.uuid4())

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO data_fetch_log (
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    requested_start,
                    requested_end,
                    actual_start,
                    actual_end,
                    row_count,
                    status,
                    error_message,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    pd.to_datetime(requested_start),
                    pd.to_datetime(requested_end),
                    None,
                    None,
                    0,
                    "failed",
                    str(error),
                    now,
                ],
            )

    def record_empty(
        self,
        symbol: str,
        freq: str,
        adjust: str,
        source: str,
        requested_start,
        requested_end,
    ):
        """
        记录返回空数据。
        """

        symbol = SymbolNormalizer.to_internal(symbol)

        now = pd.Timestamp.now()
        fetch_id = str(uuid.uuid4())

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO data_fetch_log (
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    requested_start,
                    requested_end,
                    actual_start,
                    actual_end,
                    row_count,
                    status,
                    error_message,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    fetch_id,
                    symbol,
                    freq,
                    adjust,
                    source,
                    pd.to_datetime(requested_start),
                    pd.to_datetime(requested_end),
                    None,
                    None,
                    0,
                    "empty",
                    "",
                    now,
                ],
            )

    def manifest_df(self) -> pd.DataFrame:
        with self.connect() as conn:
            return conn.execute(
                """
                SELECT *
                FROM data_manifest
                ORDER BY symbol, freq, adjust, source, start_time
                """
            ).fetchdf()

    def fetch_log_df(self, limit: int = 100) -> pd.DataFrame:
        with self.connect() as conn:
            return conn.execute(
                """
                SELECT *
                FROM data_fetch_log
                ORDER BY created_at DESC
                LIMIT ?
                """,
                [limit],
            ).fetchdf()
