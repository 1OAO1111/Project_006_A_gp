# src/config.py

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root: .../DataHub_V1_working
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"

# Load the project .env before reading any environment-backed setting.
load_dotenv(ENV_PATH)


def _resolve_path(value: str | os.PathLike[str] | None, default: Path) -> Path:
    """Resolve configurable paths consistently.

    Relative paths are interpreted from PROJECT_ROOT so scheduled tasks and
    manual CLI runs behave the same regardless of their current directory.
    """
    raw = str(value or "").strip()
    path = Path(raw).expanduser() if raw else Path(default)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve(strict=False)


# =========================
# Runtime data directories
# =========================
# The clean code directory and the runtime Data directory are siblings:
#   <workspace>/DataHub_V1_working
#   <workspace>/Data
DEFAULT_DATA_DIR = PROJECT_ROOT.parent / "Data"
DATA_DIR = _resolve_path(os.getenv("DATAHUB_DATA_DIR"), DEFAULT_DATA_DIR)

RAW_DIR = _resolve_path(os.getenv("DATAHUB_RAW_DIR"), DATA_DIR / "raw")
PROCESSED_DIR = _resolve_path(
    os.getenv("DATAHUB_PROCESSED_DIR"), DATA_DIR / "processed"
)
DUCKDB_DIR = _resolve_path(
    os.getenv("DATAHUB_DUCKDB_DIR"), DATA_DIR / "duckdb"
)
DUCKDB_PATH = _resolve_path(
    os.getenv("DATAHUB_DUCKDB_PATH"), DUCKDB_DIR / "market.duckdb"
)

# free-stockdb configuration
FREE_STOCKDB_BASE_URL = os.getenv(
    "FREE_STOCKDB_BASE_URL", "http://127.0.0.1:7899"
).rstrip("/")
FREE_STOCKDB_VOLUME_MULTIPLIER = float(
    os.getenv("FREE_STOCKDB_VOLUME_MULTIPLIER", "1.0")
)

FREE_STOCKDB_WORKDIR = _resolve_path(
    os.getenv("FREE_STOCKDB_WORKDIR"),
    DATA_DIR / "free-stockdb-dist" / "stockdb",
)
FREE_STOCKDB_EXE = _resolve_path(
    os.getenv("FREE_STOCKDB_EXE"),
    FREE_STOCKDB_WORKDIR / "stockdb.exe",
)

# Archive state and production-run configuration
ARCHIVE_STATE_DIR = _resolve_path(
    os.getenv("DATAHUB_ARCHIVE_STATE_DIR") or os.getenv("ARCHIVE_STATE_DIR"),
    DATA_DIR / "archive_state",
)
DAILY_ARCHIVE_SYMBOLS_FILE = _resolve_path(
    os.getenv("DAILY_ARCHIVE_SYMBOLS_FILE"),
    PROJECT_ROOT / "config" / "archive_symbols.txt",
)
DAILY_ARCHIVE_RUN_TIME = os.getenv("DAILY_ARCHIVE_RUN_TIME", "18:00").strip()
DAILY_ARCHIVE_PROVIDER_START_TIMEOUT = float(
    os.getenv("DAILY_ARCHIVE_PROVIDER_START_TIMEOUT", "30")
)
DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL = float(
    os.getenv("DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL", "1")
)
DAILY_ARCHIVE_PROBE_SYMBOLS = tuple(
    value.strip()
    for value in os.getenv(
        "DAILY_ARCHIVE_PROBE_SYMBOLS",
        "600519.SH,000001.SZ,300750.SZ",
    ).split(",")
    if value.strip()
)
TRADING_CALENDAR_FILE = _resolve_path(
    os.getenv("TRADING_CALENDAR_FILE"),
    PROJECT_ROOT / "config" / "trading_calendar.csv",
)
DAILY_ARCHIVE_LOG_DIR = _resolve_path(
    os.getenv("DAILY_ARCHIVE_LOG_DIR"),
    ARCHIVE_STATE_DIR / "logs",
)

if DAILY_ARCHIVE_PROVIDER_START_TIMEOUT <= 0:
    raise ValueError("DAILY_ARCHIVE_PROVIDER_START_TIMEOUT must be > 0.")
if DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL <= 0:
    raise ValueError("DAILY_ARCHIVE_PROVIDER_POLL_INTERVAL must be > 0.")
if not DAILY_ARCHIVE_PROBE_SYMBOLS:
    raise ValueError("DAILY_ARCHIVE_PROBE_SYMBOLS cannot be empty.")

TUSHARE_TOKEN = os.getenv("TUSHARE_TOKEN", "")

SOURCE_ENABLED = {
    "akshare": os.getenv("AKSHARE_ENABLED", "true").lower() == "true",
    "baostock": os.getenv("BAOSTOCK_ENABLED", "true").lower() == "true",
    "tushare": os.getenv("TUSHARE_ENABLED", "false").lower() == "true",
    "adata": os.getenv("ADATA_ENABLED", "true").lower() == "true",
    "qstock": os.getenv("QSTOCK_ENABLED", "true").lower() == "true",
    "mootdx": os.getenv("MOOTDX_ENABLED", "true").lower() == "true",
    "pytdx": os.getenv("PYTDX_ENABLED", "true").lower() == "true",
}

DEFAULT_ADJUST = "none"

MAX_RETRIES = 3
RETRY_DELAY = 2

for path in [
    DATA_DIR,
    RAW_DIR,
    PROCESSED_DIR,
    DUCKDB_DIR,
    ARCHIVE_STATE_DIR,
    DAILY_ARCHIVE_LOG_DIR,
]:
    path.mkdir(parents=True, exist_ok=True)

# =========================
# Source health configuration
# =========================
SOURCE_HEALTH_ALPHA = float(os.getenv("SOURCE_HEALTH_ALPHA", "0.20"))
SOURCE_FAILURE_THRESHOLD = int(os.getenv("SOURCE_FAILURE_THRESHOLD", "3"))
SOURCE_COOLDOWN_SECONDS = int(os.getenv("SOURCE_COOLDOWN_SECONDS", "300"))

# =========================
# Source capability table
# =========================
SOURCE_CAPABILITIES = {
    "akshare": {"1m", "5m", "15m", "30m", "60m", "1d", "1w", "1mo"},
    "baostock": {"5m", "15m", "30m", "60m", "1d", "1w", "1mo"},
}

# =========================
# Base priorities
# =========================
SOURCE_BASE_PRIORITY = {
    "1m": {"akshare": 100},
    "5m": {"baostock": 100, "akshare": 90},
    "15m": {"baostock": 100, "akshare": 90},
    "30m": {"baostock": 100, "akshare": 90},
    "60m": {"baostock": 100, "akshare": 90},
    "1d": {"baostock": 100, "akshare": 90},
    "1w": {"baostock": 100, "akshare": 90},
    "1mo": {"baostock": 100, "akshare": 90},
}

# =========================
# TDX sector configuration
# =========================
TDX_SECTOR_HOST = os.getenv("TDX_SECTOR_HOST", "").strip()
TDX_SECTOR_PORT = int(os.getenv("TDX_SECTOR_PORT", "7709"))
TDX_SECTOR_TIMEOUT = float(os.getenv("TDX_SECTOR_TIMEOUT", "3"))
TDX_SECTOR_MAX_HOSTS = int(os.getenv("TDX_SECTOR_MAX_HOSTS", "8"))
TDX_SECTOR_CACHE_HOURS = float(os.getenv("TDX_SECTOR_CACHE_HOURS", "24"))


# =========================
# Monitoring configuration (alerts + dashboard)
# =========================
def _parse_bool_setting(name: str, default: str = "false") -> bool:
    raw = os.getenv(name, default).strip().lower()
    if raw in {"true", "1", "yes"}:
        return True
    if raw in {"false", "0", "no"}:
        return False
    raise ValueError(
        f"{name} must be one of true/false, 1/0, yes/no."
    )


def _positive_float_setting(name: str, default: str) -> float:
    value = float(os.getenv(name, default))
    if value <= 0:
        raise ValueError(f"{name} must be > 0.")
    return value


def _positive_int_setting(name: str, default: str) -> int:
    value = int(os.getenv(name, default))
    if value <= 0:
        raise ValueError(f"{name} must be > 0.")
    return value


DAILY_ARCHIVE_ALERT_DIR = _resolve_path(
    os.getenv("DAILY_ARCHIVE_ALERT_DIR"),
    ARCHIVE_STATE_DIR / "alerts",
)
DAILY_ARCHIVE_ALERT_WEBHOOK_URL = os.getenv(
    "DAILY_ARCHIVE_ALERT_WEBHOOK_URL", ""
).strip()
DAILY_ARCHIVE_ALERT_WEBHOOK_TIMEOUT = _positive_float_setting(
    "DAILY_ARCHIVE_ALERT_WEBHOOK_TIMEOUT", "5"
)
DAILY_ARCHIVE_DASHBOARD_DIR = _resolve_path(
    os.getenv("DAILY_ARCHIVE_DASHBOARD_DIR"),
    ARCHIVE_STATE_DIR / "dashboard",
)
DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS = _positive_int_setting(
    "DAILY_ARCHIVE_DASHBOARD_RECENT_DAYS", "30"
)
DAILY_ARCHIVE_ALERT_ON_SUCCESS = _parse_bool_setting(
    "DAILY_ARCHIVE_ALERT_ON_SUCCESS", "false"
)


# =========================
# Trading calendar sync configuration
# =========================
TRADING_CALENDAR_AUTO_SYNC = os.getenv(
    "TRADING_CALENDAR_AUTO_SYNC", "true"
).strip().lower() in ("true", "1", "yes")
TRADING_CALENDAR_SYNC_SOURCE = os.getenv(
    "TRADING_CALENDAR_SYNC_SOURCE", "auto"
).strip().lower()
TRADING_CALENDAR_SYNC_START = os.getenv(
    "TRADING_CALENDAR_SYNC_START", "2020-01-01"
).strip()
TRADING_CALENDAR_FUTURE_DAYS = int(
    os.getenv("TRADING_CALENDAR_FUTURE_DAYS", "370")
)
TRADING_CALENDAR_MAX_AGE_DAYS = int(
    os.getenv("TRADING_CALENDAR_MAX_AGE_DAYS", "7")
)
TRADING_CALENDAR_SYNC_TIMEOUT = float(
    os.getenv("TRADING_CALENDAR_SYNC_TIMEOUT", "20")
)

if TRADING_CALENDAR_FUTURE_DAYS < 0:
    raise ValueError("TRADING_CALENDAR_FUTURE_DAYS must be >= 0.")
if TRADING_CALENDAR_MAX_AGE_DAYS < 0:
    raise ValueError("TRADING_CALENDAR_MAX_AGE_DAYS must be >= 0.")
if TRADING_CALENDAR_SYNC_TIMEOUT <= 0:
    raise ValueError("TRADING_CALENDAR_SYNC_TIMEOUT must be > 0.")

for _dir in [DAILY_ARCHIVE_ALERT_DIR, DAILY_ARCHIVE_DASHBOARD_DIR]:
    _dir.mkdir(parents=True, exist_ok=True)
