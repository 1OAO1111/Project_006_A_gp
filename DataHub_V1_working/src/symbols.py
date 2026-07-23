# src/symbols.py

class SymbolNormalizer:
    """
    内部统一股票代码格式：
    000001.SZ
    600519.SH
    430047.BJ
    """

    @staticmethod
    def to_internal(symbol: str) -> str:
        if not symbol:
            raise ValueError("symbol 不能为空")

        s = symbol.strip().upper()

        if s.endswith((".SZ", ".SH", ".BJ")) and len(s) == 9:
            return s

        if s.startswith("SZ."):
            return f"{s[3:]}.SZ"

        if s.startswith("SH."):
            return f"{s[3:]}.SH"

        if s.startswith("BJ."):
            return f"{s[3:]}.BJ"

        if len(s) == 6 and s.isdigit():
            if s.startswith(("0", "2", "3")):
                return f"{s}.SZ"
            if s.startswith(("5", "6", "9")):
                return f"{s}.SH"
            if s.startswith(("4", "8")):
                return f"{s}.BJ"

        raise ValueError(f"无法识别股票代码格式: {symbol}")

    @staticmethod
    def get_market(symbol: str) -> str:
        return SymbolNormalizer.to_internal(symbol).split(".")[1]

    @staticmethod
    def get_code(symbol: str) -> str:
        return SymbolNormalizer.to_internal(symbol).split(".")[0]

    @staticmethod
    def to_akshare(symbol: str) -> str:
        return SymbolNormalizer.get_code(symbol)

    @staticmethod
    def to_adata(symbol: str) -> str:
        return SymbolNormalizer.get_code(symbol)

    @staticmethod
    def to_qstock(symbol: str) -> str:
        return SymbolNormalizer.get_code(symbol)

    @staticmethod
    def to_baostock(symbol: str) -> str:
        code, market = SymbolNormalizer.to_internal(symbol).split(".")
        return f"{market.lower()}.{code}"

    @staticmethod
    def to_tushare(symbol: str) -> str:
        return SymbolNormalizer.to_internal(symbol)

    @staticmethod
    def to_tdx(symbol: str) -> tuple[int, str]:
        code, market = SymbolNormalizer.to_internal(symbol).split(".")

        if market == "SZ":
            return 0, code

        if market == "SH":
            return 1, code

        raise ValueError(f"TDX 暂不支持该市场: {symbol}")
