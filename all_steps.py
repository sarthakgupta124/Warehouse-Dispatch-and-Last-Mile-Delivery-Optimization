"""
Run the complete pipeline.

  python run_all.py            -> real Olist data in data/raw
  python run_all.py --sample   -> synthetic test data (dry run, ~1-2 minutes)
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = [
    "01_load_to_sqlite.py", "02_run_kpis.py", "03_build_and_eda.py", "04_zone_clustering.py",
    "05_dispatch_lp.py", "06_routing_ortools.py", "07_export_powerbi.py",
]


def main():
    env = os.environ.copy()
    if "--sample" in sys.argv:
        env["OLIST_MODE"] = "sample"
        env.setdefault("ROUTING_TIME_LIMIT_SEC", "5")
        subprocess.check_call([sys.executable, str(ROOT / "src" / "00_generate_sample_data.py")], env=env, cwd=ROOT)
    for step in STEPS:
        print(f"\n{'=' * 70}\nRunning {step}\n{'=' * 70}", flush=True)
        subprocess.check_call([sys.executable, str(ROOT / "src" / step)], env=env, cwd=ROOT)
    print("\nPipeline finished. See outputs/<mode>/ (figures, kpi, powerbi).")


if __name__ == "__main__":
    main()
