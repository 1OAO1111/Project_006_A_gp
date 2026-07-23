from __future__ import annotations

import pytest

from src.datahub import DataHub, BarProviderRouterNotConfiguredError


class FakeBarProviderRouter:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True

    def get_bars(self, *args, **kwargs):
        raise AssertionError("Step 15 must not call provider_router.get_bars")

    def fetch_bars(self, *args, **kwargs):
        raise AssertionError("Step 15 must not call provider_router.fetch_bars")

    def query(self, *args, **kwargs):
        raise AssertionError("Step 15 must not call provider_router.query")


def test_bar_provider_router_feature_flag_defaults_to_disabled():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    try:
        assert h.has_bar_provider_router() is True
        assert h.is_bar_provider_router_enabled() is False

        status = h.get_bar_provider_router_status()
        assert status["configured"] is True
        assert status["enabled"] is False
        assert status["router_type"] == "FakeBarProviderRouter"
    finally:
        h.close()


def test_can_enable_bar_provider_router_when_router_is_configured():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    try:
        h.enable_bar_provider_router()

        assert h.is_bar_provider_router_enabled() is True

        status = h.get_bar_provider_router_status()
        assert status["configured"] is True
        assert status["enabled"] is True
        assert status["router_type"] == "FakeBarProviderRouter"
    finally:
        h.close()


def test_constructor_can_enable_bar_provider_router_when_router_is_configured():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        assert h.has_bar_provider_router() is True
        assert h.is_bar_provider_router_enabled() is True

        status = h.get_bar_provider_router_status()
        assert status["configured"] is True
        assert status["enabled"] is True
        assert status["router_type"] == "FakeBarProviderRouter"
    finally:
        h.close()


def test_enable_bar_provider_router_without_router_raises():
    h = DataHub()

    try:
        with pytest.raises(BarProviderRouterNotConfiguredError):
            h.enable_bar_provider_router()

        assert h.has_bar_provider_router() is False
        assert h.is_bar_provider_router_enabled() is False

        status = h.get_bar_provider_router_status()
        assert status["configured"] is False
        assert status["enabled"] is False
        assert status["router_type"] is None
    finally:
        h.close()


def test_constructor_enable_without_router_raises():
    with pytest.raises(BarProviderRouterNotConfiguredError):
        DataHub(enable_bar_provider_router=True)


def test_can_disable_bar_provider_router():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        assert h.is_bar_provider_router_enabled() is True

        h.disable_bar_provider_router()

        assert h.has_bar_provider_router() is True
        assert h.is_bar_provider_router_enabled() is False

        status = h.get_bar_provider_router_status()
        assert status["configured"] is True
        assert status["enabled"] is False
    finally:
        h.close()


def test_clearing_router_disables_feature_flag():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    try:
        assert h.is_bar_provider_router_enabled() is True

        h.set_bar_provider_router(None)

        assert h.has_bar_provider_router() is False
        assert h.is_bar_provider_router_enabled() is False

        status = h.get_bar_provider_router_status()
        assert status["configured"] is False
        assert status["enabled"] is False
        assert status["router_type"] is None
    finally:
        h.close()


def test_replacing_router_keeps_enabled_flag_when_already_enabled():
    router_1 = FakeBarProviderRouter()
    router_2 = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router_1,
        enable_bar_provider_router=True,
    )

    try:
        assert h.is_bar_provider_router_enabled() is True

        h.set_bar_provider_router(router_2)

        assert h.bar_provider_router is router_2
        assert h.has_bar_provider_router() is True
        assert h.is_bar_provider_router_enabled() is True

        status = h.get_bar_provider_router_status()
        assert status["configured"] is True
        assert status["enabled"] is True
        assert status["router_type"] == "FakeBarProviderRouter"
    finally:
        h.close()


def test_replacing_router_does_not_auto_enable_when_disabled():
    router_1 = FakeBarProviderRouter()
    router_2 = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router_1)

    try:
        assert h.is_bar_provider_router_enabled() is False

        h.set_bar_provider_router(router_2)

        assert h.bar_provider_router is router_2
        assert h.has_bar_provider_router() is True
        assert h.is_bar_provider_router_enabled() is False
    finally:
        h.close()


def test_close_still_closes_router_when_feature_flag_enabled():
    router = FakeBarProviderRouter()

    h = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=True,
    )

    assert router.closed is False

    h.close()

    assert router.closed is True
