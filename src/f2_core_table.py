"""Coefficient table of the core F2 equation (CB: large peers, USB left out), fitted on all
targets up to the freeze quarter. Coefficients are per 1 s.d. of each driver, in pp of
quarterly deposit growth. Writes results/f2_core_coefs.csv.

Run:  python src/f2_core_table.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from f2_experiment import BIG, FREEZE, RES, TAUS, USB, X_CORE, Clipper, load, qkey  # noqa: E402

f = load()
d = f[(f["tk"] <= qkey(FREEZE)) & (f["CERT"] != USB) & (f["log_assets"] >= BIG)]
X = Clipper().fit(d[X_CORE]).transform(d[X_CORE])
rows = []
for t in TAUS:
    r = sm.QuantReg(d["y"].values, sm.add_constant(X.values)).fit(q=t, max_iter=5000)
    for name, b, se in zip(["const"] + X_CORE, r.params, r.bse):
        rows.append({"tau": t, "driver": name, "coef": b, "se": se, "t": b / se})
out = pd.DataFrame(rows)
out.to_csv(RES / "f2_core_coefs.csv", index=False)
print(f"n = {len(d)} bank-quarters, {d['CERT'].nunique()} banks")
print(out.pivot(index="driver", columns="tau", values="coef").round(2).join(
      out.pivot(index="driver", columns="tau", values="t").round(1), rsuffix="_t").to_string())
