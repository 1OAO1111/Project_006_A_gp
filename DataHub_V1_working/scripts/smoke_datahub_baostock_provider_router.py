from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.smoke_provider_router_utils import (
    is_transient_online_error,
    print_and_validate_provider_router_result,
)


def main() -> int:
    if os.getenv("DATAHUB_RUN_BAOSTOCK_ONLINE") != "1":
        print(
            "SKIPPED: set DATAHUB_RUN_BAOSTOCK_ONLINE=1 "
            "to run BaoStock ProviderRouter online smoke."
        )
        return 0

    from src.datahub import DataHub
    from src.providers.bar_provider_router_factory import (
        build_default_bar_provider_router,
    )

    router = build_default_bar_provider_router(
        enabled_providers=["baostock"],
    )

    hub = DataHub(
        enable_bar_provider_router=False,
        bar_provider_router=router,
    )

    try:
        df = hub.get_bars(
            "000001.SZ",
            "1d",
            "2024-01-01",
            "2024-01-31",
            source="baostock",
        )
    except Exception as exc:
        if is_transient_online_error(exc):
            print(
                "SKIPPED: BaoStock online endpoint "
                f"temporarily unavailable: {exc}"
            )
            return 0
        raise
    finally:
        hub.close()

    print_and_validate_provider_router_result(
        df,
        expected_source="baostock",
        smoke_name="BaoStock ProviderRouter smoke",
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
