from __future__ import annotations

import re

import hashlib
from typing import Callable

import pandas as pd

from src.schemas import SECTOR_MEMBER_COLUMNS
from src.symbols import SymbolNormalizer


class AkshareIndustrySectorError(RuntimeError):
    """AKShare 行业板块模块统一异常。"""


class AkshareIndustrySectorProvider:
    """
    使用 AKShare 东方财富接口获取行业板块数据。

    数据来源：
    - 行业列表：ak.stock_board_industry_name_em()
    - 行业成分：ak.stock_board_industry_cons_em(symbol=板块名称)

    与通达信板块完全独立，sector_type="industry"，source="akshare_em"。
    """

    SECTOR_TYPE = "industry"
    SOURCE = "akshare_em"

    @classmethod
    def normalize_sector_type(cls, sector_type: str) -> str:
        value = str(sector_type).strip().lower()
        aliases = {
            "industry", "hy", "行业", "行业板块",
        }
        if value not in aliases:
            raise ValueError(
                f"不支持的行业板块类型: {sector_type}；只支持 industry/行业"
            )
        return "industry"

    def __init__(
        self,
        now_func: Callable[[], pd.Timestamp] | None = None,
        _akshare_module=None,
        max_sectors: int | None = None,
        min_industry_count: int = 20,
        min_member_rows: int = 1000,
    ):
        self._now_func = now_func or pd.Timestamp.now
        self._ak = _akshare_module
        self._max_sectors = max_sectors
        self._min_industry_count = min_industry_count
        self._min_member_rows = min_member_rows

    @property
    def supported_sector_types(self) -> tuple[str, ...]:
        return (self.SECTOR_TYPE,)


    @staticmethod
    def _classify_industry_level(sector_name: str) -> str | None:
        """
        根据板块名称后缀粗分行业层级。
        
        规则：
        - 包含 "III" 或 "Ⅲ" -> "3"
        - 包含 "II" 或 "Ⅱ" -> "2"
        - 其他 -> None（暂无法判断）
        
        注意：这只是基于名称后缀的粗分，不修改 Provider 主逻辑。
        更精确的判断需要依赖东方财富原始数据中的层级字段。
        """
        if sector_name is None:
            return None
        name = str(sector_name).strip()
        roman = re.findall(r"[\u2161\u2162]|III|II\b", name)
        if roman:
            marker = roman[0]
            if marker in ("\u2162", "III"):
                return "3"
            elif marker in ("\u2161", "II"):
                return "2"
        return None

    def fetch_members(self, sector_type: str | None = None) -> pd.DataFrame:
        """从 AKShare 拉取全部行业板块及其成分股。"""
        # Problem 1: 先判断是否注入 mock，再决定是否 import
        if self._ak is not None:
            ak = self._ak
        else:
            try:
                import akshare as ak
            except ImportError as exc:
                raise AkshareIndustrySectorError(
                    "缺少 akshare 依赖；请执行 pip install -U akshare"
                ) from exc

        # Problem 2: 校验 sector_type
        self.normalize_sector_type(sector_type or self.SECTOR_TYPE)

        now = pd.Timestamp(self._now_func())

        # 1. 获取行业列表
        try:
            board_df = ak.stock_board_industry_name_em()
        except Exception as exc:
            raise AkshareIndustrySectorError(
                f"获取行业板块列表失败: {exc}"
            ) from exc

        if board_df is None or board_df.empty:
            raise AkshareIndustrySectorError("行业板块列表为空")

        # Problem 3: 校验板块名称列
        if "板块名称" not in board_df.columns:
            raise AkshareIndustrySectorError(
                f"行业板块列表缺少 板块名称 列: {list(board_df.columns)}"
            )

        # Problem 4: max_sectors 由构造函数传入，测试可控，默认全量
        sector_names = board_df["板块名称"].astype(str).str.strip().unique()
        if self._max_sectors is not None:
            sector_names = sector_names[: self._max_sectors]
        sector_names = [n for n in sector_names if n]

        if len(sector_names) < 2:
            raise AkshareIndustrySectorError(
                f"行业板块数量不足: {len(sector_names)}"
            )

        # 收集行业代码映射（Problem 5）
        board_code_map = {}
        if "板块代码" in board_df.columns:
            for _, row in board_df[["板块名称", "板块代码"]].iterrows():
                name = str(row["板块名称"]).strip()
                raw_code = row["板块代码"]
                if name and raw_code is not None and not pd.isna(raw_code) and str(raw_code).strip():
                    board_code_map[name] = str(raw_code).strip()

        all_rows: list[dict] = []

        for name in sector_names:
            try:
                cons_df = ak.stock_board_industry_cons_em(symbol=name)
            except Exception as exc:
                raise AkshareIndustrySectorError(
                    f"获取行业 [{name}] 成分股失败: {exc}"
                ) from exc

            if cons_df is None or cons_df.empty:
                continue

            code_col = self._find_column(cons_df, ["代码", "品种代码"])
            name_col = self._find_column(cons_df, ["名称", "品种名称"])

            if code_col is None or name_col is None:
                raise AkshareIndustrySectorError(
                    f"行业 [{name}] 返回数据缺少代码/名称列: "
                    f"{list(cons_df.columns)}"
                )

            codes = cons_df[code_col].astype(str).str.strip()
            stock_names = cons_df[name_col].astype(str).str.strip()

            for code, sname in zip(codes, stock_names):
                if not code or not code.isdigit():
                    continue
                if len(code) != 6:
                    continue
                all_rows.append(
                    {
                        "sector_name": name,
                        "stock_code": code,
                        "stock_name": sname,
                    }
                )

        if not all_rows:
            raise AkshareIndustrySectorError("行业板块解析结果为空")

        frame = pd.DataFrame(all_rows)

        # 标准化股票代码
        internal_symbols = []
        for code in frame["stock_code"]:
            try:
                internal_symbols.append(SymbolNormalizer.to_internal(code))
            except ValueError:
                internal_symbols.append(None)

        frame["member_symbol"] = internal_symbols
        frame = frame[frame["member_symbol"].notna()].copy()

        if frame.empty:
            raise AkshareIndustrySectorError(
                "所有股票代码标准化失败"
            )

        # Problem 5: 优先用 AKShare 原始板块代码，兜底 hash
        def _make_sector_code(sname: str) -> str:
            raw_code = board_code_map.get(sname)
            if raw_code and str(raw_code).strip():
                return f"AKSHARE.{str(raw_code).strip()}"
            digest = hashlib.sha1(
                str(sname).encode("utf-8")
            ).hexdigest()[:12].upper()
            return f"AKSHARE.INDUSTRY.{digest}"

        frame["sector_code"] = frame["sector_name"].map(_make_sector_code)
        frame["sector_type"] = self.SECTOR_TYPE
        frame["source"] = self.SOURCE
        frame["updated_at"] = now
        
        # industry_level: 基于名称后缀粗分 (1/2/3/None)
        frame["industry_level"] = frame["sector_name"].apply(self._classify_industry_level)
        
        # source_taxonomy: 固定为 eastmoney
        frame["source_taxonomy"] = "eastmoney"
        frame["member_code"] = frame["stock_code"]

        result = frame[SECTOR_MEMBER_COLUMNS]

        # 去重
        result = (
            result.drop_duplicates(
                subset=["sector_code", "member_symbol"],
                keep="last",
            )
            .sort_values(["sector_code", "member_symbol"])
            .reset_index(drop=True)
        )

        # Problem 6: Provider 层语义质量校验
        industry_count = result["sector_name"].nunique()
        member_rows = len(result)
        empty_names = int(result["sector_name"].astype(str).str.strip().eq("").sum())
        invalid_codes = int(
            result["member_code"].astype(str).str.fullmatch(r"\d{6}").eq(False).sum()
        )
        duplicate_pairs = int(
            result.duplicated(subset=["sector_code", "member_symbol"]).sum()
        )

        if industry_count < self._min_industry_count:
            raise AkshareIndustrySectorError(
                f"行业数量不足: {industry_count} (期望 >= 20)"
            )
        if member_rows < self._min_member_rows:
            raise AkshareIndustrySectorError(
                f"成员行数不足: {member_rows} (期望 >= 1000)"
            )
        if empty_names > 0:
            raise AkshareIndustrySectorError(
                f"存在 {empty_names} 条空板块名称"
            )
        if invalid_codes > 0:
            raise AkshareIndustrySectorError(
                f"存在 {invalid_codes} 条无效股票代码"
            )
        if duplicate_pairs > 0:
            raise AkshareIndustrySectorError(
                f"存在 {duplicate_pairs} 条重复 sector_code+member_symbol"
            )

        return result

    @staticmethod
    def _find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
        for c in candidates:
            if c in df.columns:
                return c
        return None

    def close(self):
        return None