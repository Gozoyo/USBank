"""USB's actual balance sheet vs our model, quarter by quarter (after the backtests).

Three comparisons:
  A. Validation of the accounting model: AOCI change our price model gives USB's actual AFS
     book (M0) vs USB's reported AOCI change (Call Report EQCCOMPI). If the bucket prices were
     wrong, our P&L numbers would be wrong too.
  B. Side-by-side balance sheet: USB actual (M0) vs the main strategy (VAR-XGB), averaged over
     each window: reserves, Treasuries, MBS, secured borrowing, swaps, LCR, survival margin,
     CET1 ex/incl AOCI, IRRBB CET1 hit.
  C. P&L attribution of the difference (model - actual): coupon carry, market-value change,
     funding cost, swaps, trading cost.

Run:  python src/compare_usb.py   -> results/compare_usb_{aoci,sheet,attrib}.csv, fig_compare_usb.png
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
MAIN = "VAR-XGB"
from periods import BACKTEST, PERIODS as TIMELINE  # noqa: E402
WINDOWS = {f"{k} {TIMELINE[k].start}-{TIMELINE[k].end}": k for k in BACKTEST}   # src/periods.py


def actual_aoci() -> pd.Series:
    x = pd.read_csv(RAW / "usb_extra.csv")
    x["qtr"] = pd.to_datetime(x["REPDTE"].astype(str)).dt.to_period("Q").astype(str)
    return x.set_index("qtr")["EQCCOMPI"].sort_index() / 1e6          # $bn


def main() -> None:
    logs = {w: pd.read_csv(RES / f"bt_log_{f}.csv") for w, f in WINDOWS.items()}
    aoci = actual_aoci()

    # A. AOCI validation (M0 holdings, our prices) -------------------------------------------
    rows = []
    for w, d in logs.items():
        m0 = d[d["strategy"] == "M0"]
        for _, r in m0.iterrows():
            t1 = str(pd.Period(r["qtr"], "Q") + 1)
            if t1 in aoci.index and r["qtr"] in aoci.index:
                rows.append({"window": w, "qtr": r["qtr"], "model_d_aoci_aftertax": 0.79 * r["d_aoci"],
                             "actual_d_aoci": aoci[t1] - aoci[r["qtr"]]})
    A = pd.DataFrame(rows)
    A.to_csv(RES / "compare_usb_aoci.csv", index=False)
    c = A[["model_d_aoci_aftertax", "actual_d_aoci"]].corr().iloc[0, 1]
    beta = np.polyfit(A["model_d_aoci_aftertax"], A["actual_d_aoci"], 1)[0]
    print(f"A. AOCI: corr(model, actual) = {c:.2f}, slope = {beta:.2f}, n = {len(A)}; "
          f"cum model {A['model_d_aoci_aftertax'].sum():.1f} vs actual {A['actual_d_aoci'].sum():.1f} $bn")
    for w, g in A.groupby("window", sort=False):
        print(f"   {w}: corr {g.corr(numeric_only=True).iloc[0, 1]:.2f}, cum model "
              f"{g['model_d_aoci_aftertax'].sum():.1f} vs actual {g['actual_d_aoci'].sum():.1f}")

    # B. balance-sheet side by side -------------------------------------------------------------
    cols = {"x_res": "reserves", "x_bill": "T-bills", "x_n2y": "2y notes", "x_n5y": "5y notes",
            "x_mbs": "agency MBS", "borrow": "secured borrowing", "contingent": "contingent line",
            "swap_notional": "pay-fixed swaps", "encumbered": "pledged securities",
            "dur_pool": "pool duration (yrs)", "lcr": "LCR", "survival_margin": "90d survival margin",
            "cet1_hit_irrbb_bp": "IRRBB CET1 hit (bp)", "cet1_ex_aoci_pct": "CET1 ex AOCI %",
            "cet1_incl_aoci_pct": "CET1 incl AOCI %", "reserves_end": "reserves at quarter end"}
    B = []
    for w, d in logs.items():
        for m in ["M0", MAIN]:
            g = d[d["strategy"] == m]
            B.append({"window": w, "strategy": "USB actual (M0)" if m == "M0" else f"model ({MAIN})",
                      **{v: g[k].mean() for k, v in cols.items()},
                      "min reserves at quarter end": g["reserves_end"].min()})
    B = pd.DataFrame(B)
    B.to_csv(RES / "compare_usb_sheet.csv", index=False)
    print("\nB. average balance sheet ($bn unless stated)\n",
          B.set_index(["window", "strategy"]).T.round(2).to_string())

    # C. P&L attribution ----------------------------------------------------------------------
    parts = {"carry (coupons/interest)": "flow_coupons_interest", "funding cost": "flow_funding_cost",
             "contingent fee": "flow_fee", "trading cost": "flow_trading_cost",
             "swap net interest": "flow_swap_interest"}
    C = []
    for w, d in logs.items():
        for m in ["M0", MAIN]:
            g = d[d["strategy"] == m]
            r = {"window": w, "strategy": m, **{k: g[v].sum() for k, v in parts.items()}}
            r["liquidity execution cost"] = -g["exec_cost"].sum()
            r["market value change (incl. swap margin)"] = (g["pnl"].sum() - sum(r[k] for k in parts)
                                                           - r["liquidity execution cost"])
            r["total pool P&L"] = g["pnl"].sum()
            C.append(r)
    C = pd.DataFrame(C)
    C.to_csv(RES / "compare_usb_attrib.csv", index=False)
    print("\nC. cumulative P&L attribution ($bn, pre-tax)\n",
          C.set_index(["window", "strategy"]).T.round(2).to_string())

    # figure --------------------------------------------------------------------------------------
    full = pd.concat([logs[w] for w in WINDOWS]).sort_values("qtr")
    fig, ax = plt.subplots(2, 3, figsize=(17, 8))
    for m, col, lab in [("M0", "#444444", "USB actual (M0)"), (MAIN, "#d62728", f"model ({MAIN})")]:
        g = full[full["strategy"] == m]
        ax[0, 0].plot(g["qtr"], g["x_res"] + g["x_bill"], color=col, label=lab)
        ax[0, 1].plot(g["qtr"], g["x_mbs"] + g["x_n2y"] + g["x_n5y"], color=col)
        ax[0, 2].plot(g["qtr"], g["cet1_hit_irrbb_bp"], color=col)
        ax[1, 0].plot(g["qtr"], g["lcr"], color=col)
        ax[1, 1].plot(g["qtr"], g["pnl"].cumsum(), color=col)
        ax[1, 2].plot(g["qtr"], g["cet1_incl_aoci_pct"], color=col)
    ttl = ["Cash + bills, $bn", "Fixed-rate securities (2y, 5y, MBS), $bn", "CET1 hit, worst IRRBB shock, bp",
           "LCR", "Cumulative pool P&L, $bn", "CET1 incl. AOCI, %"]
    for a, t in zip(ax.flat, ttl):
        a.set_title(t, fontsize=10)
        a.set_xticks(a.get_xticks()[::4])
        a.tick_params(axis="x", rotation=60, labelsize=7)
        for x0 in ["2022Q3", "2025Q4"]:
            a.axvline(x0, color="grey", lw=0.6, ls=":")
    ax[1, 0].axhline(1, color="red", lw=0.8, ls="--")
    ax[0, 0].legend(fontsize=8)
    fig.suptitle("USB actual vs model: strict OOS 2015Q1-2022Q2 | dev 2022Q3-2025Q3 | holdout", fontsize=11)
    fig.tight_layout()
    fig.savefig(RES / "fig_compare_usb.png", dpi=150)
    print("saved fig_compare_usb.png")


if __name__ == "__main__":
    main()
