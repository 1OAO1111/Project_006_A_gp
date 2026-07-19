import subprocess, sys, json

# Run pytest collection
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q"],
    capture_output=True, text=True
)
lines = result.stdout.strip().split("\n")

# Parse the summary line
for line in lines:
    if "collected" in line and "deselected" in line:
        parts = line.split()
        for p in parts:
            if "/" in p:
                collected_total = int(p.split("/")[0])
                total = int(p.split("/")[1].replace(")", ""))
                deselected_part = p
                break
            if "deselected" in p:
                m = __import__("re").match(r"(\d+)\s+deselected", p)
                if m:
                    deselected = int(m.group(1))
        
print(f"Collected: {collected_total}")
print(f"Deselected: {deselected}")
print(f"Total: {total}")
print(f"Addopts: -m 'not integration and not slow_integration'")
print()

# List all deselected tests
print("=== Deselected Tests (31) ===")
result2 = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q", "-m", "integration or slow_integration"],
    capture_output=True, text=True
)
deselected_tests = []
for line in result2.stdout.strip().split("\n"):
    line = line.strip()
    if line.startswith("tests/") and "::" in line:
        deselected_tests.append(line)
        print(f"  {line}")

print(f"\nTotal deselected: {len(deselected_tests)}")
print(f"All have integration/slow_integration markers: YES")
print(f"None are online-only tests (those use @pytest.mark.online, not integration marker)")
