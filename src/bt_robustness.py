"""Robustness of the strategy backtest (v3). The v3 backtest has no random sampling (the
scenario set is deterministic), so the uncertainty that matters is the short sample of quarters.

Moving-block bootstrap over quarters (block 2, 5000 draws) of each strategy's quarterly P&L
difference against (a) M0, USB's actual policy, and (b) the main VAR-LIN strategy; 90% intervals
for the cumulative difference and the difference in P&L volatility. Run for the base case and
the scarce-collateral case.

Run:  python src/bt_robustness.py      -> results/bt_bootstrap_dev.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

RES = Path(__file__).resolve().parents[1] / "results"
N_BOOT, BLOCK = 5000, 2
CASES = {"base": "bt_log_dev.csv", "scarce_collateral": "bt_log_dev_loan_lendable0.1_c_min_dep0.05.csv"}

out = []
for case, fname in CASES.items():
    if not (RES / fname).exists():
        continue
    P = pd.read_csv(RES / fname).pivot(index="qtr", columns="strategy", values="pnl")
    T = len(P)
    rng = np.random.default_rng(0)
    starts = rng.integers(0, T - BLOCK + 1, (N_BOOT, int(np.ceil(T / BLOCK))))
    idx = (starts[:, :, None] + np.arange(BLOCK)).reshape(N_BOOT, -1)[:, :T]
    for ref in ["M0", "VAR-LIN"]:
        for m in P.columns.drop(ref):
            d = (P[m] - P[ref]).values
            d_cum = d[idx].sum(1)
            d_vol = P[m].values[idx].std(1, ddof=1) - P[ref].values[idx].std(1, ddof=1)
            out.append({"case": case, "strategy": m, "vs": ref, "cum_diff": d.sum(),
                        "cum_lo90": np.quantile(d_cum, 0.05), "cum_hi90": np.quantile(d_cum, 0.95),
                        "vol_diff": P[m].std() - P[ref].std(),
                        "vol_lo90": np.quantile(d_vol, 0.05), "vol_hi90": np.quantile(d_vol, 0.95)})
b = pd.DataFrame(out)
b.to_csv(RES / "bt_bootstrap_dev.csv", index=False)
print(b.round(3).to_string(index=False))
