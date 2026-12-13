"""2026 energy shock: a case study on the frozen model (v8).

Brent rose from about $63 (Dec 2025) to $117 (Apr 2026), eased, and spiked again to $124 in
Oct 2026. Inflation rose and the 2y yield rose about 130bp. This script reads what the frozen
system did, with no refitting:

  1. Test B (holdout) decisions 2025Q4, 2026Q1, 2026Q2, realised over 2026Q1-Q3:
     quarterly P&L, NII, market-value change, LCR and survival margin, for the model (main,
     VAR-XGB-MP-CF), USB's actual book (M0) and USB with its disclosed swaps (M0-H).
  2. F2's conditional 5% deposit quantile for target 2026Q4 under the rate moves of the shock:
     the stress grows with the rate shock, which a USB-only history cannot do.
  3. Forward test (decision 2026Q3, outcome quarter 2026Q4): a PROVISIONAL, price-only mark of
     each book with the yield changes from 30 Sep 2026 to the last market date available.
     Not the pre-registered outcome, which needs USB's 2026Q4 filing (about end of January 2027).
     Swap carry and NII are excluded.

Outputs: results/energy_case_quarters.csv, results/energy_case_f2.csv,
results/energy_case_forward_mark.csv, results/fig_energy_case.png
"""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import backtest as bt
from alm import price_loss, swap_value

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
MAIN = "VAR-XGB-MP-CF"
NAMES = {MAIN: "Model", "M0": "USB actual", "M0-H": "USB + its swaps"}
COL = {MAIN: "#008F7A", "M0": "#6B5BD2", "M0-H": "#B8740F"}


def fred_m(sid: str) -> pd.Series:
    d = pd.read_csv(RAW / f"fred_{sid}.csv")
    d.columns = ["date", "v"]
    s = pd.Series(pd.to_numeric(d["v"], errors="coerce").values, index=pd.to_datetime(d["date"]))
    return s.dropna()


def quarters() -> pd.DataFrame:
    log = pd.read_csv(RES / "bt_log_holdout.csv")
    mk = bt.market()
    rows = []
    for _, r in log[log["strategy"].isin(NAMES)].iterrows():
        t = r["qtr"]; t1 = bt.qnext(t)
        rows.append({"decision_qtr": t, "outcome_qtr": t1, "strategy": NAMES[r["strategy"]],
                     "pnl_bn": r["pnl"], "nii_bn": r["nii"], "mv_change_bn": r["d_aoci"],
                     "lcr": r["lcr"], "survival_margin_bn": r["survival_margin"],
                     "mbs_bn": r["x_mbs"], "swap_bn": r["swap_notional"],
                     "d2y_bp": 1e4 * (mk.loc[t1, "y2"] - mk.loc[t, "y2"]),
                     "d5y_bp": 1e4 * (mk.loc[t1, "y5"] - mk.loc[t, "y5"]),
                     "dmbs_bp": 1e4 * (mk.loc[t1, "ymbs"] - mk.loc[t, "ymbs"])})
    return pd.DataFrame(rows)


def f2_response() -> pd.DataFrame:
    grid = bt.DepositGrid("forward")
    u1 = pd.read_csv(RES / "f2_usb_predictions_holdout.csv")
    u1 = float(u1[(u1["model"] == "U1")].sort_values("target_qtr")["q0.05"].iloc[-1])
    cases = [("No rate change", 0.0, 0.0), ("Realised 2026Q1-Q3 (+0.5 / +0.85pp)", 0.5, 0.85),
             ("Energy stress: Fed hikes 100bp, 10y +75bp", 1.0, 0.75),
             ("Severe: Fed hikes 200bp, 10y +150bp", 2.0, 1.5)]
    rows = []
    for name, d3, d10 in cases:
        rows.append({"case": name, "d3m_pp": d3, "d10_pp": d10,
                     "F2_XGB_q05_pct": grid.q("XGB", "2026Q4", d3, d10, 0.05),
                     "F2_LIN_q05_pct": grid.q("LIN", "2026Q4", d3, d10, 0.05),
                     "USB_own_history_q05_pct": u1})
    return pd.DataFrame(rows)


def forward_mark() -> pd.DataFrame:
    mk = bt.market()
    f = pd.read_csv(RES / "bt_log_forward.csv")
    dy = np.array([0.0, *(mk.loc["2026Q4", ["y3m", "y2", "y5", "ymbs"]].values
                         - mk.loc["2026Q3", ["y3m", "y2", "y5", "ymbs"]].values)], float)
    last = fred_m("DGS2").index.max().date()
    rows = []
    for m, nm in NAMES.items():
        r = f[f["strategy"] == m].iloc[0]
        x = r[[f"x_{b}" for b in bt.BUCKETS]].values.astype(float)
        sec = -float(price_loss(dy)[0] @ x)
        sw = swap_value(dy) * r["swap_notional"]
        rows.append({"strategy": nm, "as_of": str(last), "securities_mv_bn": sec, "swap_mv_bn": sw,
                     "total_mv_bn": sec + sw, "d3m_bp": 1e4 * dy[1], "d2y_bp": 1e4 * dy[2],
                     "d5y_bp": 1e4 * dy[3], "dmbs_bp": 1e4 * dy[4]})
    return pd.DataFrame(rows)


def figure(q: pd.DataFrame) -> None:
    brent, y2, y10 = fred_m("DCOILBRENTEU"), fred_m("DGS2"), fred_m("DGS10")
    lo = pd.Timestamp("2025-07-01")
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6), gridspec_kw={"width_ratios": [1, 1, 1.15]})
    for a in ax:
        a.set_axisbelow(True)
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", color="#DDE5E4", lw=0.8)
        a.tick_params(colors="#5B6B70", labelsize=10)
    b = brent[brent.index >= lo].resample("W").mean()
    ax[0].plot(b.index, b.values, color="#1B2A2F", lw=2)
    ax[0].set_title("Brent crude, $ per barrel (weekly)", loc="left", fontsize=12, color="#1B2A2F")
    for a2, s, c, nm in [(ax[1], y2, "#008F7A", "2-year"), (ax[1], y10, "#6B5BD2", "10-year")]:
        w = s[s.index >= lo].resample("W").mean()
        a2.plot(w.index, w.values, color=c, lw=2)
        a2.annotate(nm, (w.index[-1], w.values[-1]), xytext=(4, 0), textcoords="offset points",
                    color="#1B2A2F", fontsize=10, va="center")
    ax[1].set_title("Treasury yields, % (weekly)", loc="left", fontsize=12, color="#1B2A2F")
    for a in ax[:2]:
        a.axvspan(pd.Timestamp("2026-01-01"), pd.Timestamp("2026-09-30"), color="#EEF4F3", zorder=0)
        a.axvspan(pd.Timestamp("2026-10-01"), pd.Timestamp("2026-12-31"), color="#F6EFE3", zorder=0)
        a.xaxis.set_major_locator(plt.matplotlib.dates.MonthLocator(bymonth=[1, 4, 7, 10]))
        a.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%b %y"))
        a.axvline(pd.Timestamp("2025-12-31"), color="#5B6B70", ls="--", lw=1)
    top = ax[0].get_ylim()[1]
    ax[0].text(pd.Timestamp("2026-01-08"), top * 0.995, "Test B outcomes", fontsize=9, color="#5B6B70", va="top")
    ax[0].text(pd.Timestamp("2026-10-05"), ax[0].get_ylim()[0] + 1, "Forward\n(pending)", fontsize=9, color="#5B6B70", va="bottom")
    oq = q["outcome_qtr"].unique()
    xs = np.arange(len(oq)); wd = 0.26
    for i, m in enumerate(NAMES.values()):
        v = q[q["strategy"] == m].set_index("outcome_qtr").loc[oq, "pnl_bn"].values
        k = [kk for kk, nn in NAMES.items() if nn == m][0]
        bars = ax[2].bar(xs + (i - 1) * wd, v, wd - 0.03, color=COL[k], label=m)
        for xx, vv in zip(xs + (i - 1) * wd, v):
            ax[2].text(xx, vv + (0.04 if vv >= 0 else -0.04), f"{vv:+.2f}", ha="center",
                       va="bottom" if vv >= 0 else "top", fontsize=9, color="#1B2A2F")
    ax[2].axhline(0, color="#5B6B70", lw=0.8)
    ax[2].set_xticks(xs, [f"{o}\n2y {d:+.0f}bp" for o, d in
                          zip(oq, q.drop_duplicates("outcome_qtr")["d2y_bp"])])
    ax[2].set_title("Realised quarterly pool P&L, $bn (Test B)", loc="left", fontsize=12, color="#1B2A2F")
    ax[2].legend(frameon=False, fontsize=10, loc="upper left", ncol=3)
    ax[2].set_ylim(-1.6, 2.1)
    fig.tight_layout()
    fig.savefig(RES / "fig_energy_case.png", dpi=200)


def main() -> None:
    q = quarters()
    q.to_csv(RES / "energy_case_quarters.csv", index=False)
    f2 = f2_response(); f2.to_csv(RES / "energy_case_f2.csv", index=False)
    fm = forward_mark(); fm.to_csv(RES / "energy_case_forward_mark.csv", index=False)
    figure(q)
    pd.set_option("display.width", 220)
    print(q.round(2).to_string(index=False)); print(f2.round(2).to_string(index=False))
    print(fm.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
