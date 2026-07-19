import textwrap
content = textwrap.dedent("""\
# Test Failure Triage DataHub V1 25.33

**Date:** 2026-07-13
**Baseline (25.33 release):** 1184 passed, 31 deselected, 0 failed
**Post-migration before fix:** 1120 passed, 53 failed, 17 deselected
**After fix:** 1184 passed, 31 deselected, 0 failed

---

## Exact Classification of 53 Failures

| Category | Count | Root Cause | Fix Applied |
|---|---|---|---|
| fsync_OSError | 52 | Windows does not support os.fsync on read-only file descriptors. Error: [Errno 9] Bad file descriptor at src/storage/atomic_writer.py:87 | Changed _fsync_file() from open("rb") to open("r+b") — read-write mode is compatible with os.fsync on all platforms including Windows |
| KeyError requests_per_second | 1 | .env contained DATAHUB_PROVIDER_BAOSTOCK_REQUESTS_PER_SECOND=unlimited, which overrode the production profile default of 2.0. The _load_provider_policies() function then executed policy.pop("requests_per_second", None) because unlimited parses to None | Removed REQUESTS_PER_SECOND overrides from .env to let production profile defaults apply |
| **TOTAL** | **53** | | |
""")
with open("TEST_FAILURE_TRIAGE_25_33.md", "w", encoding="utf-8") as f:
    f.write(content)
print("Created TEST_FAILURE_TRIAGE_25_33.md")
