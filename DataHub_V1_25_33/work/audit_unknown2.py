import re

with open("work/TEST_FAILURES_RAW_25_33.txt", "r", encoding="utf-16") as f:
    content = f.read()

lines = content.split("\n")

unknown_tests = [
    "test_datahub_explicit_akshare_source_uses_provider_router_even_when_feature_flag_disabled",
    "test_legacy_chain_source_auto_no_router",
    "test_legacy_chain_source_akshare_no_router",
    "test_explicit_source_with_router_flag_disabled",
    "test_auto_source_without_router_uses_legacy",
    "test_offline_production_acceptance_validates_restart_fallback_and_lineage",
    "test_explicit_provider_router_only_fetches_right_gap_after_partial_cache",
    "test_auto_provider_router_can_incrementally_reuse_inferred_provider_cache",
]

# For each unknown test, find the error block before its FAILED line
for func_name in unknown_tests:
    for i, line in enumerate(lines):
        if func_name in line and line.strip().startswith("FAILED"):
            # Look backwards for E lines (error)
            found_error = False
            for j in range(i-1, max(0, i-200), -1):
                if lines[j].strip().startswith("E   "):
                    err = lines[j].strip()[3:].strip()
                    print(f"{func_name}: {err[:100]}")
                    found_error = True
                    break
            if not found_error:
                # Check if it's a class-based test
                print(f"{func_name}: NO_ERROR_LINE (class-based?)")
            break
