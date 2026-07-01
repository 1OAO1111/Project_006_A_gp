# src/providers/tdx/sector.py

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Callable, Iterable

import pandas as pd

from src.schemas import SECTOR_MEMBER_COLUMNS
from src.symbols import SymbolNormalizer


class TdxSectorError(RuntimeError):
    """通达信板块模块统一异常。"""


class TdxSectorConnectionError(TdxSectorError):
    """所有候选通达信服务器均连接或读取失败。"""


class UnsupportedTdxSectorType(TdxSectorError, ValueError):
    """请求了当前在线协议未可靠支持的板块类型。"""


@dataclass(frozen=True)
class TdxHost:
    ip: str
    port: int = 7709
    name: str = ""


class TdxSectorProvider:
    """
    使用 pytdx 在线接口读取通达信板块文件。

    当前可靠支持：
    - concept -> block_gn.dat
    - style   -> block_fg.dat
    - index   -> block_zs.dat
    - default -> block.dat

    行业板块没有强行映射到 block.dat，避免错误分类。
    后续可单独增加通达信本地行业文件解析器。
    """

    # 作为最后兜底的通达信标准行情服务器。
    # 优先使用安装包自带的动态列表；只有相关模块不存在时才使用这里。
    BUILTIN_HQ_HOSTS = [
        ("深圳双线主站1", "110.41.147.114", 7709),
        ("深圳双线主站2", "8.129.13.54", 7709),
        ("深圳双线主站3", "120.24.149.49", 7709),
        ("深圳双线主站4", "47.113.94.204", 7709),
        ("深圳双线主站5", "8.129.174.169", 7709),
        ("深圳双线主站6", "110.41.154.219", 7709),
        ("上海双线主站1", "124.70.176.52", 7709),
        ("上海双线主站2", "47.100.236.28", 7709),
        ("上海双线主站3", "101.133.214.242", 7709),
        ("上海双线主站4", "47.116.21.80", 7709),
        ("上海双线主站5", "47.116.105.28", 7709),
        ("上海双线主站6", "124.70.199.56", 7709),
        ("北京双线主站1", "121.36.54.217", 7709),
        ("北京双线主站2", "121.36.81.195", 7709),
        ("北京双线主站3", "123.249.15.60", 7709),
        ("广州双线主站1", "124.71.85.110", 7709),
        ("广州双线主站2", "139.9.51.18", 7709),
        ("广州双线主站3", "139.159.239.163", 7709),
        ("武汉电信主站1", "119.97.185.59", 7709),
        ("深圳双线主站7", "47.107.64.168", 7709),
        ("北京双线主站4", "124.70.75.113", 7709),
        ("广州双线主站4", "124.71.9.153", 7709),
        ("上海双线主站15", "123.60.84.66", 7709),
        ("深圳双线主站8", "47.107.228.47", 7719),
    ]

    BLOCK_FILES = {
        "concept": "block_gn.dat",
        "style": "block_fg.dat",
        "index": "block_zs.dat",
        "default": "block.dat",
    }

    TYPE_ALIASES = {
        "gn": "concept",
        "concepts": "concept",
        "概念": "concept",
        "概念板块": "concept",
        "fg": "style",
        "styles": "style",
        "风格": "style",
        "风格板块": "style",
        "zs": "index",
        "indices": "index",
        "指数": "index",
        "指数板块": "index",
        "general": "default",
        "block": "default",
        "默认": "default",
        "默认板块": "default",


    }
    # Binary parsing constants for TDX block file format.
    BLOCK_FILE_HEADER_SIZE = 386
    BLOCK_NAME_SIZE = 9
    BLOCK_RECORD_HEADER_SIZE = 13
    BLOCK_CODE_SLOT_SIZE = 7
    BLOCK_DOWNLOAD_CHUNK_SIZE = 0x7530


    def __init__(
        self,
        host: str | None = None,
        port: int = 7709,
        timeout: float = 3.0,
        max_hosts: int = 8,
        hosts: Iterable | None = None,
        api_factory: Callable | None = None,
        now_func: Callable[[], pd.Timestamp] | None = None,
    ):
        self.host = (host or "").strip()
        self.port = int(port)
        self.timeout = float(timeout)
        self.max_hosts = max(1, int(max_hosts))
        self._hosts = list(hosts) if hosts is not None else None
        self._api_factory = api_factory
        self._now_func = now_func or pd.Timestamp.now

    @property
    def supported_sector_types(self) -> tuple[str, ...]:
        return tuple(self.BLOCK_FILES.keys())

    @classmethod
    def normalize_sector_type(cls, sector_type: str) -> str:
        if sector_type is None:
            raise ValueError("sector_type cannot be None")

        value = str(sector_type).strip().lower()
        value = cls.TYPE_ALIASES.get(value, value)

        if value == "industry" or value in {"hy", "行业", "行业板块"}:
            raise UnsupportedTdxSectorType(
                "通达信在线 block 文件不能可靠提供行业板块；"
                "当前版本未将 block.dat 冒充为行业板块。"
            )

        if value not in cls.BLOCK_FILES:
            raise UnsupportedTdxSectorType(
                f"不支持的板块类型: {sector_type}；"
                f"支持: {sorted(cls.BLOCK_FILES)}"
            )

        return value

    def fetch_members(
        self,
        sector_type: str | None = None,
    ) -> pd.DataFrame:
        """获取并标准化板块-成分股明细。"""
        if sector_type is None:
            sector_types = self.supported_sector_types
        else:
            sector_types = (self.normalize_sector_type(sector_type),)

        frames = []
        for normalized_type in sector_types:
            raw = self._fetch_block_file(
                self.BLOCK_FILES[normalized_type]
            )
            normalized = self._normalize_block_frame(
                raw,
                sector_type=normalized_type,
            )
            if not normalized.empty:
                frames.append(normalized)

        if not frames:
            return pd.DataFrame(columns=SECTOR_MEMBER_COLUMNS)

        result = pd.concat(frames, ignore_index=True)
        return (
            result[SECTOR_MEMBER_COLUMNS]
            .drop_duplicates(
                subset=["sector_code", "member_symbol"],
                keep="last",
            )
            .sort_values(
                ["sector_type", "sector_name", "member_symbol"]
            )
            .reset_index(drop=True)
        )

    def _fetch_block_file(self, filename: str) -> pd.DataFrame:
        errors: list[str] = []
        hosts = self._resolve_hosts()

        if not hosts:
            raise TdxSectorConnectionError(
                "没有解析到任何通达信服务器。请检查 mootdx/tdxpy/pytdx 安装，"
                "或在 .env 设置 TDX_SECTOR_HOST 和 TDX_SECTOR_PORT。"
            )

        for host in hosts[: self.max_hosts]:
            api = self._create_api()
            try:
                data = self._read_from_host(api, host, filename)
                frame = self._to_frame(api, data)

                valid, reason = self._validate_block_frame(
                    frame,
                    filename=filename,
                )

                if not valid:
                    errors.append(
                        f"{host.ip}:{host.port}: invalid data: {reason}"
                    )
                    continue

                return frame
            except Exception as exc:  # 尝试下一个服务器
                errors.append(
                    f"{host.ip}:{host.port}: {type(exc).__name__}: {exc}"
                )

        raise TdxSectorConnectionError(
            f"读取 {filename} 失败；" + " | ".join(errors)
        )

    def _read_from_host(self, api, host: TdxHost, filename: str):
        try:
            connection = api.connect(
                host.ip,
                host.port,
                time_out=self.timeout,
            )
        except TypeError:
            connection = api.connect(host.ip, host.port)

        if hasattr(connection, "__enter__"):
            with connection:
                return self._download_and_parse_block_file(
                    api,
                    filename,
                )

        if not connection:
            raise ConnectionError("connect returned false")

        try:
            return self._download_and_parse_block_file(
                api,
                filename,
            )
        finally:
            disconnect = getattr(api, "disconnect", None)
            if callable(disconnect):
                disconnect()

    @staticmethod
    def _to_frame(api, data) -> pd.DataFrame:
        if isinstance(data, pd.DataFrame):
            return data.copy()

        to_df = getattr(api, "to_df", None)
        if callable(to_df):
            frame = to_df(data)
            if isinstance(frame, pd.DataFrame):
                return frame

        return pd.DataFrame(data)

    def _create_api(self):
        if self._api_factory is not None:
            return self._api_factory()

        # mootdx 新版本通常依赖 tdxpy；旧项目仍可能安装 pytdx。
        # 两者 API 在当前使用范围内兼容。
        import_errors = []

        try:
            from tdxpy.hq import TdxHq_API
        except ImportError as exc:
            import_errors.append(f"tdxpy: {exc}")
        else:
            return TdxHq_API(
                raise_exception=True,
                auto_retry=True,
            )

        try:
            from pytdx.hq import TdxHq_API
        except ImportError as exc:
            import_errors.append(f"pytdx: {exc}")
        else:
            return TdxHq_API(
                raise_exception=True,
                auto_retry=True,
            )

        raise TdxSectorError(
            "未找到可用的 tdxpy/pytdx 行情接口；"
            "请执行 pip install -U mootdx pytdx。"
            f" 导入详情: {' | '.join(import_errors)}"
        )

    def _resolve_hosts(self) -> list[TdxHost]:
        """
        解析候选服务器。

        优先级：
        1. .env 显式指定的 TDX_SECTOR_HOST
        2. 构造函数 hosts 参数（测试或调用方注入）
        3. mootdx 当前维护的 HQ_HOSTS
        4. tdxpy 当前维护的 hq_hosts
        5. 旧版 pytdx 的 hq_hosts
        6. 本模块内置兜底列表
        """
        if self.host:
            return [TdxHost(self.host, self.port, "env")]

        raw_groups = []

        if self._hosts is not None:
            raw_groups.append(self._hosts)
        else:
            try:
                from mootdx.consts import HQ_HOSTS
                raw_groups.append(HQ_HOSTS)
            except Exception:
                pass

            try:
                from tdxpy.constants import hq_hosts
                raw_groups.append(hq_hosts)
            except Exception:
                pass

            try:
                from pytdx.config.hosts import hq_hosts
                raw_groups.append(hq_hosts)
            except Exception:
                pass

            raw_groups.append(self.BUILTIN_HQ_HOSTS)

        result: list[TdxHost] = []
        seen: set[tuple[str, int]] = set()

        for raw_hosts in raw_groups:
            for item in raw_hosts or []:
                parsed = self._parse_host(item)
                if parsed is None:
                    continue
                key = (parsed.ip, parsed.port)
                if key in seen:
                    continue
                seen.add(key)
                result.append(parsed)

        return result

    @staticmethod
    def _parse_host(item) -> TdxHost | None:
        if isinstance(item, TdxHost):
            return item

        if isinstance(item, dict):
            ip = item.get("ip") or item.get("host")
            port = item.get("port", 7709)
            name = item.get("name", "")
            if ip:
                return TdxHost(str(ip), int(port), str(name))
            return None

        if isinstance(item, (tuple, list)):
            if len(item) >= 3:
                name, ip, port = item[-3], item[-2], item[-1]
                return TdxHost(str(ip), int(port), str(name))
            if len(item) == 2:
                ip, port = item
                return TdxHost(str(ip), int(port))
            if len(item) == 1:
                return TdxHost(str(item[0]), 7709)

        if isinstance(item, str) and item.strip():
            return TdxHost(item.strip(), 7709)

        return None

    @staticmethod
    def _validate_block_frame(
        frame: pd.DataFrame,
        filename: str,
    ) -> tuple[bool, str]:
        """Reject non-empty but corrupted/misaligned TDX sector files."""
        if frame is None or frame.empty:
            return False, 'empty frame'

        required = {'blockname', 'code'}
        missing = required - set(frame.columns)
        if missing:
            return False, f'missing columns: {sorted(missing)}'

        names = frame['blockname'].astype(str).str.strip()
        codes = frame['code'].astype(str).str.strip()

        if names.eq('').any():
            return False, 'contains empty block names'

        valid_code_ratio = codes.str.fullmatch(r'\d{6}').mean()
        if valid_code_ratio < 0.98:
            return False, (
                f'valid stock-code ratio too low: '
                f'{valid_code_ratio:.1%}'
            )

        # Use unique block names to avoid a single huge sector distorting stats.
        unique_names = names.drop_duplicates()

        numeric_name_ratio = (
            unique_names.str.fullmatch(r'\d+').fillna(False).mean()
        )
        if numeric_name_ratio > 0.10:
            return False, (
                f'numeric-only block-name ratio too high: '
                f'{numeric_name_ratio:.1%}'
            )

        textual_name_ratio = (
            unique_names.str.contains(
                r'[A-Za-z一-鿿]',
                regex=True,
                na=False,
            ).mean()
        )
        if textual_name_ratio < 0.80:
            return False, (
                f'textual block-name ratio too low: '
                f'{textual_name_ratio:.1%}'
            )

        if len(unique_names) < 2:
            return False, (
                f'too few unique block names: {len(unique_names)}'
            )

        return True, ''


    def _download_and_parse_block_file(
        self,
        api,
        filename: str,
    ) -> pd.DataFrame:
        """Download raw block file and parse with dynamic record width."""
        meta = api.get_block_info_meta(filename)

        if not isinstance(meta, dict):
            raise TdxSectorError(
                f"{filename} 元数据格式异常: {type(meta).__name__}"
            )

        file_size = int(meta.get("size") or 0)
        if file_size <= self.BLOCK_FILE_HEADER_SIZE:
            raise TdxSectorError(
                f"{filename} 文件大小异常: {file_size}"
            )

        content = bytearray()
        offset = 0

        while offset < file_size:
            request_size = min(
                self.BLOCK_DOWNLOAD_CHUNK_SIZE,
                file_size - offset,
            )

            piece = api.get_block_info(
                filename,
                offset,
                request_size,
            )

            if piece is None:
                raise TdxSectorError(
                    f"{filename} 下载失败: offset={offset}"
                )

            piece = bytes(piece)
            if not piece:
                raise TdxSectorError(
                    f"{filename} 返回空分片: offset={offset}"
                )

            take = min(
                len(piece),
                request_size,
                file_size - offset,
            )

            content.extend(piece[:take])
            offset += take

        if len(content) != file_size:
            raise TdxSectorError(
                f"{filename} 下载长度异常: "
                f"expected={file_size}, actual={len(content)}"
            )

        return self._parse_block_bytes(
            bytes(content),
            filename=filename,
        )



    @classmethod
    def _parse_block_bytes(
        cls,
        data: bytes,
        filename: str = "",
    ) -> pd.DataFrame:
        """
        Parse TDX block file with dynamic record width.

        """
        if len(data) < cls.BLOCK_FILE_HEADER_SIZE:
            raise TdxSectorError(
                f"{filename} 文件过短: {len(data)}"
            )

        block_count = struct.unpack_from(
            '<H',
            data,
            384,
        )[0]

        if block_count <= 0:
            raise TdxSectorError(
                f"{filename} 板块数量异常: {block_count}"
            )

        payload_size = len(data) - cls.BLOCK_FILE_HEADER_SIZE
        record_size, remainder = divmod(
            payload_size,
            block_count,
        )

        if remainder != 0:
            raise TdxSectorError(
                f"{filename} 无法推导记录宽度: "
                f"payload={payload_size}, "
                f"blocks={block_count}, "
                f"remainder={remainder}"
            )

        if record_size < cls.BLOCK_RECORD_HEADER_SIZE:
            raise TdxSectorError(
                f"{filename} 记录宽度过小: {record_size}"
            )

        code_area_size = (
            record_size - cls.BLOCK_RECORD_HEADER_SIZE
        )

        if code_area_size % cls.BLOCK_CODE_SLOT_SIZE != 0:
            raise TdxSectorError(
                f"{filename} 代码区长度异常: "
                f"record_size={record_size}"
            )

        code_capacity = (
            code_area_size // cls.BLOCK_CODE_SLOT_SIZE
        )

        if code_capacity <= 0:
            raise TdxSectorError(f"{filename} 代码容量异常: {code_capacity}")

        rows: list[dict] = []

        for block_index in range(block_count):
            record_start = (
                cls.BLOCK_FILE_HEADER_SIZE
                + block_index * record_size
            )

            name_start = record_start
            name_end = name_start + cls.BLOCK_NAME_SIZE

            block_name = (
                data[name_start:name_end]
                .decode("gbk", errors="ignore")
                .split("\x00", 1)[0]
                .strip()
            )

            stock_count, block_type = struct.unpack_from(
                "<HH",
                data,
                name_end,
            )

            if not block_name:
                raise TdxSectorError(
                    f"{filename} 第 {block_index} 个板块名称为空"
                )

            if stock_count > code_capacity:
                raise TdxSectorError(
                    f"{filename} 板块 {block_name!r} 成分数异常: "
                    f"count={stock_count}, "
                    f"capacity={code_capacity}"
                )

            codes_start = (
                record_start
                + cls.BLOCK_RECORD_HEADER_SIZE
            )

            for code_index in range(stock_count):
                code_start = (
                    codes_start
                    + code_index * cls.BLOCK_CODE_SLOT_SIZE
                )
                code_end = code_start + cls.BLOCK_CODE_SLOT_SIZE

                code = (
                    data[code_start:code_end]
                    .decode("ascii", errors="ignore")
                    .split("\x00", 1)[0]
                    .strip()
                )

                if not code:
                    continue

                rows.append(
                    {
                        "blockname": block_name,
                        "block_type": block_type,
                        "code_index": code_index,
                        "code": code,
                    }
                )

        return pd.DataFrame(
            rows,
            columns=[
                "blockname",
                "block_type",
                "code_index",
                "code",
            ],
        )


    def _normalize_block_frame(
        self,
        frame: pd.DataFrame,
        sector_type: str,
    ) -> pd.DataFrame:
        if frame is None or frame.empty:
            return pd.DataFrame(columns=SECTOR_MEMBER_COLUMNS)

        required = {"blockname", "code"}
        missing = required - set(frame.columns)
        if missing:
            raise TdxSectorError(
                f"通达信板块数据缺少字段: {sorted(missing)}"
            )

        now = pd.Timestamp(self._now_func())
        result = frame.copy()
        result["sector_name"] = (
            result["blockname"].astype(str).str.strip()
        )
        result["member_code"] = (
            result["code"].astype(str).str.extract(r"(\d{6})", expand=False)
        )
        result = result.dropna(subset=["sector_name", "member_code"])
        result = result[
            (result["sector_name"] != "")
            & result["member_code"].str.fullmatch(r"\d{6}")
        ].copy()

        result["sector_type"] = sector_type
        result["sector_code"] = result["sector_name"].map(
            lambda name: self._make_sector_code(sector_type, name)
        )
        result["member_symbol"] = result["member_code"].map(
            self._to_internal_symbol
        )
        result["source"] = "tdx"
        result["updated_at"] = now

        # Optional fields: TDX does not produce industry_level/source_taxonomy
        for col in ("industry_level", "source_taxonomy"):
            if col not in result.columns:
                result[col] = None

        return result[SECTOR_MEMBER_COLUMNS]

    @staticmethod
    def _make_sector_code(sector_type: str, sector_name: str) -> str:
        digest = hashlib.sha1(
            str(sector_name).encode("utf-8")
        ).hexdigest()[:12].upper()
        return f"TDX.{sector_type.upper()}.{digest}"

    @staticmethod
    def _to_internal_symbol(code: str) -> str:
        code = str(code).zfill(6)

        try:
            return SymbolNormalizer.to_internal(code)
        except Exception:
            if code.startswith(("4", "8", "92")):
                market = "BJ"
            elif code.startswith(("5", "6", "9")):
                market = "SH"
            else:
                market = "SZ"
            return f"{code}.{market}"

    def close(self):
        """当前 provider 每次请求自行关闭连接，无持久资源。"""
        return None
