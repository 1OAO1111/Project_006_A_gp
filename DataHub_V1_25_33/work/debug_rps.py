import os, sys
os.environ["DATAHUB_ENV"] = "production"
os.environ["DATAHUB_BAR_PROVIDER_ENABLED"] = "existing,baostock,akshare"
os.environ["DATAHUB_BAR_PROVIDER_ORDER"] = "akshare,baostock,existing"
os.environ["DATAHUB_PROVIDER_AKSHARE_MAX_ATTEMPTS"] = "4"

# Remove cached modules
for mod in list(sys.modules.keys()):
    if "src" in mod or "dotenv" in mod:
        del sys.modules[mod]

from pathlib import Path
from dotenv import dotenv_values

# Load env files like runtime_config does
project_root = Path(".")
env_files = []
env_file = project_root / ".env"
if env_file.exists():
    env_files.append(env_file)
    print(f"Loading .env: {env_file}")

# Also check config environments
config_dir = project_root / "config" / "environments"
if config_dir.exists():
    env_files.append(config_dir / "production.env.example")
    print(f"Loading production.env.example: {config_dir / 'production.env.example'}")

all_values = {}
for ef in env_files:
    vals = dotenv_values(ef)
    all_values.update(vals)

print("\nRelevant env vars:")
for provider in ["baostock", "akshare", "existing"]:
    prefix = f"DATAHUB_PROVIDER_{provider.upper()}_"
    rps_key = prefix + "REQUESTS_PER_SECOND"
    val = all_values.get(rps_key)
    print(f"  {rps_key} = {repr(val)}")

# Now test _parse_optional_float
from src.runtime_config import _parse_optional_float

base_rps = 2.0
for provider in ["baostock", "akshare"]:
    prefix = f"DATAHUB_PROVIDER_{provider.upper()}_"
    raw = all_values.get(prefix + "REQUESTS_PER_SECOND")
    rps = _parse_optional_float(raw, name=prefix + "REQUESTS_PER_SECOND", default=base_rps)
    print(f"\n{provider}: raw={repr(raw)}, rps={rps}, rps is None: {rps is None}")
