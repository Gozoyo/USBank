"""Collect every number the deck shows from the result files (no model is re-run).
Run:  python deck/deck_data.py  ->  deck/deck_data.json"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES, RAW = ROOT / "results", ROOT / "data" / "raw"
MAIN = "VAR-XGB-MP-CF"
W = ["oos", "dev", "holdout"]
r2 = lambda v: None if pd.isna(v) else round(float(v), 2)   # noqa: E731
out = {}

# ---- P&L paths
L = pd.concat([pd.read_csv(RES / f"bt_log_{w}.csv").assign(w=w) for w in W]).sort_values("qtr")
P = L.pivot(index="qtr", columns="strategy", values="pnl")
out["qtrs"] = list(P.index)
out["cum"] = {s: [r2(v) for v in P[s].cumsum()] for s in ["M0", "M0-H", MAIN]}
out["qpnl"] = {s: [r2(v) for v in P[s]] for s in ["M0", "M0-H", MAIN]}

# ---- window metrics
T = pd.read_csv(RES / "usb_vs_model_strategy.csv")
T["w"] = T["window"].str.split().str[0]
T["s"] = T["strategy"].map(lambda x: "M0-H" if "M0-H" in x else ("M0" if "M0" in x else MAIN))
cols = ["cum_pnl", "pnl_vol", "worst_q", "max_drawdown", "avg_lcr", "min_lcr", "max_cet1_hit_bp",
        "min_cet1_post_shock", "avg_duration_net_of_swaps", "avg_cash_bills", "avg_mbs", "avg_borrow",
        "avg_swaps", "turnover_per_yr", "pnl_rising_rates", "pnl_flat_rates", "pnl_falling_rates",
        "n_rising", "n_flat", "n_falling", "min_cash_node_d1", "min_cash_node_d7", "min_cash_node_d30"]
out["metrics"] = {w: {s: {c: r2(T[(T.w == w) & (T.s == s)][c].iloc[0]) for c in cols}
                      for s in ["M0", "M0-H", MAIN]} for w in W}

# ---- bootstrap
bs = {}
for w in ["oos", "dev"]:
    b = pd.read_csv(RES / f"bt_bootstrap_{w}.csv")
    b = b[(b.case == "base") & (b.strategy == MAIN)]
    bs[w] = {v: {k: r2(b[b.vs == v][k].iloc[0]) for k in
                 ["cum_diff", "cum_lo90", "cum_hi90", "vol_diff", "vol_lo90", "vol_hi90"]}
             for v in ["M0", "M0-H", "VAR-XGB"]}
out["boot"] = bs

# ---- net duration path (net of swaps)
dur5 = 4.6
for s in ["M0", "M0-H", MAIN]:
    g = L[L.strategy == s].set_index("qtr")
    out.setdefault("netdur", {})[s] = [r2(v) for v in g["dur_pool"] - dur5 * g["swap_notional"] / g["pool"]]
out["swaps"] = {s: [r2(v) for v in L[L.strategy == s].set_index("qtr")["swap_notional"]] for s in ["M0-H", MAIN]}
out["lcr_path"] = {s: [r2(v) for v in L[L.strategy == s].set_index("qtr")["lcr"]] for s in ["M0", MAIN]}

# ---- F1 accuracy (3-month horizon)
f1 = {}
for w in ["dev", "holdout"]:
    s = pd.read_csv(RES / f"f1_summary_{w}.csv")
    s = s[s.h_months == 3].set_index("model")
    f1[w] = {m: r2(s.loc[m, "rmse_avg"]) for m in ["FWD", "RW", "VAR", "XGB"]}
out["f1"] = f1

# ---- F2 calibration and path
D = pd.read_csv(RES / "usb_vs_model_deposits.csv")
out["f2_breach"] = {"F2 (peer-trained, rate-conditional)": r2(100 * D.breach_rate.iloc[0]),
                    "USB own history": r2(100 * D.breach_rate.iloc[1]),
                    "LCR run-off rule": r2(100 * D.breach_rate.iloc[2])}
out["f2_level"] = [r2(v) for v in D.avg_level_pct]
e = pd.read_csv(RES / "f2c_usb_eval_dev.csv")
e = e[(e.model == "XGB") & (e.rates == "realised")].sort_values("target_qtr")
out["f2_path"] = {"qtr": list(e.target_qtr), "realised": [r2(v) for v in e.y], "q05": [r2(v) for v in e["q0.05"]]}
t = pd.read_csv(RES / "v6_tail_beyond_q05.csv")
out["f2_tail"] = t.round(2).to_dict("records")

# ---- C1: AOCI check
a = pd.read_csv(RES / "compare_usb_aoci.csv")
out["aoci"] = {"qtr": list(a.qtr), "model": [r2(v) for v in a.model_d_aoci_aftertax], "actual": [r2(v) for v in a.actual_d_aoci]}
out["aoci_corr"] = {w.split()[0]: r2(g.model_d_aoci_aftertax.corr(g.actual_d_aoci)) for w, g in a.groupby("window")}

# ---- node margins (min, $bn), 2015-22, with and without nodes
nod = {}
for s in ["M0", "VAR-XGB", MAIN]:
    g = L[(L.strategy == s) & (L.w == "oos")]
    nod[s] = [r2(g[f"cash_node_d{n}"].min()) for n in (1, 7, 30, 90)]
out["nodes_oos"] = nod

# ---- sensitivity of the main strategy
sens = [("Base case", None)]
base = {w: P.loc[L[L.w == w].qtr.unique(), MAIN].sum() for w in W}
rows = []
for lab, tag in [("LCR minimum 110%", "lcr_min1.1"), ("LCR minimum 120%", "lcr_min1.2")]:
    for w in W:
        f = RES / "runs" / f"bt_log_{w}_{tag}.csv"
        g = pd.read_csv(f); rows.append({"case": lab, "w": w, "cum": r2(g[g.strategy == MAIN].pnl.sum())})
mp = pd.read_csv(RES / "v6_mp_summary.csv")
for lab, key, w in [("Planning horizon 1 quarter", "sensitivity H=1", "oos"), ("Planning horizon 8 quarters", "sensitivity H=8", "dev")]:
    rows.append({"case": lab, "w": w, "cum": r2(mp[(mp.window == key) & (mp.strategy == MAIN)].cum_pnl_bn.iloc[0])})
out["sens"] = {"base": {w: r2(v) for w, v in base.items()}, "rows": rows}
rb = pd.read_csv(RES / "v5_robustness.csv")
rb = rb[rb.window == "oos"][["check", "main_cum_pnl", "vol_vs_M0"]]
out["v5_rob_oos"] = [{"check": c, "cum": r2(p), "vol_vs_M0": r2(v)} for c, p, v in rb.values]

# ---- forward plan
fp = pd.read_csv(RES / "v6_mp_plan_forward.csv")
out["plan"] = fp[["quarter", "pnl", "res", "mbs", "swap", "borrow"]].round(1).to_dict("records")
fw = pd.read_csv(RES / "bt_log_forward.csv").set_index("strategy")
out["forward"] = {s: {c: r2(fw.loc[s, c]) for c in ["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs", "borrow", "swap_notional", "lcr"]}
                  for s in ["M0", MAIN]}

# ---- data coverage (years)
cov = []
for lab, f, col in [("Treasury curve (FRED, daily)", "fred_DGS10.csv", None), ("Fed funds, CPI, VIX (FRED)", "fred_VIXCLS.csv", None),
                    ("30y mortgage rate (FRED, weekly)", "fred_MORTGAGE30US.csv", None)]:
    d = pd.read_csv(RAW / f); cov.append({"name": lab, "start": int(str(d.iloc[0, 0])[:4]), "end": 2026})
cov += [{"name": "Call Reports, 318 banks (FDIC)", "start": 2005, "end": 2026},
        {"name": "USB extra fields (FDIC)", "start": 2005, "end": 2026},
        {"name": "USB LCR disclosures", "start": 2022, "end": 2026}]
out["coverage"] = cov
out["lcr_proxy_vs_disc"] = None

# ---- v8: why VAR, ML decision value, energy case, F2 own-history vs peers, dedication / immunization
lam = {}
for w in W:
    g = pd.read_csv(RES / f"bt_log_{w}.csv"); g = g[g["strategy"] == "VAR-XGB"]
    lam[w] = {c: r2(g[f"lam_{c}"].mean()) for c in "LSC"}
out["lam"] = lam
mv = pd.read_csv(RES / "ml_value.csv")
out["mlv"] = {f"{r.setting}|{r.window}|{r.strategy}": {"pnl": r2(r.cum_pnl_bn), "vol": r2(r.pnl_vol_bn),
              "surv": r2(r.min_survival_bn), "hard": int(r.hard_breach_q)} for r in mv.itertuples()}
ma = pd.read_csv(RES / "ml_value_alloc.csv")
out["mla"] = {f"{r.setting}|{r.window}|{r.strategy}": r2(r.alloc_dist_bn) for r in ma.itertuples()}
eq = pd.read_csv(RES / "energy_case_quarters.csv")
out["energy_q"] = eq.round(4).to_dict("records")
out["energy_f2"] = pd.read_csv(RES / "energy_case_f2.csv").round(2).to_dict("records")
out["energy_fwd"] = pd.read_csv(RES / "energy_case_forward_mark.csv").round(2).to_dict("records")
u = pd.read_csv(RES / "f2_usb_2023.csv")
out["f2_own"] = {f"{r.target_qtr}|{r.model}": {"y": r2(r.y), "q05": r2(r["q0.05"])} for _, r in u.iterrows()}
bs = {w: pd.read_csv(RES / f"bt_summary_{w}.csv").set_index("strategy") for w in W}
out["dedimm"] = {w: {m: {"pnl": r2(bs[w].loc[m, "cum_pnl_bn"]), "vol": r2(bs[w].loc[m, "pnl_vol_bn"]),
                         "surv": r2(bs[w].loc[m, "min_survival_margin_bn"]), "lcr": r2(bs[w].loc[m, "min_lcr"]),
                         "cet1": r2(bs[w].loc[m, "max_cet1_hit_bp"]), "exec_q": int(bs[w].loc[m, "exec_q"]),
                         "exec_mn": r2(bs[w].loc[m, "exec_cost_mn"]), "raised": r2(bs[w].loc[m, "exec_raised_bn"])}
                     for m in ["DED", "IMM", MAIN, "M0", "M0-H"]} for w in W}
(ROOT / "deck" / "deck_data.json").write_text(json.dumps(out, indent=1, default=float))
print("ok", len(out["qtrs"]), "quarters")
