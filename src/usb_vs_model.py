"""How do our models and our strategy differ from what U.S. Bancorp actually does?

Two layers, each compared with the bank's own existing practice:

  1. Forecast layer.
     Rates:    the bank's ALM baseline is the market forward curve (10-K NII sensitivity is run
               off implied forwards). We compare our F1 models (VAR = main, XGB) with FWD and RW.
     Deposits: the bank's existing liquidity assumption is the regulatory LCR deposit run-off
               (30-day, fixed rates per deposit class). We compare it, and USB's own history,
               with our F2 quantile forecast against USB's realised quarterly deposit growth.
  2. Strategy layer. USB's actual securities/cash/borrowing book (M0, run through the same
     ledger) vs the v7 main strategy VAR-XGB-MP-CF: performance, risk, regulatory metrics, behaviour
     (duration, turnover, hedging, funding) and P&L by rate regime.

Inputs are the result files of earlier steps (no model is re-run).
Run:  python src/usb_vs_model.py  ->  results/usb_vs_model_*.csv, results/fig_usb_vs_model.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
sys.path.insert(0, str(ROOT / "src"))
MAIN = "VAR-XGB-MP-CF"   # v7 main: rolling 4-quarter LP, three constraint layers
from periods import BACKTEST, PERIODS as TIMELINE  # noqa: E402
WINDOWS = {k: f"{TIMELINE[k].start}-{TIMELINE[k].end}" for k in BACKTEST}   # src/periods.py
SEC = ["x_bill", "x_n2y", "x_n5y", "x_mbs"]


def fred_qend(code: str) -> pd.Series:
    d = pd.read_csv(RAW / f"fred_{code}.csv")
    d.columns = ["date", "v"]
    d["v"] = pd.to_numeric(d["v"], errors="coerce")
    d = d.dropna()
    d["qtr"] = pd.to_datetime(d["date"]).dt.to_period("Q").astype(str)
    return d.groupby("qtr")["v"].last()


# ---------------------------------------------------------------- 1. forecast layer
def forecast_layer() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for w in ["dev", "holdout"]:
        s = pd.read_csv(RES / f"f1_summary_{w}.csv")
        s = s[s["h_months"] == 3].set_index("model")
        for m, role in [("FWD", "bank baseline (market forwards)"), ("RW", "no-change benchmark"),
                        ("VAR", "our F1 (main)"), ("XGB", "our F1 (ML)")]:
            rows.append({"window": "dev 2010-2025" if w == "dev" else "holdout 2026", "model": m, "role": role,
                         "rmse_avg_bp": s.loc[m, "rmse_avg"], "rmse_3m_bp": s.loc[m, "rmse_3m"],
                         "rmse_10y_bp": s.loc[m, "rmse_120m"],
                         "dm_t_vs_RW": s.loc[m, "dm_t_vs_RW"]})
    R = pd.DataFrame(rows)

    # deposits: USB realised quarterly growth vs (a) our F2 5% quantile, (b) USB own history
    # (expanding empirical 5% quantile), (c) the regulatory LCR deposit run-off assumption.
    e = pd.read_csv(RES / "f2c_usb_eval_dev.csv")
    e = e[(e["model"] == "XGB") & (e["rates"] == "realised")].sort_values("target_qtr")
    import backtest                                                    # noqa: E402
    L = backtest.lcr_rows()
    disclosed = L.loc["2022Q3":"2026Q2", "dep_runoff_rate"]
    reg = 100 * disclosed.mean()                                       # % of deposits, 30 days
    panel = pd.read_csv(RES / "f2c_usb_eval_dev.csv")
    hist = (panel[(panel["model"] == "XGB") & (panel["rates"] == "realised")]
            .set_index("target_qtr")["y"])
    hq = [hist.iloc[:i].quantile(0.05) if i >= 8 else np.nan for i in range(len(hist))]
    D = pd.DataFrame({"qtr": e["target_qtr"].values, "realised": e["y"].values,
                      "our_F2_q05": e["q0.05"].values, "usb_history_q05": hq,
                      "regulatory_runoff_30d": -reg})
    worst = D.loc[D["realised"].idxmin()]
    summ = []
    for c, lab in [("our_F2_q05", "our F2 (XGB, conditional) 5% quantile"),
                   ("usb_history_q05", "USB own history, 5% quantile"),
                   ("regulatory_runoff_30d", "regulatory LCR deposit run-off (stress, 30 days)")]:
        g = D.dropna(subset=[c])
        summ.append({"assumption": lab, "quarters": len(g), "avg_level_pct": g[c].mean(),
                     "breach_rate": (g["realised"] < g[c]).mean(),
                     "covers_worst_quarter": bool(worst[c] <= worst["realised"]) if pd.notna(worst[c]) else None,
                     "worst_quarter": worst["qtr"], "worst_realised_pct": worst["realised"]})
    S = pd.DataFrame(summ)
    return R, S


# ---------------------------------------------------------------- 2. strategy layer
def net_dur(g: pd.DataFrame) -> pd.Series:
    """Pool duration after netting pay-fixed swaps (a payer swap = short a 5y note)."""
    import alm                                                         # noqa: E402
    return g["dur_pool"] - alm.PARAMS["dur"][3] * g["swap_notional"] / g["pool"]


def metrics(g: pd.DataFrame, ref: pd.DataFrame | None, d5: pd.Series) -> dict:
    p = g["pnl"].values
    cum = np.cumsum(p)
    dd = (cum - np.maximum.accumulate(np.r_[0, cum])[1:]).min()
    sec = g[SEC]
    turn = (sec.diff().abs().sum(axis=1).iloc[1:].sum() / g["pool"].mean()) / (len(g) / 4)
    r = {"quarters": len(g), "cum_pnl": p.sum(), "cum_nii": g["nii"].sum(), "pnl_vol": p.std(ddof=1),
         "mean_over_vol": p.mean() / p.std(ddof=1), "worst_q": p.min(), "max_drawdown": dd,
         "avg_lcr": g["lcr"].mean(), "min_lcr": g["lcr"].min(),
         "max_cet1_hit_bp": g["cet1_hit_irrbb_bp"].max(), "min_cet1_incl_aoci": g["cet1_incl_aoci_pct"].min(),
         "avg_duration": g["dur_pool"].mean(), "avg_duration_net_of_swaps": net_dur(g).mean(),
         "duration_range_net": net_dur(g).max() - net_dur(g).min(),
         "turnover_per_yr": turn, "avg_cash_bills": (g["x_res"] + g["x_bill"]).mean(),
         "avg_mbs": g["x_mbs"].mean(), "avg_borrow": g["borrow"].mean(), "avg_swaps": g["swap_notional"].mean(),
         "min_reserves_end": g["reserves_end"].min(), "exec_cost_mn": 1e3 * g["exec_cost"].sum(),
         "min_cash_node_d1": g["cash_node_d1"].min(), "min_cash_node_d7": g["cash_node_d7"].min(),
         "min_cash_node_d30": g["cash_node_d30"].min(), "min_cet1_post_shock": g["cet1_post_shock_pct"].min()}
    nxt = [str(pd.Period(q, "Q") + 1) for q in g["qtr"]]
    move = np.array([d5.get(n, np.nan) - d5.get(q, np.nan) for q, n in zip(g["qtr"], nxt)])
    for lab, mask in [("rising", move > 0.25), ("flat", np.abs(move) <= 0.25), ("falling", move < -0.25)]:
        r[f"pnl_{lab}_rates"] = p[mask].sum()
        r[f"n_{lab}"] = int(mask.sum())
    if ref is not None:
        r["hit_rate_vs_usb"] = (p > ref["pnl"].values).mean()
        r["corr_pnl_with_usb"] = np.corrcoef(p, ref["pnl"].values)[0, 1]
    return r


def strategy_layer() -> pd.DataFrame:
    d5 = fred_qend("DGS5")
    out = []
    for w, span in WINDOWS.items():
        d = pd.read_csv(RES / f"bt_log_{w}.csv")
        m0 = d[d["strategy"] == "M0"].sort_values("qtr").reset_index(drop=True)
        mm = d[d["strategy"] == MAIN].sort_values("qtr").reset_index(drop=True)
        out.append({"window": f"{w} {span}", "strategy": "USB actual (M0)", **metrics(m0, None, d5)})
        out.append({"window": f"{w} {span}", "strategy": f"model ({MAIN})", **metrics(mm, m0, d5)})
        mh = d[d["strategy"] == "M0-H"].sort_values("qtr").reset_index(drop=True)
        if len(mh):                    # USB actual + its disclosed pay-fixed hedges (10-K)
            out.append({"window": f"{w} {span}", "strategy": "USB actual + hedges (M0-H)",
                        **metrics(mh, m0, d5)})
    return pd.DataFrame(out)


def figure() -> None:
    full = pd.concat([pd.read_csv(RES / f"bt_log_{w}.csv") for w in WINDOWS]).sort_values("qtr")
    m0, mh, mm = (full[full["strategy"] == s].set_index("qtr") for s in ["M0", "M0-H", MAIN])
    fig, ax = plt.subplots(2, 2, figsize=(15, 8))
    cols = {"x_res": "reserves", "x_bill": "T-bills", "x_n2y": "2y", "x_n5y": "5y", "x_mbs": "MBS"}
    colors = ["#9ecae1", "#4292c6", "#fdae6b", "#e6550d", "#756bb1"]
    for a, g, t in [(ax[0, 0], m0, "USB actual: pool composition, $bn"),
                    (ax[0, 1], mm, f"Model ({MAIN}): pool composition, $bn")]:
        a.stackplot(range(len(g)), *[g[c] for c in cols], labels=list(cols.values()), colors=colors)
        if g is mm:
            a.plot(range(len(g)), g["swap_notional"], color="k", lw=1.2, ls="--", label="pay-fixed swaps")
        a.set_title(t, fontsize=10)
    ax[0, 0].plot(range(len(mh)), mh["swap_notional"], color="k", lw=1.2, ls="--",
                  label="disclosed pay-fixed FV hedges (10-K/10-Q, U.S. Bancorp)")
    ax[0, 0].legend(fontsize=7, loc="upper left", ncol=2)
    ax[0, 1].legend(fontsize=7, loc="upper left", ncol=3)
    ax[1, 0].plot(range(len(m0)), net_dur(m0), color="#444444", label="USB actual")
    ax[1, 0].plot(range(len(mh)), net_dur(mh), color="#444444", ls="--",
                  label="USB with disclosed hedges (M0-H), net of swaps")
    ax[1, 0].plot(range(len(mm)), mm["dur_pool"], color="#d62728", ls=":", label=f"model, gross of swaps")
    ax[1, 0].plot(range(len(mm)), net_dur(mm), color="#d62728", label=f"model ({MAIN}), net of swaps")
    ax[1, 0].set_title("Pool duration, years", fontsize=10)
    ax[1, 0].legend(fontsize=8)
    diff = (mm["pnl"] - m0["pnl"]).cumsum()
    ax[1, 1].bar(range(len(mm)), mm["pnl"] - m0["pnl"], color=np.where(mm["pnl"] >= m0["pnl"], "#2ca02c", "#d62728"))
    ax[1, 1].plot(range(len(mm)), diff, color="k", lw=1.2, label="cumulative, vs USB's reported book (M0)")
    ax[1, 1].plot(range(len(mm)), (mm["pnl"] - mh["pnl"]).cumsum(), color="k", lw=1.2, ls="--",
                  label="cumulative, vs USB with disclosed hedges (M0-H)")
    ax[1, 1].axhline(0, color="grey", lw=0.6)
    ax[1, 1].set_title("Model minus USB: quarterly pool P&L (bars) and cumulative, $bn", fontsize=10)
    ax[1, 1].legend(fontsize=8)
    q = list(mm.index)
    for a in ax.flat:
        a.set_xticks(range(0, len(q), 4))
        a.set_xticklabels(q[::4], rotation=60, fontsize=7)
        for x0 in ["2022Q3", "2025Q4"]:
            if x0 in q:
                a.axvline(q.index(x0) - 0.5, color="grey", lw=0.6, ls=":")
    fig.suptitle("USB actual vs model, 2015Q1-2026Q2 (Test A 2015-22 | Validation | Test B)", fontsize=11)
    fig.tight_layout()
    fig.savefig(RES / "fig_usb_vs_model.png", dpi=150)


def main() -> None:
    R, S = forecast_layer()
    R.to_csv(RES / "usb_vs_model_rates.csv", index=False)
    S.to_csv(RES / "usb_vs_model_deposits.csv", index=False)
    T = strategy_layer()
    T.to_csv(RES / "usb_vs_model_strategy.csv", index=False)
    figure()
    pd.set_option("display.width", 200)
    print("1a. rate forecasts, 3-month horizon (bp)\n", R.round(2).to_string(index=False))
    print("\n1b. deposit assumptions vs USB realised quarterly growth (%)\n", S.round(3).to_string(index=False))
    print("\n2. strategy\n", T.set_index(["window", "strategy"]).T.round(2).to_string())
    print("saved fig_usb_vs_model.png")


if __name__ == "__main__":
    main()
