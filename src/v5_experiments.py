"""v5 experiments: constraint attribution, when F2 matters, robustness of the conclusions.

  1. Main runs (v5 defaults) for dev / holdout / oos; constraint attribution table:
     binding frequency, median slack, mean shadow price when binding, per LP strategy.
  2. F2 relevance grid (dev and oos): collateral capacity (lendable share of residential loans)
     x survival buffer C_min. For each cell: how often the survival constraint binds, and how
     much the decisions / outcomes of the main strategy differ from (a) the same system with
     deposit stress that ignores the rate scenario (VAR-XGB-0) and (b) the linear F2 (VAR-LIN).
     Plausible region for USB is marked; no crisis is manufactured to make F2 look useful.
  3. Robustness grid: one change at a time; reports the main conclusions for each.

Run:  python src/v5_experiments.py   -> results/v5_*.csv, fig_v5_*.png
"""
from __future__ import annotations

import copy
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest as bt  # noqa: E402
from alm import PARAMS  # noqa: E402

RES = Path(__file__).resolve().parents[1] / "results"
DEFAULT = copy.deepcopy(PARAMS)
MAIN = "VAR-XGB"
LP = ["M1", "VAR-XGB", "XGB-XGB", "VAR-LIN", "FWD-XGB"]
CONS = ["lcr", "survival", "cet1", "collateral", "turnover", "hedge", "cash_floor"]


def run(mode: str, **over) -> pd.DataFrame:
    PARAMS.clear(); PARAMS.update(copy.deepcopy(DEFAULT))
    tag = "".join(f"_{k}{v}" for k, v in over.items())
    for k, v in over.items():
        bt.apply_override(k, float(v))
    with redirect_stdout(io.StringIO()):
        bt.run(mode, tag)
    return pd.read_csv(bt.out_dir(tag) / f"bt_log_{mode}{tag}.csv")


def summary(d: pd.DataFrame) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(d.to_csv(index=False))) if False else d


def attribution(logs: dict) -> pd.DataFrame:
    rows = []
    for w, d in logs.items():
        for m in LP:
            g = d[(d["strategy"] == m) & (d["status"] != "held")]
            if g.empty:
                continue
            for c in CONS:
                b = g[f"att_{c}_bind"].astype(bool)
                rows.append({"window": w, "strategy": m, "constraint": c, "quarters": len(g),
                             "binding_freq": b.mean(), "median_slack": g[f"att_{c}_slack"].median(),
                             "mean_shadow_when_binding": g.loc[b, f"att_{c}_shadow"].mean() if b.any() else 0.0})
    return pd.DataFrame(rows)


def outcome(d: pd.DataFrame, m: str) -> dict:
    g = d[d["strategy"] == m]
    return {"cum_pnl": g["pnl"].sum(), "vol": g["pnl"].std(), "worst_q": g["pnl"].min(),
            "min_surv": g["survival_margin"].min(), "min_lcr": g["lcr"].min(),
            "hard_q": int((g["status"] == "HARD_BREACH").sum()),
            "exec_unresolved": g["exec_shortfall"].sum(), "exec_cost_mn": 1e3 * g["exec_cost"].sum()}


def f2_grid() -> pd.DataFrame:
    rows = []
    for mode in ["dev", "oos"]:
        for lend in [0.1, 0.2, 0.3, 0.45, 0.6]:
            for cmin in [0.01, 0.03, 0.05]:
                d = run(mode, loan_lendable=lend, c_min_dep=cmin)
                g = d[d["strategy"] == MAIN].set_index("qtr")
                r = {"window": mode, "lendable": lend, "c_min": cmin,
                     "survival_binding_freq": g["att_survival_bind"].astype(bool).mean(),
                     "survival_shadow_mean": g["att_survival_shadow"].mean()}
                xs = [f"x_{b}" for b in bt.BUCKETS]
                for alt in ["VAR-XGB-0", "VAR-LIN"]:
                    a = d[d["strategy"] == alt].set_index("qtr")
                    r[f"alloc_diff_vs_{alt}"] = (g[xs] - a[xs]).abs().sum(1).mean() / 2
                    r[f"pnl_diff_vs_{alt}"] = g["pnl"].sum() - a["pnl"].sum()
                    r[f"min_surv_diff_vs_{alt}"] = g["survival_margin"].min() - a["survival_margin"].min()
                    r[f"hard_q_{alt}"] = int((a["status"] == "HARD_BREACH").sum())
                r["hard_q_main"] = int((g["status"] == "HARD_BREACH").sum())
                o = outcome(d, MAIN); o0 = outcome(d, "M0")
                r["main_minus_M0_pnl"] = o["cum_pnl"] - o0["cum_pnl"]
                rows.append(r)
                print(f"  grid {mode} lend {lend} cmin {cmin}: surv bind {r['survival_binding_freq']:.2f}", flush=True)
    return pd.DataFrame(rows)


ROBUST = [
    ("v5 main", {}),
    ("v4 ledger (no execution, no shrinkage)", {"exec_on": 0, "shrink": 1}),
    ("no shrinkage (lambda = 1)", {"shrink": 1}),
    ("lambda = 0.5", {"shrink": 0.5}),
    ("lambda = 0 (no-change forecast)", {"shrink": 0}),
    ("collateral: lendable 0.3", {"loan_lendable": 0.3}),
    ("trading cost x3", {"tc_mult": 3}),
    ("forced-sale discount = full fire-sale haircut", {"exec_sale_cost": 1}),
    ("repo shut in execution + full fire-sale discount", {"exec_repo_avail": 0, "exec_sale_cost": 1}),
    ("MBS spread shock 0", {"mbs_spread_shock": 0}),
    ("MBS spread shock 100bp", {"mbs_spread_shock": 0.01}),
    ("MBS duration & convexity x1.25", {"mbs_dur_mult": 1.25}),
    ("MBS yield spread -100bp (lower carry)", {"mbs_spread": -0.01}),
    ("no swaps", {"swap_max_share": 0}),
    ("LCR disclosure lag 2 quarters", {"lcr_lag": 2}),
    ("LCR proxy x0.8 (pre-2022Q3)", {"lcr_proxy_mult": 0.8}),
    ("LCR proxy x1.2 (pre-2022Q3)", {"lcr_proxy_mult": 1.2}),
    ("LCR proxy = 2022-25 average", {"lcr_proxy_avg": 1}),
    ("operating cash floor 3.6% of deposits", {"res_floor_dep": 0.036}),
]


def robustness() -> pd.DataFrame:
    rows = []
    for name, over in ROBUST:
        for mode in ["dev", "holdout", "oos"]:
            d = run(mode, **over)
            o, o0 = outcome(d, MAIN), outcome(d, "M0")
            rows.append({"check": name, "window": mode, **{f"main_{k}": v for k, v in o.items()},
                         "M0_cum_pnl": o0["cum_pnl"], "M0_vol": o0["vol"],
                         "pnl_vs_M0": o["cum_pnl"] - o0["cum_pnl"], "vol_vs_M0": o["vol"] - o0["vol"]})
        print(f"  robustness: {name}", flush=True)
    return pd.DataFrame(rows)


def main() -> None:
    logs = {m: run(m) for m in ["dev", "holdout", "oos"]}
    A = attribution(logs)
    A.to_csv(RES / "v5_attribution.csv", index=False)
    print(A[A["strategy"] == MAIN].pivot_table(index="constraint", columns="window",
                                                values=["binding_freq", "mean_shadow_when_binding"]).round(2))
    G = f2_grid()
    G.to_csv(RES / "v5_f2_grid.csv", index=False)
    R = robustness()
    R.to_csv(RES / "v5_robustness.csv", index=False)
    print(R.pivot_table(index="check", columns="window", values="pnl_vs_M0", sort=False).round(2))
    figures(A, G)


def figures(A: pd.DataFrame, G: pd.DataFrame) -> None:
    fig, ax = plt.subplots(1, 3, figsize=(17, 4.5))
    a = A[A["strategy"] == MAIN].pivot(index="constraint", columns="window", values="binding_freq")
    a = a.reindex(CONS)[["oos", "dev", "holdout"]]
    a.plot.barh(ax=ax[0], color=["#3182bd", "#d62728", "#fd8d3c"])
    ax[0].set_xlabel("share of quarters the constraint binds")
    ax[0].set_title(f"Constraint binding frequency ({MAIN})", fontsize=10)
    for k, (mode, ttl) in enumerate([("dev", "dev 2022Q3-2025Q3"), ("oos", "2015Q1-2022Q2")]):
        g = G[G["window"] == mode].pivot(index="c_min", columns="lendable", values="survival_binding_freq")
        im = ax[k + 1].imshow(g.values, cmap="Reds", vmin=0, vmax=1, aspect="auto", origin="lower")
        ax[k + 1].set_xticks(range(g.shape[1]), [f"{v:.2f}" for v in g.columns])
        ax[k + 1].set_yticks(range(g.shape[0]), [f"{v:.0%}" for v in g.index])
        ax[k + 1].set_xlabel("lendable share of residential loans (collateral capacity)")
        ax[k + 1].set_ylabel("survival buffer C_min (% deposits)")
        d0 = G[G["window"] == mode].pivot(index="c_min", columns="lendable", values="alloc_diff_vs_VAR-XGB-0")
        for i in range(g.shape[0]):
            for j in range(g.shape[1]):
                ax[k + 1].text(j, i, f"{g.values[i, j]:.2f}\n{d0.values[i, j]:.1f}bn", ha="center",
                               va="center", fontsize=7)
        ax[k + 1].set_title(f"Survival binds (share) / allocation change from F1->F2 link\n{ttl}",
                            fontsize=9)
        ax[k + 1].add_patch(plt.Rectangle((2.5, -0.5), 2, 1, fill=False, ec="black", lw=1.5))
    fig.colorbar(im, ax=ax[2], fraction=0.04)
    fig.tight_layout()
    fig.savefig(RES / "fig_v5_attribution.png", dpi=150)


if __name__ == "__main__":
    main()
