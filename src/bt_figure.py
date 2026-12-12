"""Figure for the strategy backtest (v3): cumulative P&L, LCR and survival margin by strategy.

Run:  python src/bt_figure.py   (after backtest.py dev and holdout)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

RES = Path(__file__).resolve().parents[1] / "results"
COL = {"M0": "#444444", "M1": "#9e9ac8", "VAR-XGB": "#d62728", "XGB-XGB": "#fd8d3c",
       "VAR-LIN": "#6baed6", "XGB-LIN": "#3182bd", "VAR-XGB-0": "#e7969c", "FWD-XGB": "#31a354",
       "VAR-XGB-MP-CF": "#7f0000"}
LAB = {"M0": "M0 USB actual", "M1": "M1 static", "VAR-XGB": "VAR-XGB (v4/v5 main)", "XGB-XGB": "XGB-XGB",
       "VAR-LIN": "VAR-LIN", "XGB-LIN": "XGB-LIN", "VAR-XGB-0": "VAR-XGB-0 (no F1->F2 link)",
       "FWD-XGB": "FWD-XGB (forward curve)", "VAR-XGB-MP-CF": "VAR-XGB-MP-CF (v7 main)"}


def draw(dev, hold, name, title):
    dev, hold = (d[d["strategy"].isin(COL)] for d in (dev, hold))     # plotted strategies only
    fig, ax = plt.subplots(1, 4, figsize=(20, 4.2))
    for k, (df, ttl) in enumerate([(dev, "Development 2022Q3-2025Q3"), (hold, "Holdout 2025Q4-2026Q2")]):
        for m, g in df.groupby("strategy", sort=False):
            ax[k].plot(g["qtr"], g["pnl"].cumsum(), marker="o", ms=3, color=COL[m], label=LAB[m])
        ax[k].set_title(f"Cumulative pool P&L, $bn ({ttl})", fontsize=9)
        ax[k].tick_params(axis="x", rotation=60, labelsize=7)
    ax[0].legend(fontsize=7)
    both = pd.concat([dev, hold])
    for m, g in both.groupby("strategy", sort=False):
        ax[2].plot(g["qtr"], g["lcr"], marker=".", color=COL[m])
        ax[3].plot(g["qtr"], g["survival_margin"], marker=".", color=COL[m])
    ax[2].axhline(1.0, color="red", lw=0.8, ls="--")
    ax[2].set_title("LCR (USB disclosure rates, t-1)", fontsize=9)
    ax[3].axhline(0.0, color="red", lw=0.8, ls="--")
    ax[3].set_title("90-day survival margin, common stress, $bn", fontsize=9)
    for a in ax[2:]:
        a.tick_params(axis="x", rotation=60, labelsize=7)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(RES / name, dpi=150)
    print("saved", name)


draw(pd.read_csv(RES / "bt_log_dev.csv"), pd.read_csv(RES / "bt_log_holdout.csv"),
     "fig_bt_strategies.png", "Base case (USB collateral, C_min = 1% of deposits)")
sc = RES / "runs" / "bt_log_dev_loan_lendable0.1_c_min_dep0.05.csv"
sh = RES / "runs" / "bt_log_holdout_loan_lendable0.1_c_min_dep0.05.csv"
if sc.exists() and sh.exists():
    draw(pd.read_csv(sc), pd.read_csv(sh), "fig_bt_scarce_collateral.png",
         "Scarce collateral (lendable 10% of residential loans, C_min = 5% of deposits)")
