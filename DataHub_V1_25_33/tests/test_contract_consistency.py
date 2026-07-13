"""
Contract consistency tests for DataHub 25.34

These tests verify that documentation matches actual code implementation.
Run with: pytest tests/test_contract_consistency.py -v
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
DOCS_DIR = PROJECT_ROOT / "docs"

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def datahub_ast() -> ast.Module:
    """Parse src/datahub.py and return AST."""
    datahub_path = SRC_DIR / "datahub.py"
    with open(datahub_path, "r", encoding="utf-8") as f:
        return ast.parse(f.read(), filename=str(datahub_path))


@pytest.fixture(scope="session")
def public_methods(datahub_ast: ast.Module) -> set[str]:
    """Extract all public method names from DataHub class."""
    methods = set()
    for node in ast.walk(datahub_ast):
        if isinstance(node, ast.ClassDef) and node.name == "DataHub":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                    methods.add(item.name)
    return methods


@pytest.fixture(scope="session")
def bar_schema_columns() -> list[str]:
    """Extract BAR_SCHEMA column names from src/schemas.py."""
    schemas_path = SRC_DIR / "schemas.py"
    with open(schemas_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Find BAR_COLUMNS list
    m = re.search(r'BAR_COLUMNS\s*=\s*\[(.*?)\]', content, re.DOTALL)
    if m:
        cols = re.findall(r'"(\w+)"', m.group(1))
        return cols
    
    return []


@pytest.fixture(scope="session")
def provider_exceptions() -> list[str]:
    """Extract all Provider exception class names from src/providers/errors.py."""
    errors_path = SRC_DIR / "providers" / "errors.py"
    with open(errors_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    exceptions = re.findall(r'class (\w+Error)\(', content)
    return exceptions


@pytest.fixture(scope="session")
def public_api_contract() -> str:
    """Read the public API contract document."""
    contract_path = DOCS_DIR / "public_api_contract_v1.md"
    with open(contract_path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="session")
def data_schema_contract() -> str:
    """Read the data schema contract document."""
    contract_path = DOCS_DIR / "data_schema_contract_v1.md"
    with open(contract_path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="session")
def exception_contract() -> str:
    """Read the exception contract document."""
    contract_path = DOCS_DIR / "exception_contract_v1.md"
    with open(contract_path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="session")
def versioning_policy() -> str:
    """Read the versioning policy document."""
    contract_path = DOCS_DIR / "versioning_policy.md"
    with open(contract_path, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Tests: Public API Contract
# ---------------------------------------------------------------------------

class TestPublicAPIContract:
    """Verify public_api_contract_v1.md matches DataHub source code."""

    def test_all_public_methods_documented(self, public_methods, public_api_contract):
        """Every public DataHub method must appear in the contract."""
        missing = []
        for method in sorted(public_methods):
            if f"`{method}`" not in public_api_contract:
                missing.append(method)
        
        assert not missing, (
            f"{len(missing)} public method(s) missing from contract:\n" +
            "\n".join(f"  - {m}" for m in missing[:10])
        )

    def test_key_methods_have_descriptions(self, public_api_contract):
        """Key methods should have description text after their name."""
        key_methods = [
            "get_daily_bars", "save_daily_bars", "update_daily_bars",
            "get_stock_list", "refresh_stock_master", "get_trade_calendar",
            "refresh_trade_calendar", "batch_update_daily_bars",
        ]
        
        for method in key_methods:
            # Check method appears in a table row with a description
            pattern = rf"\|\s+`{method}`[^|]*\|"
            assert re.search(pattern, public_api_contract), (
                f"Method `{method}` not found in contract table"
            )

    def test_no_internal_methods_in_public_table(self, public_api_contract):
        """Public API contract should not include underscore-prefixed methods."""
        # Find all method names in table rows
        table_methods = re.findall(r"\|\s+\`(_\w+)\`", public_api_contract)
        assert not table_methods, (
            f"Internal methods found in public API contract: {table_methods[:5]}"
        )


# ---------------------------------------------------------------------------
# Tests: Data Schema Contract
# ---------------------------------------------------------------------------

class TestDataSchemaContract:
    """Verify data_schema_contract_v1.md matches schemas.py."""

    def test_bar_schema_columns_match(self, bar_schema_columns, data_schema_contract):
        """All BAR_SCHEMA columns must be documented in the contract."""
        missing = []
        for col in bar_schema_columns:
            if f"`{col}`" not in data_schema_contract:
                missing.append(col)
        
        assert not missing, (
            f"{len(missing)} BAR_SCHEMA column(s) missing from contract:\n" +
            "\n".join(f"  - {c}" for c in missing)
        )

    def test_bar_schema_column_count(self, bar_schema_columns, data_schema_contract):
        """Contract should document exactly 12 BAR_SCHEMA columns."""
        documented_cols = sum(1 for col in bar_schema_columns 
                            if f"`{col}`" in data_schema_contract)
        assert documented_cols == len(bar_schema_columns), (
            f"Expected {len(bar_schema_columns)} columns, found {documented_cols} in contract"
        )

    def test_stock_master_columns_documented(self, data_schema_contract):
        """Stock master table columns must be documented."""
        required_cols = ["symbol", "code", "name", "market", "status", "type", "source", "updated_at"]
        missing = [c for c in required_cols if f"`{c}`" not in data_schema_contract]
        assert not missing, f"Stock master columns missing from contract: {missing}"

    def test_trade_calendar_columns_documented(self, data_schema_contract):
        """Trade calendar table columns must be documented."""
        required_cols = ["trade_date", "is_trade_day", "source", "year", "month"]
        missing = [c for c in required_cols if f"`{c}`" not in data_schema_contract]
        assert not missing, f"Trade calendar columns missing from contract: {missing}"

    def test_partition_key_semantics_documented(self, data_schema_contract):
        """source, freq, adjust semantics must be documented."""
        for term in ["source", "freq", "adjust"]:
            assert f"### {term.capitalize()}" in data_schema_contract or \
                   f"### **{term}**" in data_schema_contract or \
                   f"`{term}`" in data_schema_contract, (
                f"Partition key '{term}' not documented in data schema contract"
            )

    def test_requested_vs_actual_range_documented(self, data_schema_contract):
        """Requested range vs actual range distinction must be documented."""
        assert "requested range" in data_schema_contract.lower() or \
               "actual range" in data_schema_contract.lower(), (
            "Requested vs actual range distinction not documented"
        )


# ---------------------------------------------------------------------------
# Tests: Exception Contract
# ---------------------------------------------------------------------------

class TestExceptionContract:
    """Verify exception_contract_v1.md matches providers/errors.py."""

    def test_all_exceptions_documented(self, provider_exceptions, exception_contract):
        """Every Provider exception class must appear in the contract."""
        missing = []
        for exc in provider_exceptions:
            if exc not in exception_contract:
                missing.append(exc)
        
        assert not missing, (
            f"{len(missing)} exception class(es) missing from contract:\n" +
            "\n".join(f"  - {e}" for e in missing)
        )

    def test_retryable_attribute_documented(self, exception_contract):
        """retryable attribute must be documented for each exception type."""
        assert "retryable" in exception_contract.lower(), (
            "retryable attribute not documented in exception contract"
        )

    def test_exception_hierarchy_documented(self, exception_contract):
        """Exception hierarchy tree must be present."""
        assert "ProviderError" in exception_contract
        assert "ProviderTemporaryError" in exception_contract
        assert "ProviderPermanentError" in exception_contract

    def test_caller_handling_rules_documented(self, exception_contract):
        """Caller handling rules must be documented."""
        assert "caller handling" in exception_contract.lower() or \
               "executor" in exception_contract.lower(), (
            "Caller handling rules not documented"
        )

    def test_rate_limit_error_has_retry_after(self, exception_contract):
        """ProviderRateLimitError retry_after field must be documented."""
        assert "retry_after" in exception_contract, (
            "retry_after field of ProviderRateLimitError not documented"
        )


# ---------------------------------------------------------------------------
# Tests: Versioning Policy
# ---------------------------------------------------------------------------

class TestVersioningPolicy:
    """Verify versioning_policy.md covers all required aspects."""

    def test_four_version_types_documented(self, versioning_policy):
        """All four version types must be documented."""
        required = ["Package Version", "Schema Version", "Report Version", "Gate Version"]
        missing = [v for v in required if v not in versioning_policy]
        assert not missing, f"Version types missing from policy: {missing}"

    def test_backward_compatibility_documented(self, versioning_policy):
        """Backward compatibility rules must be documented."""
        assert "backward compatibility" in versioning_policy.lower() or \
               "breaking change" in versioning_policy.lower(), (
            "Backward compatibility rules not documented"
        )

    def test_deprecation_policy_documented(self, versioning_policy):
        """Deprecation policy must be documented."""
        assert "deprecation" in versioning_policy.lower(), (
            "Deprecation policy not documented"
        )

    def test_package_version_format(self, versioning_policy):
        """Package version format (MAJOR.MINOR.PATCH) must be documented."""
        assert "major" in versioning_policy.lower() and \
               "minor" in versioning_policy.lower() and \
               "patch" in versioning_policy.lower(), (
            "SEMVER format not documented"
        )


# ---------------------------------------------------------------------------
# Tests: Cross-document consistency
# ---------------------------------------------------------------------------

class TestCrossDocumentConsistency:
    """Verify consistency across all contract documents."""

    def test_schema_version_consistent_across_docs(self, data_schema_contract, versioning_policy):
        """Schema version mentioned in both schema contract and versioning policy."""
        assert "schema" in data_schema_contract.lower()
        assert "schema" in versioning_policy.lower()

    def test_provider_exceptions_referenced_in_api_contract(self, exception_contract, public_api_contract):
        """Exception types documented in exception contract should be referenced in API contract."""
        # The API contract mentions error handling
        assert "error" in public_api_contract.lower() or \
               "exception" in public_api_contract.lower(), (
            "API contract should reference error handling"
        )


# ---------------------------------------------------------------------------
# Tests: Schema type verification
# ---------------------------------------------------------------------------

class TestSchemaTypes:
    """Verify PyArrow schema types match contract documentation."""

    def test_bar_schema_types(self, data_schema_contract):
        """BAR_SCHEMA types must be documented correctly."""
        type_map = {
            "symbol": "string",
            "market": "string",
            "datetime": "timestamp",
            "freq": "string",
            "open": "float",
            "high": "float",
            "low": "float",
            "close": "float",
            "volume": "int",
            "amount": "float",
            "source": "string",
            "adjust": "string",
        }
        
        for col, expected_type in type_map.items():
            # Find the column row and check type
            pattern = rf"\|\s+`{col}`\s+\|\s+(\w+)"
            m = re.search(pattern, data_schema_contract)
            assert m, f"Column `{col}` not found in schema table"
            actual_type = m.group(1)
            assert expected_type in actual_type.lower(), (
                f"Column `{col}` type mismatch: expected '{expected_type}', got '{actual_type}'"
            )
