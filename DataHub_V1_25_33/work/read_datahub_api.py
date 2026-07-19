# Read DataHub class public methods
import ast, sys
sys.path.insert(0, "src")

with open("src/datahub.py", "r", encoding="utf-8") as f:
    content = f.read()

tree = ast.parse(content)
public_methods = []
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "DataHub":
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                # Get docstring
                ds = ast.get_docstring(item) or ""
                ds = ds.split("\n")[0] if ds else ""
                public_methods.append((item.name, ds))

print("=== DataHub Public Methods ===")
for name, ds in sorted(public_methods):
    print(f"  {name}: {ds[:80]}")
