import ast, sys
sys.path.insert(0, "src")

# Get ALL public methods with descriptions
with open("src/datahub.py", "r", encoding="utf-8") as f:
    content = f.read()

tree = ast.parse(content)
public_methods = []
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "DataHub":
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                ds = ast.get_docstring(item) or ""
                first_line = ds.split("\n")[0].strip() if ds else "(no description)"
                public_methods.append((item.name, first_line))

# Build complete markdown table rows
rows = []
for name, ds in sorted(public_methods):
    # Escape pipe characters in description
    ds_safe = ds.replace("|", "\\|").replace("`", "\\`")
    rows.append(f"| `{name}` | {ds_safe} |")

table_body = "\n".join(rows)

print(table_body)
print(f"\n--- Total rows: {len(rows)} ---")
