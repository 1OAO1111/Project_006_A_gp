import subprocess, sys, os, json, hashlib, tempfile, shutil
from pathlib import Path
from datetime import datetime, timezone

# Check production_acceptance interface
sys.path.insert(0, "src")
try:
    from src.production_acceptance import run_production_acceptance
    import inspect
    sig = inspect.signature(run_production_acceptance)
    print(f"run_production_acceptance signature: {sig}")
except Exception as e:
    print(f"Error importing: {e}")

# Check canary_validation interface  
try:
    from src.canary_validation import main as canary_main
    import inspect
    sig = inspect.signature(canary_main)
    print(f"datahub-canary signature: {sig}")
except Exception as e:
    print(f"Error importing canary: {e}")

# Check promotion_gate interface
try:
    from src.promotion_gate import create_evidence_bundle, verify_evidence_bundle
    print("promote create/verify functions found")
except Exception as e:
    print(f"Error importing promotion_gate: {e}")
