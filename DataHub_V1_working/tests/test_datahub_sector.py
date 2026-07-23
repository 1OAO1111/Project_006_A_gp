from unittest.mock import Mock

import pandas as pd

from src.datahub import DataHub


def make_hub():
    hub = DataHub.__new__(DataHub)
    hub.sector_manager = Mock()
    return hub


def test_get_sector_list_delegates():
    hub = make_hub()
    expected = pd.DataFrame({"sector_name": ["测试"]})
    hub.sector_manager.get_sector_list.return_value = expected
    result = hub.get_sector_list("concept", refresh=True)
    assert result is expected
    hub.sector_manager.get_sector_list.assert_called_once_with(
        sector_type="concept", refresh=True
    )


def test_get_sector_members_delegates():
    hub = make_hub()
    hub.get_sector_members("测试", "concept")
    hub.sector_manager.get_sector_members.assert_called_once_with(
        sector="测试", sector_type="concept", refresh=False
    )


def test_get_stock_sectors_delegates():
    hub = make_hub()
    hub.get_stock_sectors("000001.SZ")
    hub.sector_manager.get_stock_sectors.assert_called_once_with(
        symbol="000001.SZ", sector_type=None, refresh=False
    )


def test_refresh_sectors_delegates():
    hub = make_hub()
    hub.refresh_sectors("style")
    hub.sector_manager.refresh.assert_called_once_with(
        sector_type="style"
    )
