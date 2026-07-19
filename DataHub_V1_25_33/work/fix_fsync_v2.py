import re

with open("src/storage/atomic_writer.py", "r", encoding="utf-8") as f:
    content = f.read()

old_func = '''def _fsync_file(path: Path) -> None:
    """Sync file data to disk. Skipped on Windows where fsync on regular files fails."""
    if os.name == "nt":
        return
    with path.open("rb") as handle:
        os.fsync(handle.fileno())'''

new_func = '''def _fsync_file(path: Path) -> None:
    """Sync file data to disk using read-write mode, which is compatible with os.fsync on all platforms."""
    with path.open("r+b") as handle:
        handle.flush()
        os.fsync(handle.fileno())'''

if old_func in content:
    content = content.replace(old_func, new_func)
    with open("src/storage/atomic_writer.py", "w", encoding="utf-8") as f:
        f.write(content)
    print("FIXED: _fsync_file now uses r+b mode for cross-platform fsync compatibility")
else:
    print("ERROR: Could not find old function text")
    # Show current function
    lines = content.split("\n")
    for i, l in enumerate(lines):
        if "_fsync_file" in l and "def " in l:
            for j in range(i, min(i+10, len(lines))):
                print(f"  [{j}] {lines[j]}")
            break
