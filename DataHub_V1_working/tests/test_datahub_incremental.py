import pytest
import pandas as pd

pytestmark = pytest.mark.integration

from src.datahub import DataHub
from src.manifest import ManifestManager
from src.storage import StorageManager


ALL_FREQS = {
    "1m", "5m", "15m", "30m", "60m",
    "1d", "1w", "1mo",
}


def _make_bars(symbol, freq, dates):
    """??????? bars DataFrame?"""
    n = len(dates)
    opens = [10.0 + i * 0.1 for i in range(n)]
    closes = [10.5 + i * 0.1 for i in range(n)]
    df = pd.DataFrame({
        "symbol": [symbol] * n,
        "market": ["SZ"] * n,
        "datetime": pd.to_datetime(dates),
        "freq": [freq] * n,
        "open": opens,
        "high": [o + 0.5 for o in opens],
        "low": [o - 0.5 for o in opens],
        "close": closes,
        "volume": [1000] * n,
        "amount": [10000.0] * n,
        "source": ["mock"] * n,
        "adjust": ["none"] * n,
    })
    return df


def _register_mock_source(hub):
    """?? mock ???? router ? capabilities ? priority?"""
    hub.router.capabilities["mock"] = ALL_FREQS
    for freq in ALL_FREQS:
        hub.router.base_priority[freq]["mock"] = 100


class MockSource:
    """?????????????"""

    def __init__(self, data_map):
        self.data_map = data_map
        self.call_count = 0

    def fetch_bars(self, symbol, freq, start, end, adjust):
        self.call_count += 1
        key = (symbol, freq, str(start), str(end))
        if key in self.data_map:
            return self.data_map[key]
        # Fuzzy match: try matching with date-only keys
        start_str = str(start)
        end_str = str(end)
        for k, v in self.data_map.items():
            if k[0] == symbol and k[1] == freq:
                k_start = str(k[2])
                k_end = str(k[3])
                if (k_start.rstrip(' 00:00:00') == start_str.rstrip(' 00:00:00') and
                    k_end.rstrip(' 00:00:00') == end_str.rstrip(' 00:00:00')):
                    return v
        return pd.DataFrame({
            "symbol": pd.Series(dtype="string"),
            "market": pd.Series(dtype="string"),
            "datetime": pd.Series(dtype="datetime64[ns]"),
            "freq": pd.Series(dtype="string"),
            "open": pd.Series(dtype="float64"),
            "high": pd.Series(dtype="float64"),
            "low": pd.Series(dtype="float64"),
            "close": pd.Series(dtype="float64"),
            "volume": pd.Series(dtype="int64"),
            "amount": pd.Series(dtype="float64"),
            "source": pd.Series(dtype="string"),
            "adjust": pd.Series(dtype="string"),
        })


# ===== 1d ???? =====

class TestDailyIncremental:
    def test_repeat_request_no_new_fetch_log(self, tmp_path):
        """1d ?????????? fetch_log?"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1d",
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1d", "2024-01-02", "2024-01-05"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-02", end="2024-01-05",
            adjust="none",
        )
        assert len(df1) == 4

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-02", end="2024-01-05",
            adjust="none",
        )
        assert len(df2) == 4

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 1
        assert mock_source.call_count == 1

        hub.close()

    def test_start_from_non_trading_day_no_empty(self, tmp_path):
        """1d ??????????????? empty?"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1d",
            ["2024-01-02", "2024-01-03"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1d", "2024-01-02", "2024-01-03"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df = hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-01", end="2024-01-03",
            adjust="none",
        )
        assert len(df) >= 1

        log = hub.get_fetch_log(limit=100)
        success_rows = log[log["status"] == "success"]
        empty_rows = log[log["status"] == "empty"]
        assert len(success_rows) >= 1
        assert len(empty_rows) == 0

        hub.close()


# ===== 5m ????? =====

class Test5mIncremental:
    def test_repeat_request_cache_hit(self, tmp_path):
        """5m ?????????????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "5m",
            ["2024-01-02 09:30:00", "2024-01-02 09:35:00",
             "2024-01-02 09:40:00", "2024-01-02 09:45:00"],
        )

        mock_source = MockSource({
            ("000001.SZ", "5m", "2024-01-02 09:30:00", "2024-01-02 09:45:00"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:45:00",
            adjust="none",
        )
        assert len(df1) == 4

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:45:00",
            adjust="none",
        )
        assert len(df2) == 4

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 1
        assert mock_source.call_count == 1

        hub.close()


# ===== 1w ???? =====

class TestWeeklyIncremental:
    def test_right_increment_requested_start_boundary(self, tmp_path):
        """1w ?????? requested_start ?????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars1 = _make_bars(
            "000001.SZ", "1w",
            ["2024-01-01", "2024-01-08"],
        )

        bars2 = _make_bars(
            "000001.SZ", "1w",
            ["2024-01-15", "2024-01-22"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1w", "2024-01-01", "2024-01-08"): bars1,
            ("000001.SZ", "1w", "2024-01-15", "2024-01-22"): bars2,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
        )
        assert len(df1) == 2

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-22",
            adjust="none",
        )
        assert len(df2) == 4

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 2

        second_row = log.iloc[0]
        assert str(second_row["requested_start"]) == "2024-01-15 00:00:00"

        hub.close()

    def test_repeat_request_no_new_fetch_log(self, tmp_path):
        """1w ???????? fetch_log?"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1w",
            ["2024-01-01", "2024-01-08"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1w", "2024-01-01", "2024-01-08"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
        )
        assert len(df1) == 2

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
        )
        assert len(df2) == 2

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 1
        assert mock_source.call_count == 1

        hub.close()


# ===== 1mo ???? =====

class TestMonthlyIncremental:
    def test_right_increment_requested_start_boundary(self, tmp_path):
        """1mo ?????? requested_start ?????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars1 = _make_bars(
            "000001.SZ", "1mo",
            ["2024-01-31"],
        )

        bars2 = _make_bars(
            "000001.SZ", "1mo",
            ["2024-02-29"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1mo", "2024-01-01", "2024-01-31"): bars1,
            ("000001.SZ", "1mo", "2024-02-01", "2024-02-29"): bars2,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
        )
        assert len(df1) == 1

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-02-29",
            adjust="none",
        )
        assert len(df2) == 2

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 2

        second_row = log.iloc[0]
        assert str(second_row["requested_start"]) == "2024-02-01 00:00:00"

        hub.close()

    def test_repeat_request_no_new_fetch_log(self, tmp_path):
        """1mo ???????? fetch_log?"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1mo",
            ["2024-01-31"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1mo", "2024-01-01", "2024-01-31"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
        )
        assert len(df1) == 1

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
        )
        assert len(df2) == 1

        log = hub.get_fetch_log(limit=100)
        assert len(log) == 1
        assert mock_source.call_count == 1

        hub.close()


# ===== duplicates = 0 ?? =====

class TestDuplicatesZero:
    def test_all_freqs_no_duplicate_datetimes(self, tmp_path):
        """????????? datetime ?????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={},
        )

        # 5m
        bars_5m = _make_bars(
            "000001.SZ", "5m",
            ["2024-01-02 09:30:00", "2024-01-02 09:35:00"],
        )
        hub.sources["mock"] = MockSource({
            ("000001.SZ", "5m", "2024-01-02 09:30:00", "2024-01-02 09:35:00"): bars_5m,
        })
        _register_mock_source(hub)
        df_5m = hub.get_bars(
            symbol="000001.SZ", freq="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:35:00",
            adjust="none",
        )
        assert df_5m["datetime"].is_unique

        # 1d
        bars_1d = _make_bars(
            "000001.SZ", "1d",
            ["2024-01-02", "2024-01-03"],
        )
        hub.sources["mock"] = MockSource({
            ("000001.SZ", "1d", "2024-01-02", "2024-01-03"): bars_1d,
        })
        _register_mock_source(hub)
        df_1d = hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-02", end="2024-01-03",
            adjust="none",
        )
        assert df_1d["datetime"].is_unique

        # 1w
        bars_1w = _make_bars(
            "000001.SZ", "1w",
            ["2024-01-01", "2024-01-08"],
        )
        hub.sources["mock"] = MockSource({
            ("000001.SZ", "1w", "2024-01-01", "2024-01-08"): bars_1w,
        })
        _register_mock_source(hub)
        df_1w = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
        )
        assert df_1w["datetime"].is_unique

        # 1mo
        bars_1mo = _make_bars(
            "000001.SZ", "1mo",
            ["2024-01-31"],
        )
        hub.sources["mock"] = MockSource({
            ("000001.SZ", "1mo", "2024-01-01", "2024-01-31"): bars_1mo,
        })
        _register_mock_source(hub)
        df_1mo = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
        )
        assert df_1mo["datetime"].is_unique

        hub.close()


# ===== empty_before == empty_after ?? =====

class TestEmptyBeforeAfter:
    def test_5m_empty_before_equals_empty_after(self, tmp_path):
        """5m ???? empty ???????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "5m",
            ["2024-01-02 09:30:00", "2024-01-02 09:35:00"],
        )

        mock_source = MockSource({
            ("000001.SZ", "5m", "2024-01-02 09:30:00", "2024-01-02 09:35:00"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        log_before = hub.get_fetch_log(limit=100)
        empty_before = len(log_before[log_before["status"] == "empty"])

        hub.get_bars(
            symbol="000001.SZ", freq="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:35:00",
            adjust="none",
        )

        hub.get_bars(
            symbol="000001.SZ", freq="5m",
            start="2024-01-02 09:30:00",
            end="2024-01-02 09:35:00",
            adjust="none",
        )

        log_after = hub.get_fetch_log(limit=100)
        empty_after = len(log_after[log_after["status"] == "empty"])
        assert empty_before == empty_after

        hub.close()

    def test_1d_empty_before_equals_empty_after(self, tmp_path):
        """1d ???? empty ???????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1d",
            ["2024-01-02", "2024-01-03"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1d", "2024-01-02", "2024-01-03"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        log_before = hub.get_fetch_log(limit=100)
        empty_before = len(log_before[log_before["status"] == "empty"])

        hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-02", end="2024-01-03",
            adjust="none",
        )

        hub.get_bars(
            symbol="000001.SZ", freq="1d",
            start="2024-01-02", end="2024-01-03",
            adjust="none",
        )

        log_after = hub.get_fetch_log(limit=100)
        empty_after = len(log_after[log_after["status"] == "empty"])
        assert empty_before == empty_after

        hub.close()


# ===== force_refresh ?? =====

class TestForceRefresh:
    def test_1w_force_refresh_fetches_again(self, tmp_path):
        """1w force_refresh ??????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1w",
            ["2024-01-01", "2024-01-08"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1w", "2024-01-01", "2024-01-08"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
        )
        assert len(df1) == 2
        first_count = mock_source.call_count

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1w",
            start="2024-01-01", end="2024-01-08",
            adjust="none",
            force_refresh=True,
        )
        assert len(df2) == 2
        assert mock_source.call_count > first_count

        hub.close()

    def test_1mo_force_refresh_fetches_again(self, tmp_path):
        """1mo force_refresh ??????"""
        duckdb_path = tmp_path / "test.duckdb"
        processed_dir = tmp_path / "processed"
        raw_dir = tmp_path / "raw"
        processed_dir.mkdir(parents=True)
        raw_dir.mkdir(parents=True)

        bars = _make_bars(
            "000001.SZ", "1mo",
            ["2024-01-31"],
        )

        mock_source = MockSource({
            ("000001.SZ", "1mo", "2024-01-01", "2024-01-31"): bars,
        })

        hub = DataHub(
            storage=StorageManager(
                processed_dir=processed_dir,
                raw_dir=raw_dir,
                duckdb_path=duckdb_path,
            ),
            manifest=ManifestManager(duckdb_path=duckdb_path),
            sources={"mock": mock_source},
        )
        _register_mock_source(hub)

        df1 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
        )
        assert len(df1) == 1
        first_count = mock_source.call_count

        df2 = hub.get_bars(
            symbol="000001.SZ", freq="1mo",
            start="2024-01-01", end="2024-01-31",
            adjust="none",
            force_refresh=True,
        )
        assert len(df2) == 1
        assert mock_source.call_count > first_count

        hub.close()

