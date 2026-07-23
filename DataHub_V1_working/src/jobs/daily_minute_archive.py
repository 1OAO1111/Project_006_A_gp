from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

import pandas as pd

from src.config import ARCHIVE_STATE_DIR
if TYPE_CHECKING:
    from src.datahub import DataHub


@dataclass(frozen=True)
class ArchiveItemResult:
    symbol: str
    trade_date: str
    source: str
    status: str
    row_count: int
    first_datetime: str | None
    last_datetime: str | None
    duration_ms: int
    error_type: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class ArchiveRunSummary:
    trade_date: str
    source: str
    total: int
    success: int
    empty: int
    failed: int
    skipped: int
    result_log_path: str
    checkpoint_path: str


def normalize_trade_date(
    value: str | date | pd.Timestamp,
) -> str:
    parsed = pd.to_datetime(
        value,
        errors="coerce",
    )

    if pd.isna(parsed):
        raise ValueError(
            f"Invalid trade date: {value!r}"
        )

    return pd.Timestamp(parsed).strftime(
        "%Y-%m-%d"
    )


def normalize_symbols(
    symbols: Iterable[str],
) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()

    for value in symbols:
        symbol = str(value).strip()

        if not symbol:
            continue

        if symbol in seen:
            continue

        seen.add(symbol)
        result.append(symbol)

    if not result:
        raise ValueError(
            "No valid symbols were provided."
        )

    return result


def write_json_atomic(
    path: Path,
    payload: dict,
) -> None:
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = path.with_suffix(
        path.suffix + ".tmp"
    )

    temporary_path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    os.replace(
        temporary_path,
        path,
    )


def append_jsonl(
    path: Path,
    payload: dict,
) -> None:
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with path.open(
        "a",
        encoding="utf-8",
    ) as file:
        file.write(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        file.write("\n")


class DailyMinuteArchiveService:
    def __init__(
        self,
        hub: Any,
        *,
        source: str = "auto",
        state_dir: str | Path | None = None,
        sleep_seconds: float = 0.5,
    ) -> None:
        if sleep_seconds < 0:
            raise ValueError(
                "sleep_seconds must be >= 0."
            )

        self.hub = hub
        self.source = str(source).strip().lower()
        if state_dir is None:
            self.state_dir = Path(ARCHIVE_STATE_DIR)
        else:
            self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.sleep_seconds = float(
            sleep_seconds
        )

        if not self.source:
            raise ValueError(
                "source cannot be empty."
            )

    def _safe_source_name(self) -> str:
        return re.sub(
            r"[^a-zA-Z0-9_]",
            "_",
            self.source,
        )

    def _checkpoint_path(
        self,
        trade_date: str,
    ) -> Path:
        return (
            self.state_dir
            / trade_date
            / f"{self._safe_source_name()}_1m_checkpoint.json"
        )

    def _result_log_path(
        self,
        trade_date: str,
    ) -> Path:
        return (
            self.state_dir
            / trade_date
            / f"{self._safe_source_name()}_1m_results.jsonl"
        )

    def _read_checkpoint(
        self,
        path: Path,
        trade_date: str,
        source: str,
    ) -> set[str]:
        if not path.exists():
            return set()

        try:
            raw = path.read_text(
                encoding="utf-8"
            )
        except UnicodeDecodeError:
            raise ValueError(
                f"Checkpoint file is not valid UTF-8: {path}"
            )

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Checkpoint file is corrupted: {path}"
            ) from exc

        if not isinstance(payload, dict):
            raise ValueError(
                f"Checkpoint file has invalid format: {path}"
            )

        if payload.get("trade_date") != trade_date:
            raise ValueError(
                f"Checkpoint trade_date mismatch: "
                f"expected={trade_date}, "
                f"got={payload.get('trade_date')!r}"
            )

        if payload.get("source") != source:
            raise ValueError(
                f"Checkpoint source mismatch: "
                f"expected={source}, "
                f"got={payload.get('source')!r}"
            )

        if payload.get("frequency") != "1m":
            raise ValueError(
                f"Checkpoint frequency mismatch: "
                f"expected=1m, "
                f"got={payload.get('frequency')!r}"
            )

        completed = payload.get(
            "completed_symbols", []
        )

        if not isinstance(completed, list):
            raise ValueError(
                "Checkpoint completed_symbols must be a list."
            )

        return set(str(s) for s in completed)

    def _write_checkpoint(
        self,
        path: Path,
        trade_date: str,
        source: str,
        completed_symbols: set[str],
    ) -> None:
        write_json_atomic(
            path,
            {
                "trade_date": trade_date,
                "source": source,
                "frequency": "1m",
                "completed_symbols": sorted(
                    completed_symbols
                ),
            },
        )

    def _validate_frame(
        self,
        frame: object,
        trade_date: str,
    ) -> tuple[bool, pd.DataFrame | None, str | None]:
        if frame is None:
            return True, pd.DataFrame(), None

        if not isinstance(frame, pd.DataFrame):
            return False, None, (
                f"Expected DataFrame, got "
                f"{type(frame).__name__}."
            )

        if frame.empty:
            return True, frame, None

        for required_col in ("symbol", "datetime"):
            if required_col not in frame.columns:
                return False, None, (
                    f"Missing required column "
                    f"'{required_col}'."
                )

        try:
            frame = frame.copy()
            frame["datetime"] = pd.to_datetime(
                frame["datetime"],
                errors="raise",
            )
        except Exception as exc:
            return False, None, (
                f"Failed to parse datetime: {exc}"
            )

        date_only = pd.Timestamp(trade_date).date()

        for dt in frame["datetime"]:
            ts = pd.Timestamp(dt)
            if ts.date() != date_only:
                return False, None, (
                    f"Data contains target date "
                    f"之外的数据: expected only "
                    f"{trade_date}, found "
                    f"{ts.isoformat()}."
                )

        if frame["datetime"].duplicated().any():
            return False, None, (
                "Duplicate datetime values "
                "detected."
            )

        frame = frame.sort_values(
            "datetime"
        ).reset_index(drop=True)

        return True, frame, None

    def run(
        self,
        *,
        symbols: Iterable[str],
        trade_date: str | date | pd.Timestamp,
        resume: bool = True,
        force_refresh: bool = True,
        max_symbols: int | None = None,
        skip_provider_health_check: bool = False,
    ) -> ArchiveRunSummary:
        if not skip_provider_health_check:
            try:
                from src.providers.free_stockdb_bar_provider import FreeStockDBBarProvider
                provider = FreeStockDBBarProvider()
                provider.check_health()
                provider.close()
            except Exception as exc:
                raise RuntimeError(
                    f"free-stockdb health check failed: {exc}. "
                    f"Use --skip-provider-health-check to bypass."
                ) from exc

        normalized_trade_date = (
            normalize_trade_date(trade_date)
        )

        normalized_symbols = (
            normalize_symbols(symbols)
        )

        if max_symbols is not None:
            if max_symbols <= 0:
                raise ValueError(
                    "max_symbols must be > 0."
                )
            normalized_symbols = (
                normalized_symbols[:max_symbols]
            )

        checkpoint_path = self._checkpoint_path(
            normalized_trade_date
        )
        result_log_path = self._result_log_path(
            normalized_trade_date
        )

        if resume:
            completed_symbols = self._read_checkpoint(
                checkpoint_path,
                normalized_trade_date,
                self.source,
            )
        else:
            completed_symbols = set()
            if checkpoint_path.exists():
                checkpoint_path.unlink()

        result_log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        stats = {
            "success": 0,
            "empty": 0,
            "failed": 0,
            "skipped": 0,
        }

        for symbol in normalized_symbols:
            if symbol in completed_symbols:
                append_jsonl(
                    result_log_path,
                    {
                        "symbol": symbol,
                        "trade_date": normalized_trade_date,
                        "source": self.source,
                        "status": "skipped",
                        "row_count": 0,
                        "first_datetime": None,
                        "last_datetime": None,
                        "duration_ms": 0,
                    },
                )
                stats["skipped"] += 1
                continue

            start_time = time.time()

            try:
                frame = self.hub.get_bars(
                    symbol=symbol,
                    freq="1m",
                    start=f"{normalized_trade_date} 00:00:00",
                    end=f"{normalized_trade_date} 23:59:59",
                    source=self.source,
                    adjust="none",
                    force_refresh=force_refresh,
                )

                is_valid, validated_frame, error_msg = (
                    self._validate_frame(
                        frame,
                        normalized_trade_date,
                    )
                )

                if not is_valid:
                    raise RuntimeError(error_msg)

                duration_ms = int(
                    (time.time() - start_time) * 1000
                )

                if validated_frame.empty:
                    status = "empty"
                    stats["empty"] += 1
                    completed_symbols.add(symbol)
                    self._write_checkpoint(
                        checkpoint_path,
                        normalized_trade_date,
                        self.source,
                        completed_symbols,
                    )

                    append_jsonl(
                        result_log_path,
                        {
                            "symbol": symbol,
                            "trade_date": normalized_trade_date,
                            "source": self.source,
                            "status": status,
                            "row_count": 0,
                            "first_datetime": None,
                            "last_datetime": None,
                            "duration_ms": duration_ms,
                        },
                    )

                else:
                    status = "success"
                    stats["success"] += 1
                    completed_symbols.add(symbol)
                    self._write_checkpoint(
                        checkpoint_path,
                        normalized_trade_date,
                        self.source,
                        completed_symbols,
                    )

                    append_jsonl(
                        result_log_path,
                        {
                            "symbol": symbol,
                            "trade_date": normalized_trade_date,
                            "source": self.source,
                            "status": status,
                            "row_count": len(
                                validated_frame
                            ),
                            "first_datetime": (
                                validated_frame[
                                    "datetime"
                                ].min().isoformat()
                            ),
                            "last_datetime": (
                                validated_frame[
                                    "datetime"
                                ].max().isoformat()
                            ),
                            "duration_ms": duration_ms,
                        },
                    )

            except Exception as exc:
                duration_ms = int(
                    (time.time() - start_time) * 1000
                )
                error_msg = str(exc)[:1000]
                stats["failed"] += 1

                append_jsonl(
                    result_log_path,
                    {
                        "symbol": symbol,
                        "trade_date": normalized_trade_date,
                        "source": self.source,
                        "status": "failed",
                        "row_count": 0,
                        "first_datetime": None,
                        "last_datetime": None,
                        "duration_ms": duration_ms,
                        "error_type": type(
                            exc
                        ).__name__,
                        "error_message": error_msg,
                    },
                )

            if self.sleep_seconds > 0:
                time.sleep(
                    self.sleep_seconds
                )

        summary = ArchiveRunSummary(
            trade_date=normalized_trade_date,
            source=self.source,
            total=len(normalized_symbols),
            success=stats["success"],
            empty=stats["empty"],
            failed=stats["failed"],
            skipped=stats["skipped"],
            result_log_path=str(result_log_path),
            checkpoint_path=str(checkpoint_path),
        )

        return summary


def load_symbols_file(
    path: str | Path,
) -> list[str]:
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".txt":
        lines = path.read_text(
            encoding="utf-8"
        ).splitlines()

        symbols: list[str] = []

        for line in lines:
            stripped = line.strip()

            if not stripped:
                continue

            if stripped.startswith("#"):
                continue

            symbols.append(stripped)

        return normalize_symbols(symbols)

    elif suffix == ".csv":
        df = pd.read_csv(path)

        if df.empty:
            raise ValueError(
                f"CSV file is empty: {path}"
            )

        if "symbol" in df.columns:
            series = df["symbol"]
        else:
            series = df.iloc[:, 0]

        raw_symbols = [
            str(v).strip()
            for v in series.dropna()
        ]

        return normalize_symbols(raw_symbols)

    else:
        raise ValueError(
            f"Unsupported file extension: {suffix}. "
            f"Only .txt and .csv are supported."
        )
