# src/config.py

from pathlib import Path
from dotenv import load_dotenv
import os

# 项目根目录：DataHub_V1
PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
DUCKDB_DIR = DATA_DIR / "duckdb"
DUCKDB_PATH = DUCKDB_DIR / "market.duckdb"

ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(ENV_PATH)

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

for path in [DATA_DIR, RAW_DIR, PROCESSED_DIR, DUCKDB_DIR]:
    path.mkdir(parents=True, exist_ok=True)

# =========================
# 数据源健康度配置
# =========================

SOURCE_HEALTH_ALPHA = float(
    os.getenv("SOURCE_HEALTH_ALPHA", "0.20")
)

SOURCE_FAILURE_THRESHOLD = int(
    os.getenv("SOURCE_FAILURE_THRESHOLD", "3")
)

SOURCE_COOLDOWN_SECONDS = int(
    os.getenv("SOURCE_COOLDOWN_SECONDS", "300")
)


# =========================
# 数据源能力表
# =========================

SOURCE_CAPABILITIES = {
    "akshare": {
        "1m",
        "5m",
        "15m",
        "30m",
        "60m",
        "1d",
        "1w",
        "1mo",
    },
    "baostock": {
        "5m",
        "15m",
        "30m",
        "60m",
        "1d",
        "1w",
        "1mo",
    },
}


# =========================
# 基础优先级
# =========================

SOURCE_BASE_PRIORITY = {
    "1m": {
        "akshare": 100,
    },
    "5m": {
        "baostock": 100,
        "akshare": 90,
    },
    "15m": {
        "baostock": 100,
        "akshare": 90,
    },
    "30m": {
        "baostock": 100,
        "akshare": 90,
    },
    "60m": {
        "baostock": 100,
        "akshare": 90,
    },
    "1d": {
        "baostock": 100,
        "akshare": 90,
    },
    "1w": {
        "baostock": 100,
        "akshare": 90,
    },
    "1mo": {
        "baostock": 100,
        "akshare": 90,
    },
}

# =========================
# 通达信板块数据配置
# =========================

# 留空时从 pytdx 自带的 hq_hosts 中依次尝试。
TDX_SECTOR_HOST = os.getenv("TDX_SECTOR_HOST", "").strip()
TDX_SECTOR_PORT = int(os.getenv("TDX_SECTOR_PORT", "7709"))
TDX_SECTOR_TIMEOUT = float(os.getenv("TDX_SECTOR_TIMEOUT", "3"))
TDX_SECTOR_MAX_HOSTS = int(os.getenv("TDX_SECTOR_MAX_HOSTS", "8"))
TDX_SECTOR_CACHE_HOURS = float(
    os.getenv("TDX_SECTOR_CACHE_HOURS", "24")
)

