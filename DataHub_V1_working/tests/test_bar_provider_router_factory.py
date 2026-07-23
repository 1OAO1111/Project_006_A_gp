from __future__ import annotations

import pytest

from src.providers import bar_provider_router_factory as factory


class FakeExistingBarProvider:
    def __init__(self, *, fetcher, name="existing"):
        self.fetcher = fetcher
        self.name = name


class FakeBaoStockBarProvider:
    def __init__(self, *, baostock_client=None, auto_login=False, name="baostock"):
        self.client = baostock_client
        self.name = name
        self.auto_login = auto_login




class FakeAkShareBarProvider:
    def __init__(self, *, client=None, name="akshare"):
        self.client = client
        self.name = name
class FakeHealthRegistry:
    def __init__(self, *, failure_threshold=3, cooldown_seconds=300):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds


class FakeHealthAwareRouter:
    def __init__(self, *, providers, provider_order, health):
        self.providers = providers
        self.provider_order = provider_order
        self.health = health


@pytest.fixture(autouse=True)
def patch_factory_classes(monkeypatch):
    """
    Patch factory dependencies so these tests only verify factory wiring.

    Goals:
    1. No real network requests.
    2. No dependency on baostock installation.
    3. No reliance on real provider external behavior.
    4. Only verify Step 13 factory construction logic.
    """
    monkeypatch.setattr(factory, "ExistingBarProvider", FakeExistingBarProvider)
    monkeypatch.setattr(factory, "BaoStockBarProvider", FakeBaoStockBarProvider)
    monkeypatch.setattr(factory, "AkShareBarProvider", FakeAkShareBarProvider)
    monkeypatch.setattr(factory, "BarProviderHealthRegistry", FakeHealthRegistry)
    monkeypatch.setattr(
        factory,
        "HealthAwareBarProviderRouter",
        FakeHealthAwareRouter,
    )


def fake_existing_fetcher(*args, **kwargs):
    raise AssertionError("factory construction should not call existing_fetcher")


class FakeBaoStockClient:
    def login(self):
        raise AssertionError("factory construction should not call baostock login")

    def logout(self):
        raise AssertionError("factory construction should not call baostock logout")


class TestBuildDefaultRouter:
    """Verify basic factory wiring: providers registered, order correct, no side effects."""

    def test_build_default_router_registers_existing_and_baostock(self):
        client = FakeBaoStockClient()

        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            baostock_client=client,
        )

        assert isinstance(router, FakeHealthAwareRouter)
        assert [p.name for p in router.providers] == ["existing", "baostock"]
        assert router.provider_order == ["existing", "baostock"]

        existing_provider = router.providers[0]
        baostock_provider = router.providers[1]

        assert existing_provider.fetcher is fake_existing_fetcher
        assert baostock_provider.client is client
        assert baostock_provider.auto_login is False

    def test_provider_order_can_prefer_baostock(self):
        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            baostock_client=FakeBaoStockClient(),
            provider_order=["baostock", "existing"],
        )

        assert router.provider_order == ["baostock", "existing"]

    def test_provider_order_can_be_partial_and_missing_providers_are_appended(self):
        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            baostock_client=FakeBaoStockClient(),
            provider_order=["baostock"],
        )

        assert router.provider_order == ["baostock", "existing"]

    def test_provider_order_rejects_unknown_provider(self):
        with pytest.raises(factory.InvalidBarProviderOrderError, match="unknown"):
            factory.build_default_bar_provider_router(
                existing_fetcher=fake_existing_fetcher,
                baostock_client=FakeBaoStockClient(),
                provider_order=["tushare"],
            )

    def test_provider_order_rejects_duplicate_provider(self):
        with pytest.raises(factory.InvalidBarProviderOrderError, match="duplicate"):
            factory.build_default_bar_provider_router(
                existing_fetcher=fake_existing_fetcher,
                baostock_client=FakeBaoStockClient(),
                provider_order=["existing", "existing"],
            )

    def test_existing_fetcher_is_required_when_existing_enabled(self):
        with pytest.raises(factory.MissingExistingFetcherError):
            factory.build_default_bar_provider_router(
                baostock_client=FakeBaoStockClient(),
            )

    def test_can_build_baostock_only_router(self):
        cfg = factory.BarProviderRouterFactoryConfig(
            enable_existing=False,
            enable_baostock=True,
        )

        router = factory.build_default_bar_provider_router(
            baostock_client=FakeBaoStockClient(),
            config=cfg,
        )

        assert [p.name for p in router.providers] == ["baostock"]
        assert router.provider_order == ["baostock"]

    def test_can_build_existing_only_router(self):
        cfg = factory.BarProviderRouterFactoryConfig(
            enable_existing=True,
            enable_baostock=False,
        )

        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            config=cfg,
        )

        assert [p.name for p in router.providers] == ["existing"]
        assert router.provider_order == ["existing"]

    def test_rejects_no_enabled_provider(self):
        cfg = factory.BarProviderRouterFactoryConfig(
            enable_existing=False,
            enable_baostock=False,
        )

        with pytest.raises(factory.NoEnabledBarProviderError):
            factory.build_default_bar_provider_router(config=cfg)

    def test_health_config_is_passed_to_registry(self):
        cfg = factory.BarProviderRouterFactoryConfig(
            health_failure_threshold=5,
            health_cooldown_seconds=60,
        )

        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            baostock_client=FakeBaoStockClient(),
            config=cfg,
        )

        assert router.health.failure_threshold == 5
        assert router.health.cooldown_seconds == 60

    def test_custom_provider_names_are_supported(self):
        cfg = factory.BarProviderRouterFactoryConfig(
            existing_provider_name="legacy",
            baostock_provider_name="bs",
            provider_order=["bs", "legacy"],
        )

        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            baostock_client=FakeBaoStockClient(),
            config=cfg,
        )

        assert [p.name for p in router.providers] == ["legacy", "bs"]
        assert router.provider_order == ["bs", "legacy"]


    def test_enabled_providers_can_build_baostock_only_router(self):
        router = factory.build_default_bar_provider_router(
            baostock_client=FakeBaoStockClient(),
            enabled_providers=["baostock"],
        )

        assert [pr.name for pr in router.providers] == ["baostock"]
        assert router.provider_order == ["baostock"]

    def test_enabled_providers_can_build_existing_only_router(self):
        router = factory.build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            enabled_providers=["existing"],
        )

        assert [pr.name for pr in router.providers] == ["existing"]
        assert router.provider_order == ["existing"]

    def test_enabled_providers_preserves_baostock_order(self):
        router = factory.build_default_bar_provider_router(
            baostock_client=FakeBaoStockClient(),
            existing_fetcher=fake_existing_fetcher,
            enabled_providers=["baostock", "existing"],
        )

        # providers built in factory-internal order
        assert "baostock" in [pr.name for pr in router.providers]
        assert "existing" in [pr.name for pr in router.providers]
        # provider_order respects enabled_providers order
        assert router.provider_order == ["baostock", "existing"]

    def test_enabled_providers_can_combine_baostock_and_existing(self):
        router = factory.build_default_bar_provider_router(
            baostock_client=FakeBaoStockClient(),
            existing_fetcher=fake_existing_fetcher,
            enabled_providers=["baostock", "existing"],
        )

        names = [pr.name for pr in router.providers]
        assert "baostock" in names
        assert "existing" in names
        assert router.provider_order == ["baostock", "existing"]


class TestConstants:
    """Verify exported constants are correct."""

    def test_default_provider_order(self):
        assert factory.DEFAULT_BAR_PROVIDER_ORDER == (
            factory.DEFAULT_EXISTING_PROVIDER_NAME,
            factory.DEFAULT_BAOSTOCK_PROVIDER_NAME,
        )

    def test_default_provider_names(self):
        assert factory.DEFAULT_EXISTING_PROVIDER_NAME == "existing"
        assert factory.DEFAULT_BAOSTOCK_PROVIDER_NAME == "baostock"
