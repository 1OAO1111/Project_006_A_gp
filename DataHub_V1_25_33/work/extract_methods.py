import ast, sys
sys.path.insert(0, "src")

# Read all public methods from DataHub class
with open("src/datahub.py", "r", encoding="utf-8") as f:
    content = f.read()

tree = ast.parse(content)
public_methods = []
for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef) and node.name == "DataHub":
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                ds = ast.get_docstring(item) or ""
                first_line = ds.split("\n")[0].strip() if ds else ""
                public_methods.append((item.name, first_line))

print(f"Total public methods: {len(public_methods)}")

# Group by category
categories = {}
for name, ds in sorted(public_methods):
    # Determine category based on method name prefix/pattern
    if name.startswith("get_") or name.startswith("is_") or name.startswith("has_"):
        cat = "queries"
    elif name.startswith("set_") or name.startswith("enable_") or name.startswith("disable_"):
        cat = "configuration"
    elif name.startswith("update_") or name.startswith("save_") or name.startswith("batch_update_"):
        cat = "updates"
    elif name.startswith("refresh_") or name.startswith("ensure_"):
        cat = "maintenance"
    elif name.startswith("export_") or name.startswith("audit_") or name.startswith("classify_"):
        cat = "audit"
    elif name.startswith("daily_bar") or name.startswith("stock_master") or name.startswith("trade_calendar") or name.startswith("data_lineage"):
        cat = "services"
    elif name in ("close", "__enter__", "__exit__"):
        cat = "lifecycle"
    elif name.startswith("validate_") or name.startswith("evaluate_"):
        cat = "validation"
    elif name.startswith("list_") or name.startswith("delete_") or name.startswith("purge_") or name.startswith("retry_"):
        cat = "batch_management"
    elif name.startswith("normalize_") or name.startswith("search_") or name.startswith("get_sector") or name.startswith("adjust_") or name.startswith("build_"):
        cat = "utilities"
    else:
        cat = "other"
    
    if cat not in categories:
        categories[cat] = []
    categories[cat].append(name)

for cat, methods in sorted(categories.items()):
    print(f"\n{cat} ({len(methods)}):")
    for m in methods:
        print(f"  - {m}")
