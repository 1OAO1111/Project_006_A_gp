import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from src.datahub import DataHub


class TestDataHubSmokeTests:
    """DataHub smoke tests: verify core chains survive refactoring."""

    @pytest.fixture(autouse=True)
    def _cleanup(self):
        yield
        # Ensure no open handles leak
        pass

    @pytest.mark.integration
    def test_legacy_chain_source_auto_no_router(self):
        """source='auto' without bar_provider_router must fall through to legacy chain."""
        h = DataHub()
        try:
            df = h.get_bars(
                "000001.SZ",
                "1d",
                "2024-01-01",
                "2024-01-31",
                source="auto",
            )
            assert df is not None
            assert not df.empty
            assert {"open", "high", "low", "close", "volume"}.issubset(df.columns)
        finally:
            h.close()

    @pytest.mark.integration
    def test_legacy_chain_source_akshare_no_router(self):
        """source='akshare' without bar_provider_router must fall through to legacy chain."""
        h = DataHub()
        try:
            df = h.get_bars(
                "000001.SZ",
                "1d",
                "2024-01-01",
                "2024-01-31",
                source="akshare",
                force_refresh=True,
            )
            assert df is not None
            assert not df.empty
            assert {"open", "high", "low", "close", "volume"}.issubset(df.columns)
            assert "source" in df.columns
            # Legacy chain records source in manifest
            fetch_log = h.get_fetch_log(limit=20)
            assert fetch_log is not None
        finally:
            h.close()

    def test_explicit_source_with_router_flag_disabled(self, tmp_path):
        """source='akshare' with router but flag=False should still use router (explicit source).

        This test verifies routing behavior, not AkShare online availability.
        We use a fake router to keep it offline and deterministic.
        Real AkShare connectivity belongs in integration / slow_integration tests.
        """
        import pandas as pd

        class FakeAkShareBarProviderRouter:
            def __init__(self):
                self.calls = []
                self.closed = False

            def get_bars(self, *args, **kwargs):
                request = kwargs.get('request')
                source = kwargs.get('source')

                if request is None and args:
                    request = args[0]

                self.calls.append({
                    'request': request,
                    'source': source,
                })

                symbol = getattr(request, 'symbol', '000001.SZ')
                return pd.DataFrame([{
                    'symbol': symbol,
                    'datetime': pd.Timestamp('2024-01-02'),
                    'open': 10.0,
                    'high': 11.0,
                    'low': 9.5,
                    'close': 10.5,
                    'volume': 1000.0,
                    'amount': 10000.0,
                    'source': 'akshare',
                }])

            def close(self):
                self.closed = True

        router = FakeAkShareBarProviderRouter()

        h = DataHub(
            
            bar_provider_router=router,
            enable_bar_provider_router=False,
        )
        try:
            df = h.get_bars(
                '000001.SZ',
                '1d',
                '2024-01-01',
                '2024-01-31',
                source='akshare',
            )
        finally:
            h.close()

        assert not df.empty
        assert set(df['source']) == {'akshare'}

        assert len(router.calls) == 1
        assert router.calls[0]['source'] == 'akshare'

    @pytest.mark.integration
    def test_auto_source_without_router_uses_legacy(self):
        """source='auto' with router configured but flag disabled should use legacy."""
        from src.providers.bar_provider_router_factory import build_default_bar_provider_router

        def fake_existing_fetcher(**kwargs):
            raise RuntimeError("legacy fetcher should not be called")

        router = build_default_bar_provider_router(
            existing_fetcher=fake_existing_fetcher,
            include_akshare=True,
        )

        h = DataHub(
            bar_provider_router=router,
            enable_bar_provider_router=False,
        )
        try:
            df = h.get_bars(
                "000001.SZ",
                "1d",
                "2024-01-01",
                "2024-01-31",
                source="auto",
            )
            assert df is not None
            assert not df.empty
        finally:
            h.close()

    def test_bar_provider_router_property_accessors(self):
        """Test all bar_provider_router accessor methods."""
        h = DataHub()
        try:
            assert h.bar_provider_router is None
            assert h.has_bar_provider_router() is False
            assert h.is_bar_provider_router_enabled() is False

            from src.providers.bar_provider_router_factory import build_default_bar_provider_router
            router = build_default_bar_provider_router(
                existing_fetcher=lambda **kw: None,
                include_akshare=True,
            )
            h.set_bar_provider_router(router)
            assert h.bar_provider_router is router
            assert h.has_bar_provider_router() is True
            assert h.is_bar_provider_router_enabled() is False

            h.enable_bar_provider_router()
            assert h.is_bar_provider_router_enabled() is True

            h.disable_bar_provider_router()
            assert h.is_bar_provider_router_enabled() is False

            status = h.get_bar_provider_router_status()
            assert status["configured"] is True
            assert status["enabled"] is False
            assert status["router_type"] is not None

            h.set_bar_provider_router(None)
            assert h.bar_provider_router is None
            assert h.has_bar_provider_router() is False
            assert h.is_bar_provider_router_enabled() is False
        finally:
            h.close()

    def test_enable_router_without_configured_raises(self):
        """Calling enable_bar_provider_router() without a router must raise."""
        h = DataHub()
        try:
            with pytest.raises(Exception):  # BarProviderRouterNotConfiguredError
                h.enable_bar_provider_router()
        finally:
            h.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
