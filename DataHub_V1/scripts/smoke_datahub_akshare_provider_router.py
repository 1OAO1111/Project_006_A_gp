from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.datahub import DataHub
from src.providers.bar_provider_router_factory import build_default_bar_provider_router
from scripts.smoke_provider_router_utils import is_transient_online_error, print_and_validate_provider_router_result


def fake_existing_fetcher(**kwargs):
    raise RuntimeError("source='akshare' should not call existing fetcher")


def main():
    if os.getenv("DATAHUB_RUN_AKSHARE_BAR_ONLINE") != "1":
        print(
            "SKIPPED: set DATAHUB_RUN_AKSHARE_BAR_ONLINE=1 "
            "to run AkShare ProviderRouter online smoke."
        )
        return 0

    router = build_default_bar_provider_router(
        existing_fetcher=fake_existing_fetcher,
        include_akshare=True,
    )

    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=False,
    )

    try:
        try:
            df = hub.get_bars(
                "000001.SZ",
                "1d",
                "2024-01-01",
                "2024-01-31",
                source="akshare",
            )
        except Exception as exc:
            if is_transient_online_error(exc):
                print(f"SKIPPED: AkShare online endpoint temporarily unavailable: {exc}")
                return 0
            raise

        print(df.head())
        print(df.tail())
        print_and_validate_provider_router_result(
            df,
            expected_source="akshare",
            smoke_name="AkShare ProviderRouter smoke",
        )

    finally:
        hub.close()


if __name__ == "__main__":
    sys.exit(main())
