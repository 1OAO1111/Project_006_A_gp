"""测试 AkshareIndustrySectorProvider 的行业层级分类逻辑。"""

import pytest

from src.providers.akshare.industry_sector import AkshareIndustrySectorProvider


class TestClassifyIndustryLevel:
    """_classify_industry_level 单元测试。"""

    @pytest.mark.parametrize(
        "name,expected",
        [
            # 二级行业
            ("白酒Ⅱ", "2"),
            ("IT服务Ⅱ", "2"),
            ("医药生物Ⅱ", "2"),
            # 三级行业
            ("白酒Ⅲ", "3"),
            ("IT服务Ⅲ", "3"),
            ("食品饮料Ⅲ", "3"),
            # 一级行业或无法判断
            ("食品饮料", None),
            ("银行", None),
            ("电子", None),
            # 边界情况
            (None, None),
            ("", None),
            ("   ", None),
            # 名称中包含 II/III 英文
            ("Tech II", "2"),
            ("Healthcare III", "3"),
        ],
    )
    def test_classify_industry_level(self, name, expected):
        result = AkshareIndustrySectorProvider._classify_industry_level(name)
        assert result == expected, f"name={name!r}, expected={expected}, got={result}"


class TestSchemaFields:
    """验证 SECTOR_MEMBER_COLUMNS 包含新字段。"""

    def test_schema_has_new_fields(self):
        from src.schemas import SECTOR_MEMBER_COLUMNS

        assert "industry_level" in SECTOR_MEMBER_COLUMNS
        assert "source_taxonomy" in SECTOR_MEMBER_COLUMNS

    def test_schema_field_order(self):
        from src.schemas import SECTOR_MEMBER_COLUMNS

        # industry_level 和 source_taxonomy 应该在最后两位
        assert SECTOR_MEMBER_COLUMNS[-2] == "industry_level"
        assert SECTOR_MEMBER_COLUMNS[-1] == "source_taxonomy"
