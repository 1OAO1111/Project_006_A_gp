import subprocess, sys

# Run pytest collect with default markers (not online, not slow)
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/", "--collect-only", "-q"],
    capture_output=True, text=True
)
output = result.stdout

# Parse collection summary
for line in output.split("\n"):
    if "deselected" in line.lower() or "collected" in line.lower():
        print(line.strip())

# Count by marker
online_count = 0
slow_count = 0
integration_count = 0
slow_integration_count = 0
no_marker_count = 0

for line in output.split("\n"):
    if "test_" in line and not line.startswith("=="):
        if "@online" in line:
            online_count += 1
        elif "@slow_integration" in line:
            slow_integration_count += 1
        elif "@integration" in line:
            integration_count += 1
        elif "@slow" in line:
            slow_count += 1
        else:
            no_marker_count += 1

print(f"\n--- Marker Breakdown ---")
print(f"online marker: {online_count}")
print(f"slow_integration marker: {slow_integration_count}")
print(f"integration marker: {integration_count}")
print(f"slow marker: {slow_count}")
print(f"no marker: {no_marker_count}")

# Check deselected tests
lines = output.split("\n")
deselected_tests = []
for line in lines:
    if line.startswith("deselected:"):
        # Parse the list after "deselected:"
        parts = line.split(":")
        if len(parts) > 1:
            test_names = parts[1].strip().split(",")
            for t in test_names:
                t = t.strip()
                if t:
                    deselected_tests.append(t)
        break

# Also check the "X/Y tests collected (Z deselected)" line
for line in lines:
    m = None
    import re
    m = re.match(r"(\d+)/(\d+) tests collected \((\d+) deselected\)", line.strip())
    if m:
        passed = int(m.group(1))
        total = int(m.group(2))
        deselected = int(m.group(3))
        print(f"\n--- Collection Summary ---")
        print(f"Collected: {passed}")
        print(f"Deselected: {deselected}")
        print(f"Total: {total}")
        print(f"Addopts: -m 'not integration and not slow_integration'")
        print(f"Expected deselected = integration + slow_integration = {integration_count} + {slow_integration_count} = {integration_count + slow_integration_count}")
        break
