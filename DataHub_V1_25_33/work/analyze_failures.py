import re

f = open("work/TEST_FAILURES_RAW_25_33.txt", "r", encoding="utf-16")
content = f.read()
f.close()

lines = content.split("\n")

# Find the FAILURES header to split body from summary
failures_header_idx = None
for i, line in enumerate(lines):
    if "FAILURES" in line and "====" in line:
        failures_header_idx = i
        break

print(f"FAILURES header at line {failures_header_idx}")

# Parse test bodies (between FAILURES header and short test summary)
summary_start = None
for i in range(failures_header_idx, len(lines)):
    if "short test summary" in lines[i]:
        summary_start = i
        break

body_lines = lines[failures_header_idx:summary_start] if summary_start else []
print(f"Body lines: {len(body_lines)}")

# Extract test name -> error mapping from body
current_test = None
test_errors = {}

for line in body_lines:
    m = re.match(r"_{3,}\s+(test_\w+|Test\w+::\w+)\s+_{3,}", line)
    if m:
        current_test = m.group(1)
        test_errors[current_test] = []
    
    if current_test and line.strip().startswith("E   "):
        err = line.strip()[3:].strip()
        if len(test_errors[current_test]) == 0:
            test_errors[current_test].append(err)

print(f"\nTests with errors: {len(test_errors)}")
print("\n=== Error classification ===")
from collections import Counter
error_types = Counter()
for test, errs in test_errors.items():
    err = errs[0] if errs else "UNKNOWN"
    if "Bad file descriptor" in err or "Errno 9" in err:
        cat = "fsync_OSError"
    elif "requests_per_second" in err:
        cat = "KeyError_config"
    elif "AssertionError" in err or "False is True" in err:
        cat = "AssertionError"
    else:
        cat = f"other({err[:40]})"
    error_types[cat] += 1

for cat, count in error_types.most_common():
    print(f"  {cat}: {count}")

# Show which tests have non-fsync errors
print("\n=== Non-fsync failures ===")
for test, errs in sorted(test_errors.items()):
    err = errs[0] if errs else "UNKNOWN"
    if "Bad file descriptor" not in err and "Errno 9" not in err:
        print(f"  {test}")
        print(f"    Error: {err[:120]}")
