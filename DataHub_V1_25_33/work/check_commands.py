import os, sys, json, subprocess, hashlib, tempfile, shutil
from pathlib import Path
from datetime import datetime, timezone

# Read existing production acceptance and canary modules
sys.path.insert(0, "src")

# Check what's available
available_commands = []
for name in ["daily_bar_cli", "runtime_config", "production_acceptance", 
             "canary_validation", "promotion_gate", "release_rehearsal"]:
    try:
        __import__(f"src.{name}")
        available_commands.append(name)
    except ImportError:
        pass

print("Available src modules:", available_commands)

# Check entry points from pyproject.toml
with open("pyproject.toml", "r", encoding="utf-8") as f:
    pyproject = f.read()

import re
scripts_section = re.search(r"\[project\.scripts\](.*?)(?=\[|$)", pyproject, re.DOTALL)
if scripts_section:
    entries = scripts_section.group(1)
    for line in entries.strip().split("\n"):
        if "=" in line:
            key, val = line.split("=", 1)
            print(f"  CLI: {key.strip()} -> {val.strip()}")
