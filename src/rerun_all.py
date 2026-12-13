"""Rerun every C1/C2 result after a model change (F1/F2 forecasts are reused as they are).

Run:  python src/rerun_all.py            # main windows, forward decision, every sensitivity run
      python src/rerun_all.py --jobs 6   # parallel sensitivity runs (default 4)

Order: backtest oos/dev/holdout (main results) -> forward decision -> every tagged run already in
results/runs/ (its overrides are read back from the file name, e.g. bt_log_dev_lcr_min1.1.csv ->
lcr_min=1.1) -> the analysis scripts that read those logs. The ML-value runs (tag "_mlv...") are
redone by ml_value.py itself.
"""
from __future__ import annotations

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
WINDOWS = ["oos", "dev", "holdout"]
POST = ["bt_robustness.py dev", "bt_robustness.py oos", "bt_figure.py", "compare_usb.py", "usb_vs_model.py",
        "v5_experiments.py", "v6_experiments.py", "ml_value.py", "energy_case.py", "review_checks.py"]


def sh(cmd: str) -> None:
    print(">>", cmd, flush=True)
    r = subprocess.run(f'"{PY}" src/{cmd}', shell=True, cwd=ROOT, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-4000:], flush=True)
        raise SystemExit(f"failed: {cmd}")


def tagged_runs() -> list[str]:
    """Every results/runs/bt_log_<window>_<tag>.csv -> 'backtest.py <window> k=v ...'."""
    out = []
    for f in sorted((ROOT / "results" / "runs").glob("bt_log_*.csv")):
        m = re.match(r"bt_log_(oos|dev|holdout|forward)_(.+)\.csv$", f.name)
        if not m or m.group(2).startswith("mlv"):
            continue
        pairs = re.findall(r"([a-z_]+?)(-?\d+(?:\.\d+)?)(?:_|$)", m.group(2))
        if "".join(f"_{k}{v}" for k, v in pairs) != "_" + m.group(2):
            print("skip (cannot parse):", f.name); continue
        out.append(f"backtest.py {m.group(1)} " + " ".join(f"{k}={v}" for k, v in pairs))
    return out


if __name__ == "__main__":
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 4
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(sh, [f"backtest.py {w}" for w in WINDOWS]))
    sh("forward_test.py")
    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(sh, tagged_runs()))
    for c in POST:
        sh(c)
    print("done")
