# src/sector_store.py

from __future__ import annotations

import uuid
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DUCKDB_PATH
from src.schemas import SECTOR_LIST_COLUMNS, SECTOR_MEMBER_COLUMNS
from src.symbols import SymbolNormalizer


class SectorStore:
    """使用项目现有 DuckDB 保存板块快照与刷新日志。"""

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
                CREATE TABLE IF NOT EXISTS sector_list (
                    sector_code VARCHAR PRIMARY KEY,
                    sector_name VARCHAR,
                    sector_type VARCHAR,
                    member_count INTEGER,
                    source VARCHAR,
                    updated_at TIMESTAMP
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sector_members (
                    sector_code VARCHAR,
                    member_symbol VARCHAR,
                    member_code VARCHAR,
                    source VARCHAR,
                    updated_at TIMESTAMP,
                    industry_level VARCHAR,
                    source_taxonomy VARCHAR,
                    PRIMARY KEY (sector_code, member_symbol)
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sector_fetch_log (
                    fetch_id VARCHAR,
                    sector_type VARCHAR,
                    source VARCHAR,
                    row_count INTEGER,
                    status VARCHAR,
                    error_message VARCHAR,
                    created_at TIMESTAMP
                );
                """
            )

    def replace_snapshot(self, members: pd.DataFrame):
        if members is None or members.empty:
            raise ValueError("不能用空板块数据替换本地快照")

        # Only validate required columns; industry_level/source_taxonomy are optional
        required_cols = [c for c in SECTOR_MEMBER_COLUMNS if c not in ("industry_level", "source_taxonomy")]
        missing = set(required_cols) - set(members.columns)
        if missing:
            raise ValueError(f"板块成员数据缺少字段: {sorted(missing)}")

        # Auto-fill optional fields for non-industry sectors (TDX concept/style etc.)
        frame = members.copy()
        for opt_col in ("industry_level", "source_taxonomy"):
            if opt_col not in frame.columns:
                frame[opt_col] = None
        frame = frame[SECTOR_MEMBER_COLUMNS].copy()
        frame["updated_at"] = pd.to_datetime(frame["updated_at"])
        frame = frame.drop_duplicates(
            subset=["sector_code", "member_symbol"],
            keep="last",
        )
        sector_types = sorted(frame["sector_type"].dropna().unique())

        sector_list = (
            frame.groupby(
                [
                    "sector_code",
                    "sector_name",
                    "sector_type",
                    "source",
                ],
                as_index=False,
            )
            .agg(
                member_count=("member_symbol", "nunique"),
                updated_at=("updated_at", "max"),
            )
        )

        with self.connect() as conn:
            conn.execute("BEGIN TRANSACTION")
            try:
                for sector_type in sector_types:
                    conn.execute(
                        """
                        DELETE FROM sector_members
                        WHERE sector_code IN (
                            SELECT sector_code
                            FROM sector_list
                            WHERE sector_type = ?
                        )
                        """,
                        [sector_type],
                    )
                    conn.execute(
                        "DELETE FROM sector_list WHERE sector_type = ?",
                        [sector_type],
                    )

                conn.executemany(
                    """
                    INSERT INTO sector_list (
                        sector_code, sector_name, sector_type,
                        member_count, source, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            row.sector_code,
                            row.sector_name,
                            row.sector_type,
                            int(row.member_count),
                            row.source,
                            pd.Timestamp(row.updated_at),
                        )
                        for row in sector_list.itertuples(index=False)
                    ],
                )
                conn.executemany(
                    """
                    INSERT INTO sector_members (
                        sector_code, member_symbol, member_code,
                        source, updated_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            row.sector_code,
                            row.member_symbol,
                            row.member_code,
                            row.source,
                            pd.Timestamp(row.updated_at),
                        )
                        for row in frame.itertuples(index=False)
                    ],
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_sector_list(
        self,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        sql = "SELECT * FROM sector_list"
        params = []
        if sector_type is not None:
            sql += " WHERE sector_type = ?"
            params.append(sector_type)
        sql += " ORDER BY sector_type, sector_name"

        with self.connect() as conn:
            result = conn.execute(sql, params).fetchdf()

        if result.empty:
            return pd.DataFrame(columns=SECTOR_LIST_COLUMNS)
        return result[SECTOR_LIST_COLUMNS]

    def get_sector_members(
        self,
        sector,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        identifier = str(sector).strip()
        sql = """
            SELECT
                s.sector_code,
                s.sector_name,
                s.sector_type,
                m.member_symbol,
                m.member_code,
                m.source,
                m.updated_at,
                m.industry_level,
                m.source_taxonomy
            FROM sector_members m
            JOIN sector_list s USING (sector_code)
            WHERE (s.sector_code = ? OR s.sector_name = ?)
        """
        params = [identifier, identifier]
        if sector_type is not None:
            sql += " AND s.sector_type = ?"
            params.append(sector_type)
        sql += " ORDER BY m.member_symbol"

        with self.connect() as conn:
            result = conn.execute(sql, params).fetchdf()

        if result.empty:
            return pd.DataFrame(columns=SECTOR_MEMBER_COLUMNS)

        matched = result[["sector_code", "sector_type"]].drop_duplicates()
        if len(matched) > 1 and sector_type is None:
            types = sorted(matched["sector_type"].unique())
            raise ValueError(
                f"板块名称存在多个类型，请指定 sector_type: {types}"
            )

        return result[SECTOR_MEMBER_COLUMNS]

    def get_stock_sectors(
        self,
        symbol: str,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        symbol = SymbolNormalizer.to_internal(symbol)
        sql = """
            SELECT
                s.sector_code,
                s.sector_name,
                s.sector_type,
                s.member_count,
                s.source,
                s.updated_at
            FROM sector_members m
            JOIN sector_list s USING (sector_code)
            WHERE m.member_symbol = ?
        """
        params = [symbol]
        if sector_type is not None:
            sql += " AND s.sector_type = ?"
            params.append(sector_type)
        sql += " ORDER BY s.sector_type, s.sector_name"

        with self.connect() as conn:
            result = conn.execute(sql, params).fetchdf()

        if result.empty:
            return pd.DataFrame(columns=SECTOR_LIST_COLUMNS)
        return result[SECTOR_LIST_COLUMNS]

    def latest_updated_at(
        self,
        sector_type: str | None = None,
    ) -> pd.Timestamp | None:
        sql = "SELECT MIN(updated_at) FROM sector_list"
        params = []
        if sector_type is not None:
            sql += " WHERE sector_type = ?"
            params.append(sector_type)

        with self.connect() as conn:
            row = conn.execute(sql, params).fetchone()

        if row is None or row[0] is None:
            return None
        return pd.Timestamp(row[0])

    def cached_types(self) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT sector_type FROM sector_list"
            ).fetchall()
        return {str(row[0]) for row in rows if row[0] is not None}

    def record_fetch(
        self,
        sector_type: str | None,
        row_count: int,
        status: str,
        error=None,
        source: str = "tdx",
    ):
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sector_fetch_log (
                    fetch_id, sector_type, source, row_count,
                    status, error_message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    str(uuid.uuid4()),
                    sector_type or "all",
                    source,
                    int(row_count),
                    status,
                    "" if error is None else str(error),
                    pd.Timestamp.now(),
                ],
            )

    def get_fetch_log(self, limit: int = 100) -> pd.DataFrame:
        with self.connect() as conn:
            return conn.execute(
                """
                SELECT * FROM sector_fetch_log
                ORDER BY created_at DESC
                LIMIT ?
                """,
                [int(limit)],
            ).fetchdf()

    def close(self):
        return None
