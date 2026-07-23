# tests/test_baostock_bar_provider_router_integration.py
from __future__ import annotations

import pandas as pd
import pytest

from src.providers.baostock_bar_provider import BaoStockBarProvider
from src.providers.bar_provider_health import BarProviderHealthRegistry
from src.providers.existing_bar_provider import ExistingBarProvider
from src.providers.health_aware_bar_provider_router import (
    HealthAwareBarProviderRouter,
)


class FakeLoginResult:
    error_code = "0"
    error_msg = ""


class FakeQueryResult:
    def __init__(
        self,
        fields: list[str],
        rows: list[list[str]],
        *,
        error_code: str = "0",
        error_msg: str = "",
    ) -> None:
        self.fields = fields
        self.rows = rows
        self.error_code = error_code
        self.error_msg = error_msg
        self._index = -1

    def next(self) -> bool:
        self._index += 1
        return self._index < len(self.rows)

    def get_row_data(self) -> list[str]:
        return self.rows[self._index]


class GoodBaoStockClient:
    def __init__(self) -> None:
        self.login_called = 0
        self.logout_called = 0
        self.query_called = 0

    def login(self) -> FakeLoginResult:
        self.login_called += 1
        return FakeLoginResult()

    def logout(self) -> None:
        self.logout_called += 1

    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        self.query_called += 1

        return FakeQueryResult(
            fields=[
                "date",
                "code",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
            ],
            rows=[
                [
                    "2024-01-02",
                    "sz.000001",
                    "10.0",
                    "11.0",
                    "9.5",
                    "10.5",
                    "1000",
                    "20000",
                ]
            ],
        )


class GoodMinuteBaoStockClient(GoodBaoStockClient):
    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        self.query_called += 1

        return FakeQueryResult(
            fields=[
                "date",
                "time",
                "code",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
            ],
            rows=[
                [
                    "2024-01-02",
                    "20240102093500000",
                    "sz.000001",
                    "10.0",
                    "11.0",
                    "9.5",
                    "10.5",
                    "1000",
                    "20000",
                ]
            ],
        )


class FailingBaoStockClient(GoodBaoStockClient):
    def query_history_k_data_plus(
        self,
        code: str,
        fields: str,
        *,
        start_date: str,
        end_date: str,
        frequency: str,
        adjustflag: str,
    ) -> FakeQueryResult:
        self.query_called += 1

        return FakeQueryResult(
            fields=[],
            rows=[],
            error_code="1",
            error_msg="baostock query failed",
        )


def fake_existing_fetcher(
    symbol: str,
    frequency: str,
    start,
    end,
    **kwargs,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "datetime": "2024-01-03",
                "open": 20.0,
                "high": 21.0,
                "low": 19.5,
                "close": 20.5,
                "volume": 2000,
                "amount": 30000,
            }
        ]
    )


def make_existing_provider() -> ExistingBarProvider:
    return ExistingBarProvider(
        fake_existing_fetcher,
        name="existing",
    )


def test_auto_prefers_baostock_when_baostock_is_first() -> None:
    client = GoodBaoStockClient()

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            make_existing_provider(),
        ],
        provider_order=["baostock", "existing"],
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "baostock"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02")

    assert client.login_called == 1
    assert client.logout_called == 1
    assert client.query_called == 1

    baostock_state = router.health.get_state("baostock", "1d")
    existing_state = router.health.get_state("existing", "1d")

    assert baostock_state.success_count == 1
    assert baostock_state.failure_count == 0
    assert existing_state.success_count == 0


def test_auto_falls_back_to_existing_when_baostock_fails() -> None:
    client = FailingBaoStockClient()

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            make_existing_provider(),
        ],
        provider_order=["baostock", "existing"],
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "existing"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-03")

    assert client.query_called == 1

    baostock_state = router.health.get_state("baostock", "1d")
    existing_state = router.health.get_state("existing", "1d")

    assert baostock_state.failure_count == 1
    assert baostock_state.consecutive_failures == 1
    assert baostock_state.status == "degraded"

    assert existing_state.success_count == 1
    assert existing_state.status == "healthy"


def test_baostock_enters_cooldown_and_auto_skips_it() -> None:
    client = FailingBaoStockClient()
    health = BarProviderHealthRegistry(
        failure_threshold=1,
        cooldown_seconds=300,
    )

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            make_existing_provider(),
        ],
        provider_order=["baostock", "existing"],
        health=health,
    )

    first_df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert first_df.loc[0, "source"] == "existing"
    assert client.query_called == 1

    baostock_state = health.get_state("baostock", "1d")
    assert baostock_state.status == "cooldown"
    assert baostock_state.cooldown_until is not None

    second_df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert second_df.loc[0, "source"] == "existing"

    # baostock should be skipped during cooldown, so no second query.
    assert client.query_called == 1

    existing_state = health.get_state("existing", "1d")
    assert existing_state.success_count == 2


def test_explicit_baostock_ignores_cooldown_and_resets_health_on_success() -> None:
    client = GoodBaoStockClient()
    health = BarProviderHealthRegistry(
        failure_threshold=1,
        cooldown_seconds=300,
    )

    health.record_failure("baostock", "1d")
    assert health.is_available("baostock", "1d") is False

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            make_existing_provider(),
        ],
        provider_order=["baostock", "existing"],
        health=health,
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="baostock",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "baostock"
    assert client.query_called == 1

    baostock_state = health.get_state("baostock", "1d")
    assert baostock_state.status == "healthy"
    assert baostock_state.consecutive_failures == 0
    assert baostock_state.cooldown_until is None
    assert baostock_state.success_count == 1


def test_provider_order_can_make_existing_primary() -> None:
    client = GoodBaoStockClient()

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            make_existing_provider(),
        ],
        provider_order=["existing", "baostock"],
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="1d",
        start="2024-01-01",
        end="2024-01-31",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "existing"

    # baostock should not be called because existing is first and succeeds.
    assert client.login_called == 0
    assert client.query_called == 0


def test_minute_frequency_can_route_to_baostock() -> None:
    client = GoodMinuteBaoStockClient()

    existing_daily_only = ExistingBarProvider(
        fake_existing_fetcher,
        name="existing",
        supported_frequencies={"1d"},
    )

    router = HealthAwareBarProviderRouter(
        [
            BaoStockBarProvider(baostock_client=client),
            existing_daily_only,
        ],
        provider_order=["existing", "baostock"],
    )

    df = router.get_bars(
        symbol="000001.SZ",
        frequency="5m",
        start="2024-01-02",
        end="2024-01-02",
        source="auto",
    )

    assert len(df) == 1
    assert df.loc[0, "source"] == "baostock"
    assert df.loc[0, "datetime"] == pd.Timestamp("2024-01-02 09:35:00")

    assert client.query_called == 1
