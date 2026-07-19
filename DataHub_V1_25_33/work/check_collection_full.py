import subprocess, sys

# Run full collection
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q"],
    capture_output=True, text=True
)

for line in result.stdout.strip().split("\n"):
    if "collected" in line and "deselected" in line:
        print(line.strip())
        break

print()
print("=== Marker Configuration (pytest.ini) ===")
with open("pytest.ini", "r") as f:
    for line in f:
        line = line.strip()
        if "addopts" in line.lower() or "marker" in line.lower():
            print(f"  {line}")

print()
print("=== Deselected Tests (31 total) ===")
result2 = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q", "-m", "integration or slow_integration"],
    capture_output=True, text=True
)
count = 0
for line in result2.stdout.strip().split("\n"):
    line = line.strip()
    if line.startswith("tests/") and "::" in line:
        count += 1
        print(f"  {line}")

print(f"\nTotal: {count} tests deselected by -m 'not integration and not slow_integration'")

# Check if any online tests are NOT marked as integration/slow
print()
print("=== Online-only tests (not integration/slow_integration) ===")
result3 = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q", "-m", "online"],
    capture_output=True, text=True
)
online_count = 0
for line in result3.stdout.strip().split("\n"):
    line = line.strip()
    if line.startswith("tests/") and "::" in line:
        online_count += 1
        print(f"  {line}")
print(f"Online-only tests: {online_count}")

# Check which tests use @pytest.mark.online vs @pytest.mark.integration
print()
print("=== Online marker usage ===")
import os
online_marker_files = []
integration_marker_files = []
for root, dirs, files in os.walk("tests"):
    for fname in files:
        if fname.endswith(".py"):
            fpath = os.path.join(root, fname)
            with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            if "@pytest.mark.online" in content:
                online_marker_files.append(fname)
            if "@pytest.mark.integration" in content or "@pytest.mark.slow_integration" in content:
                integration_marker_files.append(fname)

print(f"Files with @pytest.mark.online: {len(online_marker_files)}")
for f in sorted(set(online_marker_files)):
    print(f"  {f}")
print(f"Files with @pytest.mark.integration: {len(integration_marker_files)}")
for f in sorted(set(integration_marker_files)):
    print(f"  {f}")
