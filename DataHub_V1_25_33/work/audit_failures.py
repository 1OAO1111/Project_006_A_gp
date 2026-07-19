import re
from collections import defaultdict

with open("work/TEST_FAILURES_RAW_25_33.txt", "r", encoding="utf-16") as f:
    content = f.read()

lines = content.split("\n")

# Extract all FAILED test names
failed_tests = []
for line in lines:
    m = re.match(r"^FAILED\s+(tests/[^:]+)::(.+)$", line)
    if m:
        failed_tests.append((m.group(1).strip(), m.group(2).strip()))

print(f"Total FAILED tests: {len(failed_tests)}")

# Now extract error type for each test from the FAILURES section
failures_header_idx = None
summary_start = None
for i, line in enumerate(lines):
    if "FAILURES" in line and "====" in line:
        failures_header_idx = i
    if summary_start is None and "short test summary" in line.lower():
        summary_start = i
        break

body = lines[failures_header_idx:summary_start] if summary_start else lines[failures_header_idx:]

# Parse test bodies
current_test_name = None
test_errors = {}
for line in body:
    m = re.match(r"_{3,}\s+(test_\w+|Test\w+::\w+)\s+_{3,}", line)
    if m:
        current_test_name = m.group(1)
        test_errors[current_test_name] = []
    
    if current_test_name and line.strip().startswith("E   "):
        err = line.strip()[3:].strip()
        if len(test_errors[current_test_name]) == 0:
            test_errors[current_test_name].append(err)

# Classify each test
fsync_tests = []
keyerror_tests = []
assertion_tests = []
other_tests = []

for test_path, test_func in failed_tests:
    fname = test_path.replace("\\", "/").split("/")[-1]
    # Match test name in body
    matched_error = None
    for body_name, errs in test_errors.items():
        if body_name == test_func or (fname in test_path and body_name in test_path):
            if errs:
                matched_error = errs[0]
                break
    
    if not matched_error:
        # Try partial match
        for body_name, errs in test_errors.items():
            if test_func in body_name or body_name in test_func:
                if errs:
                    matched_error = errs[0]
                    break
    
    if matched_error:
        if "Bad file descriptor" in matched_error or "Errno 9" in matched_error:
            fsync_tests.append((test_path, test_func, matched_error[:80]))
        elif "requests_per_second" in matched_error:
            keyerror_tests.append((test_path, test_func, matched_error[:80]))
        elif "AssertionError" in matched_error or "False is True" in matched_error:
            assertion_tests.append((test_path, test_func, matched_error[:80]))
        else:
            other_tests.append((test_path, test_func, matched_error[:80]))
    else:
        other_tests.append((test_path, test_func, "NO_ERROR_MATCHED"))

print(f"\n=== EXACT COUNTS ===")
print(f"fsync_OSError:      {len(fsync_tests)}")
print(f"KeyError config:     {len(keyerror_tests)}")
print(f"AssertionError:      {len(assertion_tests)}")
print(f"Other/Unknown:       {len(other_tests)}")
total = len(fsync_tests) + len(keyerror_tests) + len(assertion_tests) + len(other_tests)
print(f"TOTAL:               {total}")

print(f"\n=== fsync_OSError ({len(fsync_tests)}) ===")
for path, func, err in fsync_tests:
    print(f"  {path}::{func}")

print(f"\n=== KeyError config ({len(keyerror_tests)}) ===")
for path, func, err in keyerror_tests:
    print(f"  {path}::{func}")

print(f"\n=== AssertionError ({len(assertion_tests)}) ===")
for path, func, err in assertion_tests:
    print(f"  {path}::{func}")

if other_tests:
    print(f"\n=== Other/Unknown ({len(other_tests)}) ===")
    for path, func, err in other_tests:
        print(f"  {path}::{func} -> {err}")
