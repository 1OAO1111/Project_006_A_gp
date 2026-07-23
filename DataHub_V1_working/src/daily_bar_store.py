from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable

import pandas as pd


DAILY_BAR_COLUMNS = [
    "symbol",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "adjustflag",
    "source",
]


class DailyBarStoreError(RuntimeError):
    """Base exception for the SQLite Daily Bars store."""


class DailyBarStore:
    """Small SQLite store used by the standalone Daily Bars CLI.

    The main :class:`src.datahub.DataHub` cache remains Parquet based.  This
    store intentionally stays independent so the legacy Daily Bars CLI keeps a
    deterministic, easy-to-inspect local database.
    """

    def __init__(self, db_path: str | Path = "data/datahub.sqlite") -> None:
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._closed = False
        self._ensure_schema()

    def _ensure_open(self) -> None:
        if self._closed:
            raise DailyBarStoreError("DailyBarStore is closed")

    def _ensure_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS daily_bars (
                symbol TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                preclose REAL,
                volume REAL,
                amount REAL,
                adjustflag TEXT NOT NULL DEFAULT '3',
                source TEXT NOT NULL DEFAULT 'baostock',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (symbol, trade_date, adjustflag)
            );

            CREATE INDEX IF NOT EXISTS idx_daily_bars_symbol_date
            ON daily_bars(symbol, trade_date);
            """
        )
        self._conn.commit()

    @staticmethod
    def _normalize_symbol(symbol: object) -> str:
        value = str(symbol).strip().upper()
        if not value:
            raise ValueError("symbol cannot be empty")
        if value.startswith("SH."):
            value = f"{value[3:9]}.SH"
        elif value.startswith("SZ."):
            value = f"{value[3:9]}.SZ"
        elif "." not in value and len(value) >= 6:
            code = value[:6]
            value = f"{code}.SH" if code.startswith(("5", "6", "9")) else f"{code}.SZ"
        return value

    @staticmethod
    def _date_column(df: pd.DataFrame) -> str:
        for name in ("trade_date", "date", "datetime"):
            if name in df.columns:
                return name
        raise ValueError("daily bars require one of: trade_date, date, datetime")

    @classmethod
    def normalize_daily_bars(
        cls,
        bars: pd.DataFrame,
        *,
        adjustflag: str | None = None,
        source: str | None = None,
    ) -> pd.DataFrame:
        if bars is None:
            raise ValueError("bars cannot be None")
        if not isinstance(bars, pd.DataFrame):
            bars = pd.DataFrame(bars)
        if bars.empty:
            return pd.DataFrame(columns=DAILY_BAR_COLUMNS)

        result = bars.copy()
        date_col = cls._date_column(result)
        result["trade_date"] = pd.to_datetime(result[date_col], errors="coerce").dt.normalize()

        if "symbol" not in result.columns:
            if "code" in result.columns:
                result["symbol"] = result["code"]
            else:
                raise ValueError("daily bars require symbol or code")
        result["symbol"] = result["symbol"].map(cls._normalize_symbol)

        for column in ("open", "high", "low", "close", "preclose", "volume", "amount"):
            if column not in result.columns:
                result[column] = pd.NA
            result[column] = pd.to_numeric(result[column], errors="coerce")

        if "adjustflag" not in result.columns:
            result["adjustflag"] = "3" if adjustflag is None else str(adjustflag)
        elif adjustflag is not None:
            result["adjustflag"] = str(adjustflag)
        result["adjustflag"] = result["adjustflag"].fillna("3").astype(str)

        if "source" not in result.columns:
            result["source"] = source or "baostock"
        elif source is not None:
            result["source"] = source
        result["source"] = result["source"].fillna(source or "baostock").astype(str)

        result = result.dropna(subset=["trade_date"])
        result = (
            result[DAILY_BAR_COLUMNS]
            .sort_values(["symbol", "trade_date"])
            .drop_duplicates(["symbol", "trade_date", "adjustflag"], keep="last")
            .reset_index(drop=True)
        )
        return result

    def save_daily_bars(
        self,
        bars: pd.DataFrame,
        *,
        adjustflag: str | None = None,
        source: str | None = None,
    ) -> int:
        self._ensure_open()
        normalized = self.normalize_daily_bars(
            bars, adjustflag=adjustflag, source=source
        )
        if normalized.empty:
            return 0

        sql = """
            INSERT INTO daily_bars (
                symbol, trade_date, open, high, low, close, preclose,
                volume, amount, adjustflag, source, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(symbol, trade_date, adjustflag) DO UPDATE SET
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                preclose=excluded.preclose,
                volume=excluded.volume,
                amount=excluded.amount,
                source=excluded.source,
                updated_at=CURRENT_TIMESTAMP
        """

        def scalar(value):
            return None if pd.isna(value) else value.item() if hasattr(value, "item") else value

        rows = []
        for row in normalized.itertuples(index=False):
            rows.append(
                (
                    row.symbol,
                    pd.Timestamp(row.trade_date).strftime("%Y-%m-%d"),
                    scalar(row.open),
                    scalar(row.high),
                    scalar(row.low),
                    scalar(row.close),
                    scalar(row.preclose),
                    scalar(row.volume),
                    scalar(row.amount),
                    row.adjustflag,
                    row.source,
                )
            )
        try:
            with self._conn:
                self._conn.executemany(sql, rows)
        except sqlite3.Error as exc:
            raise DailyBarStoreError(f"failed to save daily bars: {exc}") from exc
        return len(rows)

    # Common aliases retained for callers from earlier checkpoints.
    upsert_daily_bars = save_daily_bars
    write_daily_bars = save_daily_bars

    def get_daily_bars(
        self,
        symbol: str,
        start_date=None,
        end_date=None,
        *,
        adjustflag: str | None = None,
    ) -> pd.DataFrame:
        self._ensure_open()
        symbol = self._normalize_symbol(symbol)
        clauses = ["symbol = ?"]
        params: list[object] = [symbol]
        if start_date is not None:
            clauses.append("trade_date >= ?")
            params.append(pd.Timestamp(start_date).strftime("%Y-%m-%d"))
        if end_date is not None:
            clauses.append("trade_date <= ?")
            params.append(pd.Timestamp(end_date).strftime("%Y-%m-%d"))
        if adjustflag is not None:
            clauses.append("adjustflag = ?")
            params.append(str(adjustflag))

        sql = f"""
            SELECT symbol, trade_date, open, high, low, close, preclose,
                   volume, amount, adjustflag, source
            FROM daily_bars
            WHERE {' AND '.join(clauses)}
            ORDER BY trade_date
        """
        try:
            frame = pd.read_sql_query(sql, self._conn, params=params)
        except Exception as exc:
            raise DailyBarStoreError(f"failed to read daily bars: {exc}") from exc
        if frame.empty:
            return pd.DataFrame(columns=DAILY_BAR_COLUMNS)
        frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        return frame[DAILY_BAR_COLUMNS]

    load_daily_bars = get_daily_bars
    read_daily_bars = get_daily_bars

    def get_latest_trade_date(
        self, symbol: str, *, adjustflag: str | None = None
    ) -> pd.Timestamp | None:
        self._ensure_open()
        symbol = self._normalize_symbol(symbol)
        sql = "SELECT MAX(trade_date) FROM daily_bars WHERE symbol = ?"
        params: list[object] = [symbol]
        if adjustflag is not None:
            sql += " AND adjustflag = ?"
            params.append(str(adjustflag))
        row = self._conn.execute(sql, params).fetchone()
        if not row or row[0] is None:
            return None
        return pd.Timestamp(row[0])

    latest_trade_date = get_latest_trade_date

    def count_daily_bars(self, symbol: str | None = None) -> int:
        self._ensure_open()
        if symbol is None:
            row = self._conn.execute("SELECT COUNT(*) FROM daily_bars").fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM daily_bars WHERE symbol = ?",
                [self._normalize_symbol(symbol)],
            ).fetchone()
        return int(row[0] if row else 0)

    def delete_daily_bars(
        self,
        symbol: str,
        start_date=None,
        end_date=None,
        *,
        adjustflag: str | None = None,
    ) -> int:
        self._ensure_open()
        clauses = ["symbol = ?"]
        params: list[object] = [self._normalize_symbol(symbol)]
        if start_date is not None:
            clauses.append("trade_date >= ?")
            params.append(pd.Timestamp(start_date).strftime("%Y-%m-%d"))
        if end_date is not None:
            clauses.append("trade_date <= ?")
            params.append(pd.Timestamp(end_date).strftime("%Y-%m-%d"))
        if adjustflag is not None:
            clauses.append("adjustflag = ?")
            params.append(str(adjustflag))
        with self._conn:
            cursor = self._conn.execute(
                f"DELETE FROM daily_bars WHERE {' AND '.join(clauses)}", params
            )
        return max(int(cursor.rowcount), 0)

    def close(self) -> None:
        if not self._closed:
            self._conn.close()
            self._closed = True

    def __enter__(self) -> "DailyBarStore":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
