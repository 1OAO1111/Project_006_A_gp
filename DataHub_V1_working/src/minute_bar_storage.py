from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import pandas as pd

from src.minute_bar_incremental import (
    MinuteBarCacheKey,
    merge_minute_bars,
    normalize_minute_bar_frame,
)


_SAFE_PART = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class MinuteBarWriteResult:
    key: MinuteBarCacheKey
    rows_before: int
    rows_after: int
    incoming_rows: int
    written: bool
    data_file: Path


class MinuteBarParquetStore:
    """
    分钟线 Parquet 持久化存储。

    分区层级：
        root/
          source=<provider>/
            adjust=<adjust>/
              frequency=<frequency>/
                symbol=<symbol>/
                  bars.parquet
                  metadata.json

    设计目标：
    - source / adjust / frequency / symbol 完全隔离；
    - upsert 幂等；
    - 新数据覆盖同主键旧数据；
    - 临时文件 + os.replace 原子替换；
    - 轻量锁文件避免多进程同时写同一分区。
    """

    def __init__(
        self,
        root: str | Path,
        *,
        lock_timeout: float = 10.0,
        lock_poll_interval: float = 0.05,
    ) -> None:
        self.root = Path(root)
        self.lock_timeout = float(lock_timeout)
        self.lock_poll_interval = float(lock_poll_interval)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe(value: str) -> str:
        normalized = _SAFE_PART.sub("_", str(value).strip())
        if not normalized:
            raise ValueError("partition value cannot be empty")
        return normalized

    def partition_dir(self, key: MinuteBarCacheKey) -> Path:
        return (
            self.root
            / f"source={self._safe(key.source)}"
            / f"adjust={self._safe(key.adjust)}"
            / f"frequency={self._safe(key.frequency)}"
            / f"symbol={self._safe(key.symbol)}"
        )

    def data_file(self, key: MinuteBarCacheKey) -> Path:
        return self.partition_dir(key) / "bars.parquet"

    def metadata_file(self, key: MinuteBarCacheKey) -> Path:
        return self.partition_dir(key) / "metadata.json"

    def lock_file(self, key: MinuteBarCacheKey) -> Path:
        return self.partition_dir(key) / ".write.lock"

    @contextmanager
    def _partition_lock(self, key: MinuteBarCacheKey) -> Iterator[None]:
        partition = self.partition_dir(key)
        partition.mkdir(parents=True, exist_ok=True)
        lock_path = self.lock_file(key)

        deadline = time.monotonic() + self.lock_timeout
        fd: int | None = None

        while fd is None:
            try:
                fd = os.open(
                    lock_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                )
                os.write(
                    fd,
                    f"pid={os.getpid()}\n".encode("utf-8"),
                )
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"Timed out waiting for minute-bar lock: {lock_path}"
                    )
                time.sleep(self.lock_poll_interval)

        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)
            try:
                lock_path.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _prepare_frame(
        key: MinuteBarCacheKey,
        frame: pd.DataFrame | None,
    ) -> pd.DataFrame:
        result = normalize_minute_bar_frame(frame)

        if result.empty:
            return result

        if "symbol" not in result.columns:
            result["symbol"] = key.symbol
        else:
            symbols = {
                str(value).strip().upper()
                for value in result["symbol"].dropna().unique()
            }
            if symbols and symbols != {key.symbol}:
                raise ValueError(
                    f"Frame symbol does not match cache key: {symbols} != {key.symbol}"
                )
            result["symbol"] = key.symbol

        if "source" not in result.columns:
            result["source"] = key.source
        else:
            sources = {
                str(value).strip().lower()
                for value in result["source"].dropna().unique()
            }
            if sources and sources != {key.source}:
                raise ValueError(
                    f"Frame source does not match cache key: {sources} != {key.source}"
                )
            result["source"] = key.source

        return result.reset_index(drop=True)

    def exists(self, key: MinuteBarCacheKey) -> bool:
        return self.data_file(key).exists()

    def read_raw(self, key: MinuteBarCacheKey) -> pd.DataFrame:
        path = self.data_file(key)
        if not path.exists():
            return pd.DataFrame()

        return pd.read_parquet(path)

    def read(
        self,
        key: MinuteBarCacheKey,
        start: object | None = None,
        end: object | None = None,
    ) -> pd.DataFrame:
        frame = self.read_raw(key)
        if frame.empty:
            return frame

        result = normalize_minute_bar_frame(
            frame,
            start=start,
            end=end,
        )
        return result.reset_index(drop=True)

    def latest_timestamp(
        self,
        key: MinuteBarCacheKey,
    ) -> pd.Timestamp | None:
        frame = self.read(key)
        if frame.empty:
            return None
        return pd.Timestamp(frame["datetime"].max())

    def _write_metadata(
        self,
        key: MinuteBarCacheKey,
        frame: pd.DataFrame,
    ) -> None:
        metadata = {
            "symbol": key.symbol,
            "frequency": key.frequency,
            "source": key.source,
            "adjust": key.adjust,
            "row_count": int(len(frame)),
            "min_datetime": (
                frame["datetime"].min().isoformat()
                if not frame.empty
                else None
            ),
            "max_datetime": (
                frame["datetime"].max().isoformat()
                if not frame.empty
                else None
            ),
            "updated_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        }

        path = self.metadata_file(key)
        temp = path.with_name(
            f".{path.name}.{uuid.uuid4().hex}.tmp"
        )
        temp.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp, path)

    def replace(
        self,
        key: MinuteBarCacheKey,
        frame: pd.DataFrame | None,
    ) -> MinuteBarWriteResult:
        prepared = self._prepare_frame(key, frame)

        with self._partition_lock(key):
            existing = self.read_raw(key)
            rows_before = len(existing)

            partition = self.partition_dir(key)
            partition.mkdir(parents=True, exist_ok=True)
            path = self.data_file(key)

            if prepared.empty:
                if path.exists():
                    path.unlink()
                metadata = self.metadata_file(key)
                if metadata.exists():
                    metadata.unlink()

                return MinuteBarWriteResult(
                    key=key,
                    rows_before=rows_before,
                    rows_after=0,
                    incoming_rows=0,
                    written=rows_before > 0,
                    data_file=path,
                )

            temp = path.with_name(
                f".{path.name}.{uuid.uuid4().hex}.tmp"
            )
            prepared.to_parquet(temp, index=False)
            os.replace(temp, path)
            self._write_metadata(key, prepared)

            return MinuteBarWriteResult(
                key=key,
                rows_before=rows_before,
                rows_after=len(prepared),
                incoming_rows=len(prepared),
                written=True,
                data_file=path,
            )

    def upsert(
        self,
        key: MinuteBarCacheKey,
        incoming: pd.DataFrame | None,
    ) -> MinuteBarWriteResult:
        prepared_incoming = self._prepare_frame(key, incoming)
        path = self.data_file(key)

        with self._partition_lock(key):
            existing_raw = self.read_raw(key)
            existing = self._prepare_frame(key, existing_raw)

            merged = merge_minute_bars(
                existing,
                prepared_incoming,
            )

            rows_before = len(existing)
            rows_after = len(merged)

            if existing.reset_index(drop=True).equals(
                merged.reset_index(drop=True)
            ):
                return MinuteBarWriteResult(
                    key=key,
                    rows_before=rows_before,
                    rows_after=rows_after,
                    incoming_rows=len(prepared_incoming),
                    written=False,
                    data_file=path,
                )

            partition = self.partition_dir(key)
            partition.mkdir(parents=True, exist_ok=True)

            temp = path.with_name(
                f".{path.name}.{uuid.uuid4().hex}.tmp"
            )
            merged.to_parquet(temp, index=False)
            os.replace(temp, path)
            self._write_metadata(key, merged)

            return MinuteBarWriteResult(
                key=key,
                rows_before=rows_before,
                rows_after=rows_after,
                incoming_rows=len(prepared_incoming),
                written=True,
                data_file=path,
            )

    def delete_partition(
        self,
        key: MinuteBarCacheKey,
    ) -> bool:
        partition = self.partition_dir(key)
        if not partition.exists():
            return False

        for path in sorted(
            partition.rglob("*"),
            reverse=True,
        ):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()

        partition.rmdir()
        return True
