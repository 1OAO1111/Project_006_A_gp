"""Production-grade trading calendar auto-sync and validation.

Provides:
- Abstract TradingCalendarProvider protocol.
- BaoStock-backed provider implementation.
- Atomic CSV write with backup and file-lock protection.
- A single sync_trading_calendar() entry point returning
  TradingCalendarSyncResult.
- validate_only() for production-grade CSV validation.

All public functions are safe to call from tests without network access
when a mock provider is injected.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import secrets
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TradingCalendarSyncResult:
    status: str
    source: str | None
    output_path: str
    started_at: str
    finished_at: str
    duration_ms: int
    start_date: str | None
    end_date: str | None
    row_count: int
    trading_day_count: int
    updated: bool
    backup_path: str | None
    error_type: str | None
    error_message: str | None


# ---------------------------------------------------------------------------
# File lock - explicit handle + context manager
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _LockHandle:
    """Immutable lock handle that owns its metadata."""
    lock_path: str
    pid: int
    created_at: str
    token: str


@contextmanager
def _acquire_file_lock(lock_path: Path, timeout: float = 30.0):
    """Acquire an ownership-token file lock (cross-platform).

    Guarantees:
    - Normal return releases the lock.
    - Exceptions release the lock.
    - Early return inside the caller still releases via context manager.
    - Only deletes the lock file owned by the current process.
    - Stale locks (>30 min) are recovered.
    - Two consecutive calls on the same lock_path both succeed.
    """
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    pid = os.getpid()
    created_at = datetime.now(timezone.utc).isoformat()
    deadline = datetime.now(timezone.utc) + timedelta(seconds=timeout)
    handle = None

    while datetime.now(timezone.utc) < deadline:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": pid, "ts": created_at, "token": token}, fh)
            handle = _LockHandle(
                lock_path=str(lock_path.resolve()),
                pid=pid,
                created_at=created_at,
                token=token,
            )
            break  # Lock acquired, exit the while loop
        except FileExistsError:
            try:
                content = lock_path.read_text(encoding="utf-8")
                lock_info = json.loads(content)
                lock_time = datetime.fromisoformat(lock_info["ts"])
                if datetime.now(timezone.utc) - lock_time > timedelta(minutes=30):
                    logger.warning("Removing stale lock %s", lock_path)
                    lock_path.unlink(missing_ok=True)
                    continue
            except Exception:
                pass
            import time as _time
            _time.sleep(0.5)

    if handle is None:
        raise TimeoutError(
            f"Could not acquire calendar sync lock after {timeout}s. "
            f"Another sync may be running. Lock file: {lock_path}"
        )

    try:
        yield handle
    finally:
        _release_file_lock(handle)



def _release_file_lock(handle: _LockHandle) -> None:
    """Release a lock only if the current process owns it."""
    lock_path = Path(handle.lock_path)
    try:
        if lock_path.exists():
            content = lock_path.read_text(encoding="utf-8")
            lock_info = json.loads(content)
            if int(lock_info.get("pid", -1)) == handle.pid:
                lock_path.unlink(missing_ok=True)
                logger.debug("Released lock %s (pid=%d)", handle.lock_path, handle.pid)
            else:
                logger.warning(
                    "Cannot release lock %s: owned by pid=%d, not ours (pid=%d)",
                    handle.lock_path,
                    lock_info.get("pid"),
                    handle.pid,
                )
    except OSError as exc:
        logger.error("Failed to release lock %s: %s", handle.lock_path, exc)


# ---------------------------------------------------------------------------
# Provider protocol & BaoStock implementation
# ---------------------------------------------------------------------------


class TradingCalendarProvider(Protocol):
    name: str

    def fetch_calendar(
        self,
        start_date: str,
        end_date: str,
        timeout: float = 20.0,
    ) -> pd.DataFrame:
        """Return a DataFrame with columns trade_date and is_trading_day."""


class BaoStockCalendarProvider:
    name = "baostock"

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    def fetch_calendar(
        self,
        start_date: str,
        end_date: str,
        timeout: float | None = None,
    ) -> pd.DataFrame:
        import baostock as bs

        try:
            login_result = bs.login(user_id="anonymous", password="anonymous")
            if login_result.error_code != "0":
                raise RuntimeError(f"BaoStock login failed: {login_result.error_msg}")

            rs = bs.query_trade_dates(start_date=start_date, end_date=end_date)
            if rs.error_code != "0":
                raise RuntimeError(f"BaoStock query failed: {rs.error_msg}")

            rows = []
            while rs.next():
                rows.append(rs.get_row_data())
            df = pd.DataFrame(rows, columns=rs.fields)
        finally:
            try:
                bs.logout()
            except Exception:
                pass

        if df.empty:
            raise RuntimeError("BaoStock returned no trade date data")

        if "calendar_date" in df.columns and "trade_date" not in df.columns:
            df = df.rename(columns={"calendar_date": "trade_date"})

        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        df["is_trading_day"] = df["is_trading_day"].map(
            lambda v: str(v).strip().lower() in ("true", "1", "yes")
        )
        df = df.drop_duplicates(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)
        return df


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _normalize_calendar_bool(value: object) -> bool:
    normalized = str(value).strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no", "", "n"):
        return False
    raise ValueError(f"Invalid is_trading_day value: {value!r}")


def _validate_calendar_df(df: pd.DataFrame, source_name: str) -> None:
    required_cols = {"trade_date", "is_trading_day"}
    actual_cols = set(df.columns)
    if not required_cols.issubset(actual_cols):
        missing = required_cols - actual_cols
        raise ValueError(f"Missing columns from {source_name}: {sorted(missing)}")

    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.normalize()
    df["is_trading_day"] = df["is_trading_day"].apply(_normalize_calendar_bool)

    dates = df["trade_date"]
    date_set = set(dates)
    if len(date_set) < len(dates):
        dupes = dates[dates.duplicated()].unique()
        raise ValueError(f"Duplicate dates detected ({len(dupes)}): {sorted(dupes)[:5]}...")

    if not dates.is_monotonic_increasing:
        raise ValueError("Dates are not in ascending order.")

    diffs = dates.diff().dropna()
    expected_freq = pd.Timedelta(days=1)
    invalid = diffs[diffs != expected_freq]
    if not invalid.empty:
        bad_idx = invalid.index[0]
        raise ValueError(
            f"Date gap at index {bad_idx}: "
            f"{dates.iloc[bad_idx - 1].date()} -> {dates.iloc[bad_idx].date()}"
        )

    weekends_as_trading = df[
        (df["is_trading_day"] == True) & (dates.dt.weekday >= 5)
    ]
    if not weekends_as_trading.empty:
        raise ValueError(
            f"Weekend days marked as trading day ({len(weekends_as_trading)}): "
            f"{sorted(weekends_as_trading['trade_date'].dt.date)[:5]}..."
        )

    return df


# ---------------------------------------------------------------------------
# Atomic CSV write with Windows reliability improvements
# ---------------------------------------------------------------------------

def _write_calendar_csv(
    df: pd.DataFrame,
    output_path: str | Path,
    *,
    keep_last_backup: bool = True,
) -> str | None:
    """Write the calendar CSV atomically using os.replace().

    - Writes to a temp file in the same directory, then os.replace().
    - Flushes and fsyncs before replace when possible.
    - Keeps at most 5 backups.
    - Backup filenames include microseconds to avoid collisions within the same second.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    df = df.drop_duplicates(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)

    backup_path = None
    if output_path.exists():
        ts_str = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        backup_path = str(output_path.with_suffix(f".backup.{ts_str}.csv"))
        import shutil as _shutil
        _shutil.copy2(str(output_path), backup_path)
        logger.info("Backed up existing calendar to %s", backup_path)

        # Prune old backups - keep at most 5
        parent = output_path.parent
        backups = sorted(
            parent.glob(output_path.stem + ".backup.*.csv"),
            key=lambda p: p.name,
        )
        while len(backups) > 5:
            oldest = backups.pop(0)
            try:
                oldest.unlink(missing_ok=True)
            except OSError:
                pass

    fd, tmp_path_str = tempfile.mkstemp(suffix=".tmp", dir=str(output_path.parent))
    tmp_path = Path(tmp_path_str)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(["date", "is_trading_day"])
            for _, row in df.iterrows():
                d = row["trade_date"]
                if hasattr(d, "date"):
                    d = d.date()
                writer.writerow([d, str(row["is_trading_day"]).lower()])
            fh.flush()
            os.fsync(fh.fileno())

        os.replace(str(tmp_path), str(output_path))
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return backup_path


# ---------------------------------------------------------------------------
# validate-only - full production validation
# ---------------------------------------------------------------------------

def validate_only(path: str | Path) -> dict[str, Any]:
    """Validate an existing trading-calendar CSV using production rules.

    Returns a dict suitable for JSON output with keys:
      status, row_count, trading_day_count, first_date, last_date,
      columns, errors (list), warnings (list).
    """
    path = Path(path)
    result = {
        "status": "unknown",
        "output_path": str(path.resolve()),
        "row_count": 0,
        "trading_day_count": 0,
        "first_date": None,
        "last_date": None,
        "columns": [],
        "errors": [],
        "warnings": [],
    }

    if not path.exists():
        result["status"] = "missing"
        result["errors"].append(f"File does not exist: {path}")
        return result

    size = path.stat().st_size
    if size == 0:
        result["status"] = "invalid"
        result["errors"].append("File is empty")
        return result

    try:
        header_df = pd.read_csv(path, nrows=0)
        dtypes = {}
        for col in ["date", "trade_date"]:
            if col in header_df.columns:
                dtypes[col] = str
        df = pd.read_csv(path, dtype=dtypes)
    except Exception as exc:
        result["status"] = "invalid"
        result["errors"].append(f"Failed to read CSV: {exc}")
        return result

    result["columns"] = list(df.columns)
    result["row_count"] = len(df)

    if "date" in df.columns and "trade_date" not in df.columns:
        df = df.rename(columns={"date": "trade_date"})

    if "trade_date" not in df.columns:
        result["status"] = "invalid"
        result["errors"].append("Missing required column: trade_date (or date)")
        return result

    if "is_trading_day" not in df.columns:
        result["status"] = "invalid"
        result["errors"].append("Missing required column: is_trading_day")
        return result

    try:
        df["trade_date"] = pd.to_datetime(df["trade_date"], format="mixed", dayfirst=False)
    except Exception as exc:
        result["status"] = "invalid"
        result["errors"].append(f"Failed to parse dates: {exc}")
        return result

    valid_bools = {"true", "1", "yes", "false", "0", "no", ""}
    bad_bools = df["is_trading_day"].astype(str).str.strip().str.lower().dropna()
    bad_bools = bad_bools[~bad_bools.isin(valid_bools)]
    if not bad_bools.empty:
        result["errors"].append(
            f"Invalid is_trading_day values: {sorted(bad_bools.unique())[:10]}"
        )

    def _safe_normalize(v):
        try:
            return _normalize_calendar_bool(v)
        except ValueError:
            return False
    df["is_trading_day"] = df["is_trading_day"].apply(_safe_normalize)

    # Check ascending BEFORE any sorting
    dates_raw = df["trade_date"]
    if not dates_raw.is_monotonic_increasing:
        result["errors"].append("Dates are not in ascending order")

    # Sort for remaining checks
    df = df.sort_values("trade_date").reset_index(drop=True)
    dates = df["trade_date"]
    diffs = dates.diff().dropna()
    expected = pd.Timedelta(days=1)
    gaps = diffs[diffs != expected]
    if not gaps.empty:
        idx = gaps.index[0]
        result["errors"].append(
            f"Date gap: {dates.iloc[idx-1].date()} -> {dates.iloc[idx].date()}"
        )

    weekends = df[(df["is_trading_day"] == True) & (dates.dt.weekday >= 5)]
    if not weekends.empty:
        result["errors"].append(
            f"Weekend days marked as trading day ({len(weekends)})"
        )

    if result["errors"]:
        result["status"] = "invalid"
    else:
        result["status"] = "valid"
        result["trading_day_count"] = int(df["is_trading_day"].sum())
        result["first_date"] = str(dates.min().date())
        result["last_date"] = str(dates.max().date())

    return result


# ---------------------------------------------------------------------------
# Legacy helpers
# ---------------------------------------------------------------------------

def _file_age_days(path: Path) -> float:
    if not path.exists():
        return float("inf")
    mtime = path.stat().st_mtime
    age_seconds = datetime.now().timestamp() - mtime
    return age_seconds / 86400


def _load_existing_calendar(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        header_df = pd.read_csv(path, nrows=0)
        dtypes = {}
        for col in ["date", "trade_date"]:
            if col in header_df.columns:
                dtypes[col] = str
        df = pd.read_csv(path, dtype=dtypes)
        if "date" in df.columns and "trade_date" not in df.columns:
            df = df.rename(columns={"date": "trade_date"})
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.normalize()
        df["is_trading_day"] = df["is_trading_day"].apply(_normalize_calendar_bool)
        return df.sort_values("trade_date").reset_index(drop=True)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def _parse_date(s: str) -> pd.Timestamp:
    """Parse a YYYY-MM-DD date string, raising ValueError on bad input."""
    try:
        return pd.Timestamp(s)
    except Exception as exc:
        raise ValueError(f"Invalid date format: {s!r} (expected YYYY-MM-DD)") from exc


def _make_error_result(
    started_at: str,
    started_ts: datetime,
    output_path: Path,
    message: str,
) -> TradingCalendarSyncResult:
    return TradingCalendarSyncResult(
        status="failed",
        source=None,
        output_path=str(output_path),
        started_at=started_at,
        finished_at=datetime.now(timezone.utc).isoformat(),
        duration_ms=int((datetime.now(timezone.utc) - started_ts).total_seconds() * 1000),
        start_date=None,
        end_date=None,
        row_count=0,
        trading_day_count=0,
        updated=False,
        backup_path=None,
        error_type="ValidationError",
        error_message=message,
    )


def sync_trading_calendar(
    output_path: str | Path,
    *,
    provider: TradingCalendarProvider | None = None,
    sync_source: str = "auto",
    sync_start: str = "2020-01-01",
    sync_end: str | None = None,
    future_days: int = 370,
    max_age_days: int = 7,
    sync_timeout: float = 20.0,
    auto_sync: bool = True,
    lock_path: str | Path | None = None,
) -> TradingCalendarSyncResult:
    """Synchronize the trading calendar.

    Parameters
    ----------
    output_path : str | Path
        Path to write the CSV calendar.
    provider : TradingCalendarProvider | None
        Optional mock provider for testing.
    sync_source : str
        "auto" or "baostock".
    sync_start : str
        Start date string (YYYY-MM-DD).
    sync_end : str | None
        Explicit end date (YYYY-MM-DD). If provided, overrides the
        sync_start + future_days calculation.
    future_days : int
        Number of days to extend past today (used only when
        sync_end is not provided).
    max_age_days : int
        Skip sync if the existing file is younger than this many days.
    sync_timeout : float
        Timeout in seconds for network requests and lock acquisition.
    auto_sync : bool
        When True, skip sync if the existing calendar already covers
        the target range.
    lock_path : str | Path | None
        Path for the lock file. Pass None to disable locking.

    Returns
    -------
    TradingCalendarSyncResult
    """
    output_path = Path(output_path).resolve()
    started_at = datetime.now(timezone.utc).isoformat()
    started_ts = datetime.now(timezone.utc)

    # Validate dates
    try:
        _parse_date(sync_start)
    except ValueError as exc:
        return _make_error_result(
            started_at, started_ts, output_path,
            f"Invalid sync_start: {exc}",
        )

    if sync_end is not None:
        try:
            end_dt = _parse_date(sync_end)
        except ValueError as exc:
            return _make_error_result(
                started_at, started_ts, output_path,
                f"Invalid sync_end: {exc}",
            )
        if end_dt.date() <= _parse_date(sync_start).date():
            return _make_error_result(
                started_at, started_ts, output_path,
                f"sync_end ({sync_end}) must be after sync_start ({sync_start})",
            )
        end_date = sync_end
    else:
        end_date = (started_ts + timedelta(days=future_days)).strftime("%Y-%m-%d")

    # Acquire lock
    if lock_path is not None:
        lock_path_obj = Path(lock_path).resolve()
        lock_cm = _acquire_file_lock(lock_path_obj, timeout=sync_timeout + 10)
    else:
        import contextlib
        lock_cm = contextlib.nullcontext()

    with lock_cm as lock_handle:
        # Quick check: is sync needed?
        if auto_sync:
            existing = output_path
            if existing.exists():
                age = _file_age_days(existing)
                if age < max_age_days:
                    existing_df = _load_existing_calendar(existing)
                    if existing_df is not None and not existing_df.empty:
                        latest = existing_df["trade_date"].max()
                        target_end = started_ts + timedelta(days=future_days)
                        latest_ts = pd.Timestamp(latest) if not isinstance(latest, pd.Timestamp) else latest
                        if latest_ts.date() >= target_end.date() if hasattr(target_end, "date") else latest_ts >= pd.Timestamp(target_end.date()):
                            return TradingCalendarSyncResult(
                                status="not_needed",
                                source=None,
                                output_path=str(output_path),
                                started_at=started_at,
                                finished_at=datetime.now(timezone.utc).isoformat(),
                                duration_ms=int(
                                    (datetime.now(timezone.utc) - started_ts).total_seconds() * 1000
                                ),
                                start_date=None,
                                end_date=None,
                                row_count=len(existing_df),
                                trading_day_count=int(existing_df["is_trading_day"].sum()),
                                updated=False,
                                backup_path=None,
                                error_type=None,
                                error_message=None,
                            )

        # Fetch from provider
        if provider is None:
            if sync_source == "auto" or sync_source == "baostock":
                provider = BaoStockCalendarProvider(timeout=sync_timeout)
            else:
                raise ValueError(f"Unknown sync source: {sync_source!r}")

        try:
            fetched_df = provider.fetch_calendar(sync_start, end_date, timeout=sync_timeout)
        except Exception as exc:
            error_msg = str(exc)[:500]
            logger.warning("Calendar sync failed: %s", error_msg)
            existing_df = _load_existing_calendar(output_path)
            if existing_df is not None and not existing_df.empty:
                return TradingCalendarSyncResult(
                    status="fallback_existing",
                    source=provider.name,
                    output_path=str(output_path),
                    started_at=started_at,
                    finished_at=datetime.now(timezone.utc).isoformat(),
                    duration_ms=int(
                        (datetime.now(timezone.utc) - started_ts).total_seconds() * 1000
                    ),
                    start_date=sync_start,
                    end_date=end_date,
                    row_count=len(existing_df),
                    trading_day_count=int(existing_df["is_trading_day"].sum()),
                    updated=False,
                    backup_path=None,
                    error_type=type(exc).__name__,
                    error_message=error_msg,
                )
            return TradingCalendarSyncResult(
                status="failed",
                source=provider.name,
                output_path=str(output_path),
                started_at=started_at,
                finished_at=datetime.now(timezone.utc).isoformat(),
                duration_ms=int(
                    (datetime.now(timezone.utc) - started_ts).total_seconds() * 1000
                ),
                start_date=sync_start,
                end_date=end_date,
                row_count=0,
                trading_day_count=0,
                updated=False,
                backup_path=None,
                error_type=type(exc).__name__,
                error_message=error_msg,
            )

        # Deduplicate
        fetched_df = fetched_df.drop_duplicates(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)

        # Validate fetched data
        _validate_calendar_df(fetched_df, provider.name)

        # Merge with local knowledge
        existing_df = _load_existing_calendar(output_path)
        if existing_df is not None and not existing_df.empty:
            existing_dates = set(existing_df["trade_date"])
            new_rows = fetched_df[~fetched_df["trade_date"].isin(existing_dates)]
            if not new_rows.empty:
                fetched_df = pd.concat([fetched_df, new_rows], ignore_index=True)
            fetched_df = fetched_df.sort_values("trade_date").reset_index(drop=True)
            fetched_df = fetched_df.drop_duplicates(subset=["trade_date"]).reset_index(drop=True)

        # Write atomically
        backup = _write_calendar_csv(fetched_df, output_path)

        trading_day_count = int(fetched_df["is_trading_day"].sum())
        return TradingCalendarSyncResult(
            status="success",
            source=provider.name,
            output_path=str(output_path),
            started_at=started_at,
            finished_at=datetime.now(timezone.utc).isoformat(),
            duration_ms=int(
                (datetime.now(timezone.utc) - started_ts).total_seconds() * 1000
            ),
            start_date=sync_start,
            end_date=end_date,
            row_count=len(fetched_df),
            trading_day_count=trading_day_count,
            updated=True,
            backup_path=backup,
            error_type=None,
            error_message=None,
        )

