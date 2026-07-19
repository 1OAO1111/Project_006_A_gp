content = """# Versioning Policy v1 — DataHub

**Version:** 1.0
**Package version:** 0.2.0 (datahub-v1)
**Last verified:** 2026-07-13
**Source:** pyproject.toml, src/storage/manager.py, docs/*.md

---

## 1. Four Version Types

DataHub tracks four distinct versions. They serve different purposes and must not be confused:

### Package Version (pyproject.toml)

| Field | Value | Format |
|---|---|---|
| `name` | datahub-v1 | Semantic version: MAJOR.MINOR.PATCH |
| `version` | 0.2.0 | PEP 440 compliant |

- **MAJOR**: Breaking changes to public API or data schema.
- **MINOR**: New features, new methods, new provider support. Backward compatible.
- **PATCH**: Bug fixes only. No API or schema changes.

This version appears in `pip show datahub-v1` and wheel/sdist filenames.

### Schema Version (storage layer)

Tracks the structure of stored data files (Parquet schemas, DuckDB tables).

- Stored in `dataset_versions` table per dataset.
- Incremented when column types change, columns are added/removed, or OHLC constraints change.
- Current schema version: `"1"` (defined in `PartitionDescriptor.schema_version`).
- Schema version is independent of package version. A package 0.2.0 may read schema v1 and v2 data.

### Report Version (test/release reports)

Version identifier for release artifacts and test reports.

- Format: `25.MM` where MM is the release milestone number.
- Examples: `25.30`, `25.31`, `25.32`, `25.33`, `25.34`.
- Incremented for each production acceptance cycle.
- Appears in `CHANGELOG_25_MM.md`, `TEST_REPORT_25_MM.md`, etc.
- Not tied to package version. Multiple report versions may ship under the same package version.

### Gate Version (promotion gate)

Version identifier for the production promotion gate policy.

- Controls which checks are required before promoting a release.
- Incremented when gate criteria change (e.g., adding a new required test suite).
- Stored in promotion gate evidence bundle metadata.
- Current gate version: `"1"`.

## 2. Version Relationships

```
Package 0.2.0
├── Schema v1 (BAR_SCHEMA, stock_master, trade_calendar)
├── Report 25.34 (this cycle)
└── Gate v1 (production promotion policy)
```

Key rules:

1. **Package version** controls pip installability and API compatibility.
2. **Schema version** controls data file format compatibility. Old readers must handle newer schemas gracefully.
3. **Report version** controls which tests were run and their results. Each release cycle gets a unique report version.
4. **Gate version** controls which checks are enforced. Newer gates may reject older reports.

## 3. Backward Compatibility Rules

### Stable API (DataHub public methods)

- Method signatures must not change between minor releases.
- Return types must remain compatible.
- New optional parameters may be added with default values.
- Existing parameters may not be removed or have their defaults changed.

### Data Schema

- New columns may be added to Parquet tables (readers ignore unknown columns).
- Column types must not change without incrementing schema version.
- Deleted columns require schema version bump and a migration path.
- OHLC constraint changes require schema version bump.

### Provider Contract

- New exception types may be added as subclasses.
- Existing exception attributes must not be removed.
- New provider sources may be added without breaking existing code.

## 4. Deprecation Policy

1. **Announce**: Mark deprecated method/parameter with docstring noting deprecation date and replacement.
2. **Warn**: Emit `DeprecationWarning` (via `warnings.warn`) for one full release cycle.
3. **Remove**: Remove deprecated API at next major version bump.

## 5. Breaking Change Rules

A change is **breaking** if it:

- Removes or renames a stable public method.
- Changes a method signature in an incompatible way.
- Deletes a column from a published schema without migration.
- Changes the partition directory structure.
- Alters the meaning of an existing enum value (freq, adjust, source).

Breaking changes require:

1. Major version bump (e.g., 0.x.x -> 1.0.0).
2. Schema version increment.
3. Migration script in `scripts/`.
4. Updated CHANGELOG with migration instructions.
5. Gate version increment if the change affects promotion criteria.

## 6. Version File Locations

| Version Type | Location |
|---|---|
| Package | `pyproject.toml` [project] section |
| Schema | `src/schemas.py::BAR_SCHEMA`, `PartitionDescriptor.schema_version` |
| Report | `CHANGELOG_25_MM.md`, `TEST_REPORT_25_MM.md` filename |
| Gate | `src/promotion_gate.py::GATE_VERSION` constant |
| Dataset | `dataset_versions` table in DuckDB |
"""

with open("docs/versioning_policy.md", "w", encoding="utf-8") as f:
    f.write(content)
print(f"Created docs/versioning_policy.md ({len(content)} bytes)")
