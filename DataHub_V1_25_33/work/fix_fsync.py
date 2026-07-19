import re

# Read current file
with open("src/storage/atomic_writer.py", "r", encoding="utf-8") as f:
    content = f.read()

# Replace the broken _fsync_file function
old_func = '''def _fsync_file(path: Path) -> None:
    with path.open("rb") as handle:
        os.fsync(handle.fileno())'''

new_func = '''def _fsync_file(path: Path) -> None:
    """Sync file data to disk. Skipped on Windows where fsync on regular files fails."""
    if os.name == "nt":
        return
    with path.open("rb") as handle:
        os.fsync(handle.fileno())'''

if old_func in content:
    content = content.replace(old_func, new_func)
    with open("src/storage/atomic_writer.py", "w", encoding="utf-8") as f:
        f.write(content)
    print("FIXED: _fsync_file now skips on Windows")
else:
    print("ERROR: Could not find old function text")
    # Debug: show what's around line 87
    lines = content.split("\n")
    for i, l in enumerate(lines[80:95], start=81):
        print(f"  [{i}] {l}")
