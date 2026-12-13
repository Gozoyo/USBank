"""v6: multi-period C2 summary and industry-standard risk measures (reads existing results).

Run:  python src/backtest.py dev|oos|holdout  (writes the logs, incl. VAR-XGB-MP)
      python src/v6_experiments.py
Outputs
  results/v6_mp_summary.csv     single- vs multi-period C2 by window, value of planning
  results/v6_risk_measures.csv  industry measures (LCR, NSFR proxy, EVE, NII sensitivity,
                                CET1, post-stress CET1, leverage) for M0 / VAR-XGB / VAR-XGB-MP
  results/v6_mp_plan_forward.csv  the 4-quarter plan behind the recorded 2026Q3 decision
  results/v6_benchmarks.csv     bond dedication (DED) and immunization (IMM) vs the main LP
  results/v6_tail_beyond_q05.csv  how far realised outflows go beyond the F2 5% quantile
                                (a quantile is not an expected shortfall)

Industry measures computed here (definitions in docs/definitions_and_framework_en.md):
  LCR          = HQLA / 30-day net cash outflows (U.S. LCR rule, 12 CFR 249), from the log
  NSFR proxy   = ASF / RSF with simplified U.S. NSFR weights (table NSFR_W below; proxy)
  dEVE / Tier1 = worst pre-tax value loss of the modelled book (securities + swaps) under the six
                 BCBS IRRBB shocks, per $ of CET1 (Tier 1 proxy); supervisory outlier test 15%
  dNII +/-200  = 12-month change in net interest income of the modelled book for an immediate
                 parallel +/-200bp shift, constant balance sheet, repricing shares REPRICE_12M;
                 the deposit leg is identical for every strategy and not included
  CET1 ratio   = CET1 / RWA (regulatory, AOCI excluded: USB is a Category III firm that opted
                 out of AOCI); post-stress CET1 = (CET1 - after-tax worst IRRBB loss) / RWA
  Leverage     = CET1 / total assets (Tier 1 leverage proxy; minimum 4%)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alm import PARAMS, irrbb_scenarios, price_loss, swap_value  # noqa: E402
from backtest import usb_sheet  # noqa: E402

RES = Path(__file__).resolve().parents[1] / "results"
STRATS = ["M0", "VAR-XGB", "VAR-XGB-CF", "VAR-XGB-MP", "VAR-XGB-MP-CF", "DED", "IMM"]
from periods import BACKTEST, PERIODS as TIMELINE  # noqa: E402
WINDOWS = {k: f"{TIMELINE[k].start}-{TIMELINE[k].end}" for k in BACKTEST}   # src/periods.py
B = ["res", "bill", "n2y", "n5y", "mbs"]
# Time-weighted share of each $ that reprices within 12 months (constant balance sheet):
# reserves overnight; bills roll every 3m; 2y/5y constant-maturity ladders roll 1/8 and 1/20 a
# quarter; MBS amortise/prepay ~10% a year. Borrowing reprices; a pay-fixed swap receives float.
REPRICE_12M = np.array([1.0, 0.875, 0.25, 0.10, 0.05])
NSFR_W = {"asf_equity": 1.0, "asf_dep": 0.85, "asf_ol": 0.50, "asf_borrow": 0.0,   # proxy weights
          "rsf": np.array([0.0, 0.0, 0.05, 0.05, 0.15]), "rsf_encumbered": 0.50,
          "rsf_htm": 0.10, "rsf_res_loans": 0.65, "rsf_other_loans": 0.85, "rsf_oa": 1.0}


def measures(d: pd.DataFrame, bs: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, r in d.iterrows():
        b = bs.loc[r["qtr"]]
        x = r[[f"x_{n}" for n in B]].values.astype(float)
        h, bor, enc = r["swap_notional"], r["borrow"], r["encumbered"]
        cet1 = r["cet1_dec_bn"]
        assets = x.sum() + b["htm"] + b["loans"] + b["oa"]
        eve = max(float(price_loss(dy)[0] @ x) - swap_value(dy) * h for dy in irrbb_scenarios())
        res_loans = b["lendable"] / PARAMS["loan_lendable"]
        w = NSFR_W
        asf = w["asf_equity"] * r["equity"] + w["asf_dep"] * b["dep"] + w["asf_ol"] * b["ol"] \
            + w["asf_borrow"] * bor
        rsf = float(w["rsf"] @ x) + (w["rsf_encumbered"] - 0.05) * enc + w["rsf_htm"] * b["htm"] \
            + w["rsf_res_loans"] * res_loans + w["rsf_other_loans"] * (b["loans"] - res_loans) \
            + w["rsf_oa"] * b["oa"]
        gap = float(REPRICE_12M @ x) - bor + h
        rwa = b["rwa"] + PARAMS["rw"][4] * (x[4] - r.get("_mbs_usb", x[4]))
        rows.append({"qtr": r["qtr"], "strategy": r["strategy"], "lcr": r["lcr"],
                     "nsfr_proxy": asf / rsf, "eve_loss_pct_t1": 100 * eve / cet1,
                     "nii_up200_bn": 0.02 * gap, "nii_dn200_bn": -0.02 * gap,
                     "cet1_pct": 100 * cet1 / rwa, "cet1_post_stress_pct": r["cet1_post_shock_pct"],
                     "cet1_hit_bp": r["cet1_hit_irrbb_bp"], "leverage_pct": 100 * cet1 / assets,
                     "survival_margin_pct_dep": 100 * r["survival_margin"] / b["dep"]})
    return pd.DataFrame(rows)


def main() -> None:
    bs = usb_sheet()
    risk, mp = [], []
    for w, label in WINDOWS.items():
        d = pd.read_csv(RES / f"bt_log_{w}.csv")
        d = d[d["strategy"].isin(STRATS)].copy()
        mbs_usb = d[d["strategy"] == "M0"].set_index("qtr")["x_mbs"]
        d["_mbs_usb"] = d["qtr"].map(mbs_usb)
        m = measures(d, bs)
        g = m.groupby("strategy")
        agg = pd.DataFrame({
            "lcr_avg": g["lcr"].mean(), "lcr_min": g["lcr"].min(),
            "nsfr_proxy_min": g["nsfr_proxy"].min(),
            "eve_loss_pct_t1_max": g["eve_loss_pct_t1"].max(),
            "nii_up200_bn_avg": g["nii_up200_bn"].mean(),
            "cet1_pct_min": g["cet1_pct"].min(), "cet1_post_stress_pct_min": g["cet1_post_stress_pct"].min(),
            "cet1_hit_bp_max": g["cet1_hit_bp"].max(), "leverage_pct_min": g["leverage_pct"].min(),
            "survival_margin_pct_dep_min": g["survival_margin_pct_dep"].min()}).reindex(STRATS)
        agg.insert(0, "window", label)
        risk.append(agg.reset_index())
        for s in ["VAR-XGB", "VAR-XGB-MP", "VAR-XGB-CF", "VAR-XGB-MP-CF"]:
            q = d[d["strategy"] == s]
            row = {"window": label, "strategy": s, "cum_pnl_bn": q["pnl"].sum(),
                   "pnl_vol_bn": q["pnl"].std(), "worst_q_bn": q["pnl"].min(),
                   "turnover_bn": float(q[["x_bill", "x_n2y", "x_n5y", "x_mbs"]].diff().abs().sum().sum()),
                   "avg_mbs_bn": q["x_mbs"].mean(), "avg_swap_bn": q["swap_notional"].mean(),
                   "hard_breach_q": int((q["status"] == "HARD_BREACH").sum())}
            if "-MP" in s:
                row.update({"value_of_planning_mn_avg": 1e3 * q["mp_value_bn"].mean(),
                            "value_of_planning_mn_max": 1e3 * q["mp_value_bn"].max(),
                            "plan_pnl_4q_bn_avg": q[[f"plan{t}_pnl" for t in range(4)]].sum(axis=1).mean(),
                            "first_stage_diff_bn_avg": q["mp_dx_bn"].mean()})
            mp.append(row)
    for tag, f in [("H=1", "bt_summary_oos_mp_horizon1.csv"), ("H=8", "bt_summary_dev_mp_horizon8.csv"),
                   ("max_trade=0.10 (dev)", "bt_summary_dev_max_trade0.1.csv"),
                   ("max_trade=0.10 (oos)", "bt_summary_oos_max_trade0.1.csv")]:
        p = RES / "runs" / f
        if p.exists():
            s = pd.read_csv(p).set_index("strategy")
            for a, sp in [("VAR-XGB-MP", "VAR-XGB"), ("VAR-XGB-MP-CF", "VAR-XGB-CF")]:
                mp.append({"window": "sensitivity " + tag, "strategy": a,
                           "cum_pnl_bn": s.loc[a, "cum_pnl_bn"], "pnl_vol_bn": s.loc[a, "pnl_vol_bn"],
                           "worst_q_bn": s.loc[a, "worst_q_pnl_bn"], "sp_cum_pnl_bn": s.loc[sp, "cum_pnl_bn"]})
    bench = []
    for w, label in WINDOWS.items():
        d = pd.read_csv(RES / f"bt_log_{w}.csv")
        for s in ["M0", "VAR-XGB", "VAR-XGB-CF", "VAR-XGB-MP-CF", "DED", "IMM"]:
            q = d[d["strategy"] == s]
            dur_net = (q["dur_pool"] * q["pool"] - PARAMS["dur"][3] * q["swap_notional"]) / q["pool"]
            bench.append({"window": label, "strategy": s, "cum_pnl_bn": q["pnl"].sum(),
                          "cum_nii_bn": q["nii"].sum(), "cum_mv_bn": q["pnl"].sum() - q["nii"].sum(),
                          "pnl_vol_bn": q["pnl"].std(), "worst_q_bn": q["pnl"].min(),
                          "avg_net_dur": dur_net.mean(), "avg_lcr": q["lcr"].mean(),
                          "avg_bills_res_bn": (q["x_res"] + q["x_bill"]).mean(),
                          "avg_borrow_bn": q["borrow"].mean(), "max_cet1_hit_bp": q["cet1_hit_irrbb_bp"].max(),
                          "exec_cost_mn": 1e3 * q["exec_cost"].sum(),
                          **{f"min_cash_node_d{n}_bn": q[f"cash_node_d{n}"].min() for n in (1, 7, 30, 90)}})
    pd.DataFrame(bench).to_csv(RES / "v6_benchmarks.csv", index=False)
    tail = []
    p = pd.read_csv(RES / "f2_panel_predictions_dev.csv")
    p = p[p["tau"] == 0.05]
    for m, g in p.groupby("model"):
        e = g[g["y"] < g["q"]]
        tail.append({"sample": "peer panel 2010-2025", "model": m, "n": len(g), "breach_rate": len(e) / len(g),
                     "mean_q05_at_breach": e["q"].mean(), "mean_outflow_at_breach": e["y"].mean(),
                     "mean_overshoot_pp": (e["q"] - e["y"]).mean(),
                     "median_overshoot_pp": (e["q"] - e["y"]).median()})
    pd.DataFrame(tail).to_csv(RES / "v6_tail_beyond_q05.csv", index=False)
    pd.concat(risk).to_csv(RES / "v6_risk_measures.csv", index=False)
    pd.DataFrame(mp).to_csv(RES / "v6_mp_summary.csv", index=False)
    f = pd.read_csv(RES / "bt_log_forward.csv").set_index("strategy").loc["VAR-XGB-MP-CF"]
    plan = pd.DataFrame([{"stage": t, "quarter": str(pd.Period(f["qtr"], "Q") + t),
                          **{k: f[f"plan{t}_{k}"] for k in ["pnl", "equity", "res", "mbs", "swap", "borrow"]}}
                         for t in range(int(PARAMS.get("mp_horizon", 4)))])
    plan.to_csv(RES / "v6_mp_plan_forward.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(pd.concat(risk).round(3).to_string(index=False))
        print(pd.DataFrame(mp).round(3).to_string(index=False))
        print(plan.round(3).to_string(index=False))
        print(pd.DataFrame(bench).round(3).to_string(index=False))
        print(pd.DataFrame(tail).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
