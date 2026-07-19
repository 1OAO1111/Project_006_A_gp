# Verify contracts match code
import ast, sys, re
sys.path.insert(0, "src")

print("=== 1. Verify DataHub public methods in contract ===")
with open("docs/public_api_contract_v1.md", "r", encoding="utf-8") as f:
    contract_content = f.read()

# Extract methods from contract
contract_methods = set(re.findall(r"\| (`(\w+)`)\|", contract_content))
contract_method_names = {m[1] for m in contract_methods if not m[1].startswith("_")}

# Extract methods from source
with open("src/datahub.py", "r", encoding="utf-8") as f:
    src_content = f.read()
tree = ast.parse(src_content)
source_methods = set()
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "DataHub":
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                source_methods.add(item.name)

# Check for discrepancies
missing_from_contract = source_methods - contract_method_names
extra_in_contract = contract_method_names - source_methods

if missing_from_contract:
    print(f"  WARNING: Methods in source but NOT in contract: {sorted(missing_from_contract)}")
else:
    print(f"  OK: All {len(source_methods)} public methods are in contract")

if extra_in_contract:
    print(f"  NOTE: Extra methods in contract (may be properties/aliases): {sorted(extra_in_contract)}")

print(f"\n=== 2. Verify BAR_SCHEMA columns ===")
with open("src/schemas.py", "r", encoding="utf-8") as f:
    schema_content = f.read()

schema_cols = re.findall(r'"(\w+)"', schema_content)
bar_columns = [c for c in schema_cols if c in ["symbol","market","datetime","freq","open","high","low","close","volume","amount","source","adjust"]]
print(f"  Source columns: {bar_columns}")

contract_cols = re.findall(r"\|\s+\`(\w+)\`\s+\|", contract_content)
contract_bar_cols = [c for c in contract_cols if c in bar_columns]
print(f"  Contract columns: {contract_bar_cols}")

if set(bar_columns) == set(contract_bar_cols):
    print("  OK: Schema columns match")
else:
    print(f"  MISMATCH: source={set(bar_columns)}, contract={set(contract_bar_cols)}")

print(f"\n=== 3. Verify Provider exceptions ===")
with open("src/providers/errors.py", "r", encoding="utf-8") as f:
    errors_content = f.read()

exception_classes = re.findall(r"class (\w+Error)\(", errors_content)
print(f"  Source exceptions: {exception_classes}")

contract_exceptions = set(re.findall(r"\|\s+\`(\w+)\`", contract_content))
found_in_contract = [e for e in exception_classes if e in contract_content]
print(f"  In contract: {found_in_contract}")

if len(found_in_contract) >= len(exception_classes) * 0.8:
    print("  OK: Most exceptions documented")
else:
    missing = [e for e in exception_classes if e not in contract_content]
    print(f"  WARNING: Missing from contract: {missing}")

print(f"\n=== 4. Verify versioning policy ===")
with open("docs/versioning_policy.md", "r", encoding="utf-8") as f:
    vp_content = f.read()

# Check four version types are defined
for vtype in ["Package Version", "Schema Version", "Report Version", "Gate Version"]:
    if vtype in vp_content:
        print(f"  OK: {vtype} documented")
    else:
        print(f"  MISSING: {vtype}")

print("\n=== Verification complete ===")
