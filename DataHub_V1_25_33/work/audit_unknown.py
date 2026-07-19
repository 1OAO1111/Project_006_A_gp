import re

with open("work/TEST_FAILURES_RAW_25_33.txt", "r", encoding="utf-16") as f:
    content = f.read()

lines = content.split("\n")

unknown_tests = [
    "tests/test_datahub_akshare_bar_provider_integration.py::test_datahub_explicit_akshare_source_uses_provider_router_even_when_feature_flag_disabled",
    "tests/test_datahub_smoke.py::TestDataHubSmokeTests::test_legacy_chain_source_auto_no_router",
    "tests/test_datahub_smoke.py::TestDataHubSmokeTests::test_legacy_chain_source_akshare_no_router",
    "tests/test_datahub_smoke.py::TestDataHubSmokeTests::test_explicit_source_with_router_flag_disabled",
    "tests/test_datahub_smoke.py::TestDataHubSmokeTests::test_auto_source_without_router_uses_legacy",
    "tests/test_production_acceptance_25_30.py::test_offline_production_acceptance_validates_restart_fallback_and_lineage",
    "tests/test_provider_router_incremental_coverage.py::test_explicit_provider_router_only_fetches_right_gap_after_partial_cache",
    "tests/test_provider_router_incremental_coverage.py::test_auto_provider_router_can_incrementally_reuse_inferred_provider_cache",
]

# Find each test's error in the raw log
for unknown in unknown_tests:
    parts = unknown.split("::")
    func_name = parts[-1] if len(parts) > 1 else parts[0].split("/")[-1]
    
    # Search for this test's failure block
    found = False
    for i, line in enumerate(lines):
        if f"{func_name}" in line and "FAILED" in line:
            # Print surrounding lines
            start = max(0, i - 20)
            end = min(len(lines), i + 25)
            print(f"\n=== {unknown} ===")
            for j in range(start, end):
                l = lines[j].strip()
                if l and ("E   " in l or "OSError" in l or "KeyError" in l or "AssertionError" in l or "FAILED" in l or "====" in l):
                    print(f"  [{j}] {l[:150]}")
            found = True
            break
    
    if not found:
        print(f"\n=== {unknown} === NOT FOUND IN LOG")
