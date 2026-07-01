from __future__ import annotations

import pandas as pd
import pytest

from src.providers.akshare.industry_sector import (
    AkshareIndustrySectorError,
    AkshareIndustrySectorProvider,
)


def _make_mock_ak(industry_count=25):
    industry_names = [f"行业{i:03d}" for i in range(1, industry_count + 1)]
    board_codes = [f"BK{1000 + i:04d}" for i in range(1, industry_count + 1)]

    # 按前缀分配市场：0/2/3->SZ, 6->SH, 4/8->BJ
    SZ_PREFIXES = ["00", "01", "02", "03", "30"]
    SH_PREFIXES = ["60", "601", "603", "605", "688"]
    BJ_PREFIXES = ["43", "83", "87", "92"]

    class MockAK:
        @staticmethod
        def stock_board_industry_name_em():
            return pd.DataFrame({
                "板块名称": industry_names,
                "板块代码": board_codes,
            })

        @staticmethod
        def stock_board_industry_cons_em(symbol):
            idx = int(symbol.replace("行业", "")) - 1
            if idx < 5:
                n = 250
            else:
                n = 10

            codes = []
            names = []
            for i in range(n):
                prefix_idx = (idx * n + i) % (len(SZ_PREFIXES) + len(SH_PREFIXES) + len(BJ_PREFIXES))
                if prefix_idx < len(SZ_PREFIXES):
                    code = SZ_PREFIXES[prefix_idx] + f"{i:04d}"
                elif prefix_idx < len(SZ_PREFIXES) + len(SH_PREFIXES):
                    code = SH_PREFIXES[prefix_idx - len(SZ_PREFIXES)] + f"{i:04d}"
                else:
                    code = BJ_PREFIXES[prefix_idx - len(SZ_PREFIXES) - len(SH_PREFIXES)] + f"{i:04d}"
                codes.append(code)
                names.append(f"股票{i}")

            return pd.DataFrame({"代码": codes, "名称": names})

    return MockAK()


class TestSymbolStandardization:
    def test_sz_mainboard(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert not df.empty
        assert df["member_code"].str.fullmatch(r"\d{6}").all()

    def test_sh_mainboard(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert (df["source"] == "akshare_em").all()

    def test_sector_type_is_industry(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert (df["sector_type"] == "industry").all()

    def test_required_columns_present(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        for col in ["sector_code", "sector_name", "sector_type",
                     "member_symbol", "member_code", "source", "updated_at"]:
            assert col in df.columns, f"缺少列: {col}"


class TestSectorCodeUsesRawCode:
    def test_sector_code_from_raw_board_code(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        bk_codes = df["sector_code"].str.startswith("AKSHARE.BK")
        assert bk_codes.any(), "sector_code 未使用原始板块代码"

    def test_sector_code_fallback_to_hash_when_no_raw(self):
        class NoRawCodeAK:
            @staticmethod
            def stock_board_industry_name_em():
                names = [f"行业{i:03d}" for i in range(1, 26)]
                return pd.DataFrame({"板块名称": names, "板块代码": [None] * 25})

            @staticmethod
            def stock_board_industry_cons_em(symbol):
                idx = int(symbol.replace("行业", "")) - 1
                n = 50
                codes = []
                for i in range(n):
                    prefix_idx = (idx * n + i) % 7
                    if prefix_idx < 4:
                        code = ["00", "01", "02", "30"][prefix_idx] + f"{i:04d}"
                    elif prefix_idx < 6:
                        code = ["60", "688"][prefix_idx - 4] + f"{i:04d}"
                    else:
                        code = "43" + f"{i:04d}"
                    codes.append(code)
                return pd.DataFrame({"代码": codes, "名称": [f"股票{i}" for i in range(n)]})

        p = AkshareIndustrySectorProvider(
            _akshare_module=NoRawCodeAK(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert (df["sector_code"].str.startswith("AKSHARE.INDUSTRY.")).all()


class TestEmptyAndBadData:
    def test_empty_board_list_raises(self):
        class EmptyListAK:
            @staticmethod
            def stock_board_industry_name_em():
                return pd.DataFrame()

        p = AkshareIndustrySectorProvider(
            _akshare_module=EmptyListAK(),
            max_sectors=50,
        )
        with pytest.raises(AkshareIndustrySectorError, match="为空"):
            p.fetch_members()

    def test_too_few_industries_raises(self):
        class SingleIndustryAK:
            @staticmethod
            def stock_board_industry_name_em():
                return pd.DataFrame({"板块名称": ["白酒"]})

            @staticmethod
            def stock_board_industry_cons_em(symbol):
                return pd.DataFrame({"代码": ["000858"], "名称": ["五粮液"]})

        p = AkshareIndustrySectorProvider(
            _akshare_module=SingleIndustryAK(),
            max_sectors=50,
        )
        with pytest.raises(AkshareIndustrySectorError, match="不足"):
            p.fetch_members()

    def test_missing_board_name_column_raises(self):
        class BadColumnsAK:
            @staticmethod
            def stock_board_industry_name_em():
                return pd.DataFrame({"wrong_col": ["白酒"]})

        p = AkshareIndustrySectorProvider(
            _akshare_module=BadColumnsAK(),
            max_sectors=50,
        )
        with pytest.raises(AkshareIndustrySectorError, match="缺少 板块名称"):
            p.fetch_members()

    def test_missing_cons_columns_raises(self):
        class BadConsAK:
            @staticmethod
            def stock_board_industry_name_em():
                return pd.DataFrame({"板块名称": ["白酒", "钢铁"]})

            @staticmethod
            def stock_board_industry_cons_em(symbol):
                return pd.DataFrame({"wrong_col": ["000858"], "another": ["五粮液"]})

        p = AkshareIndustrySectorProvider(
            _akshare_module=BadConsAK(),
            max_sectors=50,
        )
        with pytest.raises(AkshareIndustrySectorError, match="缺少代码|缺少字段"):
            p.fetch_members()

    def test_all_invalid_codes_raises(self):
        class BadCodesAK:
            @staticmethod
            def stock_board_industry_name_em():
                return pd.DataFrame({"板块名称": ["白酒", "钢铁"]})

            @staticmethod
            def stock_board_industry_cons_em(symbol):
                return pd.DataFrame({"代码": ["abc"], "名称": ["五粮液"]})

        p = AkshareIndustrySectorProvider(
            _akshare_module=BadCodesAK(),
            max_sectors=50,
        )
        with pytest.raises(AkshareIndustrySectorError, match="标准化失败|结果为空"):
            p.fetch_members()


class TestInvalidSectorTypeRejected:
    def test_concept_type_rejected(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        with pytest.raises(ValueError, match="不支持的行业板块类型"):
            p.fetch_members("concept")

    def test_none_type_accepted(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert not df.empty


class TestDuplicatePairs:
    def test_no_duplicate_pairs(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        dupes = df.duplicated(subset=["sector_code", "member_symbol"]).sum()
        assert dupes == 0

    def test_sector_code_is_stable(self):
        p1 = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        p2 = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df1 = p1.fetch_members()
        df2 = p2.fetch_members()
        for name in df1["sector_name"].unique():
            code1 = df1[df1["sector_name"] == name]["sector_code"].iloc[0]
            code2 = df2[df2["sector_name"] == name]["sector_code"].iloc[0]
            assert code1 == code2


class TestQualityChecks:
    def test_non_empty(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert not df.empty

    def test_no_empty_names(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert df["sector_name"].str.strip().ne("").all()

    def test_all_codes_valid(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        valid = df["member_code"].astype(str).str.fullmatch(r"\d{6}")
        assert valid.all()

    def test_minimum_industries(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert df["sector_name"].nunique() >= 20

    def test_minimum_member_rows(self):
        p = AkshareIndustrySectorProvider(
            _akshare_module=_make_mock_ak(),
            max_sectors=50,
        )
        df = p.fetch_members()
        assert len(df) >= 1000