# Read source files for contract verification
import re, sys
sys.path.insert(0, "src")

# Check DataHub __init__ signature
with open("src/datahub.py", "r", encoding="utf-8") as f:
    content = f.read()

m = re.search(r"def __init__\(self[^)]+\):", content)
if m:
    print("__init__ signature:", m.group(0))

# Check for version info
m2 = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
if m2:
    print("Version in datahub.py:", m2.group(1))

# Check schema_version usage
schema_refs = re.findall(r'schema_version.*?["\']([^"\']+)["\']', content)
print("Schema versions found:", set(schema_refs))

# Check dataset_versions table
with open("src/storage/manager.py", "r", encoding="utf-8") as f:
    mgr = f.read()
dv_refs = re.findall(r'dataset_versions', mgr)
print("dataset_versions references:", len(dv_refs))
