from __future__ import annotations

from src.datahub import DataHub


class FakeBarProviderRouter:
    def __init__(self):
        self.closed = False
        self.called = []

    def close(self):
        self.closed = True
        self.called.append("close")

    def get_bars(self, *args, **kwargs):
        raise AssertionError("DataHub.get_bars must not use provider_router in step 14")

    def fetch_bars(self, *args, **kwargs):
        raise AssertionError("DataHub.get_bars must not use provider_router in step 14")

    def query(self, *args, **kwargs):
        raise AssertionError("DataHub must not query provider_router in step 14")


def test_datahub_can_hold_sidecar_bar_provider_router():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    try:
        assert h.bar_provider_router is router
        assert h.has_bar_provider_router() is True
    finally:
        h.close()


def test_datahub_without_sidecar_router_reports_false():
    h = DataHub()

    try:
        assert h.bar_provider_router is None
        assert h.has_bar_provider_router() is False
    finally:
        h.close()


def test_datahub_can_replace_sidecar_bar_provider_router():
    router_1 = FakeBarProviderRouter()
    router_2 = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router_1)

    try:
        assert h.bar_provider_router is router_1
        assert h.has_bar_provider_router() is True

        h.set_bar_provider_router(router_2)

        assert h.bar_provider_router is router_2
        assert h.has_bar_provider_router() is True
        assert router_1.closed is False
    finally:
        h.close()


def test_datahub_can_clear_sidecar_bar_provider_router():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    try:
        assert h.has_bar_provider_router() is True

        h.set_bar_provider_router(None)

        assert h.bar_provider_router is None
        assert h.has_bar_provider_router() is False
    finally:
        h.close()

    assert router.closed is False


def test_datahub_close_closes_sidecar_bar_provider_router():
    router = FakeBarProviderRouter()

    h = DataHub(bar_provider_router=router)

    assert router.closed is False

    h.close()

    assert router.closed is True
    assert router.called == ["close"]


def test_close_bar_provider_router_is_noop_without_router():
    h = DataHub()

    try:
        h.close_bar_provider_router()
        assert h.bar_provider_router is None
    finally:
        h.close()


def test_close_bar_provider_router_is_noop_when_router_has_no_close():
    class RouterWithoutClose:
        pass

    router = RouterWithoutClose()
    h = DataHub(bar_provider_router=router)

    try:
        h.close_bar_provider_router()
        assert h.bar_provider_router is router
    finally:
        h.close()
