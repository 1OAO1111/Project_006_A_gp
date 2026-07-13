"""
Windows fsync compatibility tests for DataHub 25.34

Verifies that _fsync_file uses r+b mode compatible with os.fsync()
on both Windows and Unix platforms.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest


class TestFsyncCompatibility:
    """Test _fsync_file cross-platform compatibility."""

    def test_fsync_file_function_exists(self):
        """_fsync_file must be importable from atomic_writer."""
        from src.storage.atomic_writer import _fsync_file
        assert callable(_fsync_file)

    def test_fsync_file_on_empty_file(self):
        """_fsync_file must work on empty files."""
        from src.storage.atomic_writer import _fsync_file
        
        with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
            tmp_path = Path(f.name)
        
        try:
            # Should not raise
            _fsync_file(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_fsync_file_on_nonempty_file(self):
        """_fsync_file must work on non-empty files."""
        from src.storage.atomic_writer import _fsync_file
        
        with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
            f.write(b"test data for fsync")
            tmp_path = Path(f.name)
        
        try:
            _fsync_file(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_fsync_file_preserves_file_content(self):
        """_fsync_file must not modify file content."""
        from src.storage.atomic_writer import _fsync_file
        
        original_content = b"original parquet-like content"
        with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
            f.write(original_content)
            tmp_path = Path(f.name)
        
        try:
            _fsync_file(tmp_path)
            # Verify content unchanged
            with open(tmp_path, "rb") as f:
                assert f.read() == original_content
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_fsync_file_uses_r_plus_b_mode(self):
        """Verify _fsync_file source code uses r+b mode, not rb."""
        import inspect

        from src.storage import atomic_writer
        
        source = inspect.getsource(atomic_writer._fsync_file)
        assert 'r+b' in source or '"r+b"' in source or "'r+b'" in source, (
            "_fsync_file should use r+b mode, not rb"
        )
        assert "flush" in source.lower(), (
            "_fsync_file should call flush() before fsync()"
        )

    def test_fsync_directory_skips_windows(self):
        """_fsync_directory should skip fsync on Windows."""
        from src.storage.atomic_writer import _fsync_directory
        
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            # Should not raise on any platform
            _fsync_directory(tmp_path)

    def test_atomic_writer_imports_cleanly(self):
        """atomic_writer module must import without errors."""
        from src.storage import atomic_writer  # noqa: F401
        # If we get here, import succeeded


class TestAtomicWriteWorkflow:
    """Test the full atomic write workflow with fsync."""

    def test_publish_frame_does_not_raise_fsync_error(self, tmp_path):
        """publish_frame must not raise OSError on fsync."""
        import pandas as pd

        from src.storage.atomic_writer import AtomicParquetWriter, PartitionDescriptor
        from src.storage.partition_lock import PartitionLockManager
        from src.storage.staging_manager import StagingManager
        
        data_root = tmp_path / "data"
        staging_dir = tmp_path / "staging"
        locks_dir = tmp_path / "locks"
        
        staging = StagingManager(staging_dir)
        locks = PartitionLockManager(locks_dir)
        
        writer = AtomicParquetWriter(
            data_root=data_root,
            staging=staging,
            locks=locks,
        )
        
        df = pd.DataFrame([{
            "symbol": "000001.SZ",
            "market": "sz",
            "datetime": pd.Timestamp("2024-01-01"),
            "freq": "1d",
            "open": 10.0,
            "high": 11.0,
            "low": 9.0,
            "close": 10.5,
            "volume": 1000,
            "amount": 10500.0,
            "source": "baostock",
            "adjust": "none",
        }])
        
        descriptor = PartitionDescriptor(
            dataset="bars",
            partition_key="freq=1d/symbol=000001.SZ/adjust=none/source=baostock",
            final_path=(
                data_root
                / "processed"
                / "bars"
                / "freq=1d"
                / "symbol=000001.SZ"
                / "adjust=none"
                / "source=baostock"
                / "part-2024-01.parquet"
            ),
            layer="processed",
            symbol="000001.SZ",
            frequency="1d",
            adjustment="none",
            source="baostock",
            partition_date="2024-01",
        )
        
        import pyarrow as pa
        import pyarrow.parquet as pq

        from src.schemas import BAR_COLUMNS, BAR_SCHEMA
        
        def _write_frame(frame, path):
            table = pa.Table.from_pandas(
                frame[BAR_COLUMNS],
                schema=BAR_SCHEMA,
                preserve_index=False,
            )
            pq.write_table(table, path)
        
        # This should NOT raise OSError on Windows
        result = writer.publish_frame(
            df,
            descriptor,
            write_frame=_write_frame,
            read_frame=pd.read_parquet,
            expected_columns=BAR_COLUMNS,
            timestamp_columns=('datetime',),
        )
        assert result is not None
        assert result.row_count == 1


class TestWindowsSpecific:
    """Platform-specific tests."""

    def test_os_fsync_on_readonly_descriptor_fails_on_windows(self):
        """Verify that rb mode + fsync fails on Windows (documented behavior)."""
        with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
            f.write(b"test")
            tmp = Path(f.name)
        
        try:
            if os.name == "nt":
                # On Windows, rb mode fsync should fail
                with open(tmp, "rb") as handle:
                    with pytest.raises(OSError, match="Bad file descriptor|[Ee]rrno 9"):
                        os.fsync(handle.fileno())
            else:
                # On Unix, rb mode fsync may succeed
                with open(tmp, "rb") as handle:
                    os.fsync(handle.fileno())
        finally:
            tmp.unlink(missing_ok=True)

    def test_os_fsync_on_readwrite_descriptor_succeeds(self):
        """Verify that r+b mode + fsync works on all platforms."""
        with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
            f.write(b"test")
            tmp = Path(f.name)
        
        try:
            with open(tmp, "r+b") as handle:
                handle.flush()
                os.fsync(handle.fileno())  # Should never raise
        finally:
            tmp.unlink(missing_ok=True)
