from __future__ import annotations

import os

import pandas as pd
import pytest

from src.providers.akshare.industry_sector import (
    AkshareIndustrySectorError,
    AkshareIndustrySectorProvider,
)


def _run_akshare_industry_online() -> bool:
    return os.getenv("DATAHUB_RUN_AKSHARE_INDUSTRY_ONLINE") == "1"


def _is_transient_akshare_error(exc: Exception) -> bool:
    msg = str(exc)
    transient_keywords = [
        "Connection aborted",
        "Connection reset",
        "RemoteDisconnected",
        "Read timed out",
        "Max retries exceeded",
        "temporarily unavailable",
        "timed out",
        经要讨中文理",
        机戋戂号.