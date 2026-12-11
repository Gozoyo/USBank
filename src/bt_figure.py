"""Figure for the strategy backtest: cumulative P&L, LCR and pool duration by strategy.

Run:  python src/bt_figure.py   (after backtest.py dev and holdout)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

RES = Path(__file__).resolve().parents[1] / "results"
COL = {"M0": "#444444", "M1": "#9e9ac8", "M2": "#6baed6", "M3": "#fd8d3c", "M4": "#31a354"}
LAB = {"M0": "M0 bank baseline", "M1": "M1 static LP", "M2": "M2 VAR", "M3": "M3 XGBoost",
       "M4": "M4 forward + RW errors"}

dev = pd.read_csv(RES / "bt_log_dev.csv")
hold = pd.read_csv(RES / "bt_log_holdout.csv")
fig, ax = plt.subplots(1, 3, figsize=(16, 4.2))
for k, (df, title) in enumerate([(dev, "Development 2022Q3-2025Q3"), (hold, "Holdout 2025Q4-2026Q2")]):
    for m, g in df.groupby("strategy"):
        ax[k].plot(g["qtr"], g["pnl"].cumsum(), marker="o", ms=3, color=COL[m], label=LAB[m])
    ax[k].set_title(f"Cumulative pool P&L, $bn ({title})", fontsize=10)
    ax[k].tick_params(axis="x", rotation=60, labelsize=7)
    ax[k].axhline(0, color="grey", lw=0.5)
ax[0].legend(fontsize=8)
both = pd.concat([dev, hold])
for m, g in both.groupby("strategy"):
    ax[2].plot(g["qtr"], g["lcr"], marker=".", color=COL[m], label=LAB[m])
ax[2].axhline(1.0, color="red", lw=0.8, ls="--")
ax[2].set_title("LCR (proxy, calibrated to USB disclosures)", fontsize=10)
ax[2].tick_params(axis="x", rotation=60, labelsize=7)
fig.tight_layout()
fig.savefig(RES / "fig_bt_strategies.png", dpi=150)
print("saved fig_bt_strategies.png")
