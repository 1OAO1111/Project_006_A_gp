from __future__ import annotations

import pandas as pd
import pytest

from src.providers.tdx.sector import (
    TdxHost,
    TdxSectorProvider,
    UnsupportedTdxSectorType,
)


RAW = [
    {"blockname": "白酒概念", "block_type": 1, "code_index": 0, "code": "000001"},
    {"blockname": "白酒概念", "block_type": 1, "code_index": 1, "code": "600000"},
    {"blockname": "新能源", "block_type": 1, "code_index": 0, "code": "002230"},
    {"blockname": "新能源", "block_type": 1, "code_index": 1, "code": "300308"},
]


class Connection:
    def __init__(self, api):
        self.api = api

    def __enter__(self):
        return self.api

    def __exit__(self, exc_type, exc, tb):
        return False


import struct

RAW = [
    {"blockname": "白酒概念", "block_type": 1, "code_index": 0, "code": "000001"},
    {"blockname": "白酒概念", "block_type": 1, "code_index": 1, "code": "600000"},
    {"blockname": "新能源", "block_type": 1, "code_index": 0, "code": "002230"},
    {"blockname": "新能源", "block_type": 1, "code_index": 1, "code": "300308"},
]


def _build_fake_block_file():
    """Build a minimal valid TDX block file for testing."""
    name_size = 9
    record_header = 13
    code_slot = 7

    blocks = [
        ("白酒概念", ["000001", "600000"]),
        ("新能源", ["002230", "300308"]),
    ]

    content = bytearray(384)
    content.extend(struct.pack('<H', len(blocks)))

    for bname, codes in blocks:
        name_bytes = bname.encode('gbk')[:9].ljust(9, b'\x00')
        code_bytes = b''.join(c.encode('ascii').ljust(7, b'\x00') for c in codes)
        code_bytes += b'\x00' * ((500 - len(codes)) * 7)
        record = name_bytes + struct.pack('<HH', len(codes), 1) + code_bytes
        content.extend(record)

    return bytes(content)


class FakeApi:
    def __init__(self, data=None, fail=False):
        self.data = RAW if data is None else data
        self.fail = fail
        self.files = []
        self._block_file = _build_fake_block_file()
        self._offset = 0

    def connect(self, ip, port, time_out=None):
        if self.fail:
            raise ConnectionError("unreachable")
        return Connection(self)

    def get_block_info_meta(self, filename):
        return {'size': len(self._block_file)}

    def get_block_info(self, filename, offset, count):
        self.files.append(filename)
        return self._block_file[offset : offset + count]
def test_concept_block_is_normalized():
    api = FakeApi()
    provider = TdxSectorProvider(
        hosts=[TdxHost("127.0.0.1")],
        api_factory=lambda: api,
        now_func=lambda: pd.Timestamp("2026-06-27"),
    )

    result = provider.fetch_members("concept")

    assert api.files == ["block_gn.dat"]
    assert len(result) == 4
    assert set(result["sector_type"]) == {"concept"}
    assert set(result["member_symbol"]) == {"000001.SZ", "600000.SH", "002230.SZ", "300308.SZ"}
    assert result["sector_code"].nunique() == 2


def test_sector_code_is_stable():
    provider = TdxSectorProvider(hosts=[])
    first = provider._make_sector_code("concept", "白酒概念")
    second = provider._make_sector_code("concept", "白酒概念")
    assert first == second
    assert first.startswith("TDX.CONCEPT.")


def test_alias_is_supported():
    assert TdxSectorProvider.normalize_sector_type("概念") == "concept"
    assert TdxSectorProvider.normalize_sector_type("fg") == "style"
    assert TdxSectorProvider.normalize_sector_type("zs") == "index"


def test_industry_is_not_mislabeled_as_default():
    with pytest.raises(UnsupportedTdxSectorType, match="不能可靠提供行业"):
        TdxSectorProvider.normalize_sector_type("industry")


def test_invalid_frame_raises():
    provider = TdxSectorProvider(hosts=[])
    with pytest.raises(Exception, match="缺少字段"):
        provider._normalize_block_frame(
            pd.DataFrame({"name": ["x"]}),
            sector_type="concept",
        )


def test_host_parser_accepts_pytdx_tuple_shape():
    host = TdxSectorProvider._parse_host(("server", "1.2.3.4", 7709))
    assert host == TdxHost("1.2.3.4", 7709, "server")


def test_builtin_hosts_are_available_when_package_lists_missing(monkeypatch):
    provider = TdxSectorProvider()
    # 内置兜底列表保证即使依赖包没有旧版 config.hosts，也不会得到空列表。
    hosts = provider._resolve_hosts()
    assert hosts
    assert all(isinstance(item, TdxHost) for item in hosts)


def test_explicit_env_style_host_has_highest_priority():
    provider = TdxSectorProvider(
        host="1.2.3.4",
        port=7711,
        hosts=[TdxHost("9.9.9.9", 7709)],
    )
    assert provider._resolve_hosts() == [TdxHost("1.2.3.4", 7711, "env")]


def test_injected_hosts_do_not_get_mixed_with_builtin_hosts():
    provider = TdxSectorProvider(
        hosts=[("test", "127.0.0.1", 7709)]
    )
    assert provider._resolve_hosts() == [
        TdxHost("127.0.0.1", 7709, "test")
    ]


def test_corrupted_numeric_block_names_are_rejected():
    frame = pd.DataFrame(
        {
            'blockname': [
                '0024890',
                '0024890',
                '00006300',
                '00006300',
            ],
            'block_type': [2, 2, 2, 2],
            'code_index': [0, 1, 0, 1],
            'code': [
                '000001',
                '000002',
                '600000',
                '600001',
            ],
        }
    )

    valid, reason = TdxSectorProvider._validate_block_frame(
        frame,
        filename='block_gn.dat',
    )

    assert valid is False
    assert 'numeric-only' in reason


def test_normal_chinese_block_names_are_accepted():
    frame = pd.DataFrame(
        {
            'blockname': [
                '通达信88',
                '通达信88',
                '人工智能',
                '人工智能',
                '5G概念',
            ],
            'block_type': [2, 2, 2, 2, 2],
            'code_index': [0, 1, 0, 1, 0],
            'code': [
                '000408',
                '000538',
                '002230',
                '300308',
                '000063',
            ],
        }
    )

    valid, reason = TdxSectorProvider._validate_block_frame(
        frame,
        filename='block_gn.dat',
    )

    assert valid is True
    assert reason == ''


def test_dynamic_block_record_width_supports_over_400_members():
    provider = TdxSectorProvider(hosts=[])

    capacity = 500

    def make_record(name: str, codes: list[str]) -> bytes:
        name_bytes = (
            name.encode("gbk")[:9].ljust(9, b"\x00")
        )

        code_bytes = b"".join(
            code.encode("ascii").ljust(7, b"\x00")
            for code in codes
        )

        code_bytes += b"\x00" * (
            (capacity - len(codes)) * 7
        )

        return (
            name_bytes
            + struct.pack("<HH", len(codes), 2)
            + code_bytes
        )

    first_codes = [
        f"{index:06d}"
        for index in range(401)
    ]
    second_codes = ["600519"]

    content = bytearray(384)
    content.extend(struct.pack("<H", 2))
    content.extend(
        make_record("大型概念", first_codes)
    )
    content.extend(
        make_record("白酒概念", second_codes)
    )

    frame = provider._parse_block_bytes(
        bytes(content),
        filename="block_gn.dat",
    )

    assert len(frame) == 402
    assert frame.iloc[400]["blockname"] == "大型概念"
    assert frame.iloc[400]["code"] == "000400"
    assert frame.iloc[401]["blockname"] == "白酒概念"
    assert frame.iloc[401]["code"] == "600519"
