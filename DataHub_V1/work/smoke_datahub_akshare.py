import sys
sys.path.insert(0, 'src')

from src.datahub import DataHub
from src.providers.bar_provider_router_factory import build_default_bar_provider_router


def fake_existing_fetcher(**kwargs):
    raise RuntimeError("source='akshare' should not call existing fetcher")


def test_smoke_datahub_akshare_provider_router():
    router = build_default_bar_provider_router(
        existing_fetcher=fake_existing_fetcher,
        include_akshare=True,
    )

    hub = DataHub(
        bar_provider_router=router,
        enable_bar_provider_router=False,
    )

    try:
        df = hub.get_bars(
            '000001.SZ',
            '1d',
            '2024-01-01',
            '2024-01-31',
            source='akshare',
        )

        print(df.head())
        print(df.tail())
        print('rows:', len(df))
        print('columns:', list(df.columns))
        print(df.dtypes)

        assert df is not None
        assert not df.empty
        assert len(df) > 0
        assert {'open', 'high', 'low', 'close', 'volume'}.issubset(df.columns)
        assert df['close'].notna().any()

        print('ALL ASSERTIONS PASSED')

    finally:
        hub.close()
