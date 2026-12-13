"""Does machine learning have decision value? (v8)

Forecast accuracy is not decision value. This script holds C1/C2 fixed and swaps only the
forecast inputs, then compares the decisions and their realised outcomes.

Forecast ladders (single-period C2, the base of every robustness check):
  F1 centre  : RW (no change) | FWD (forward curve) | VAR (main, real-time shrunk) | XGB
  F2 tail    : U1 (USB's own history, empirical 5% quantile) | LIN (peer linear QR) | XGB (main)

Settings (the forecast can only matter if the constraint it feeds binds):
  base       : main parameters. The LCR binds; the F2 survival constraint rarely does.
  scarce     : lendable loans 10%, survival floor 5% of deposits (collateral is scarce).
  no_lcr     : LCR removed (lcr_min = 0), so the F2 stress is the binding liquidity rule.

Outputs: results/ml_value.csv (one row per setting x window x strategy) and
results/ml_value_alloc.csv (average allocation distance from the main strategy, $bn).
"""
from __future__ import annotations

import copy
import io
from contextlib import redirect_stdout

import numpy as np
import pandas as pd

import backtest as bt
from alm import PARAMS

RES = bt.RES
DEFAULT = copy.deepcopy(PARAMS)
MAIN = "VAR-XGB"
LADDER = {  # name: (F1 centre, F1 error model, F2 model, rate link)
    "VAR-XGB": ("VAR", "VAR", "XGB", True),
    "RW-XGB": ("RW", "RW", "XGB", True),
    "FWD-XGB": ("FWD", "RW", "XGB", True),
    "XGB-XGB": ("XGB", "XGB", "XGB", True),
    "VAR-LIN": ("VAR", "VAR", "LIN", True),
    "VAR-U1": ("VAR", "VAR", "U1", True),
}
SETTINGS = {"base": {}, "scarce": {"loan_lendable": 0.1, "c_min_dep": 0.05},
            "no_lcr": {"lcr_min": 0.0}}
WINDOWS = ["oos", "dev", "holdout"]


def usb_own_tail() -> dict:
    """U1: empirical 5% quantile of USB's own past deposit growth (f2_experiment.py, trained
    on targets <= t-1 under the shared clock). It does not respond to the rate scenario."""
    p = pd.concat([pd.read_csv(RES / "f2_usb_predictions_dev.csv"),
                   pd.read_csv(RES / "f2_usb_predictions_holdout.csv")])
    p = p[p["model"] == "U1"]
    return dict(zip(p["target_qtr"], p["q0.05"]))


U1 = usb_own_tail()
_q = bt.DepositGrid.q


def q_patched(self, model, tq, d3m, d10, tau):
    if model == "U1":                 # merger quarter (2023Q2) has no target: use the last forecast
        return float(U1[max(k for k in U1 if k <= tq)])
    return _q(self, model, tq, d3m, d10, tau)


def run(mode: str, over: dict) -> pd.DataFrame:
    PARAMS.clear(); PARAMS.update(copy.deepcopy(DEFAULT))
    for k, v in over.items():
        bt.apply_override(k, float(v))
    bt.STRATS.update(LADDER)
    bt.ORDER = ["M0"] + list(LADDER) + ["M0-H"]
    tag = "_mlv" + "".join(f"_{k}{v}" for k, v in over.items())
    with redirect_stdout(io.StringIO()):
        bt.run(mode, tag)
    return pd.read_csv(bt.out_dir(tag) / f"bt_log_{mode}{tag}.csv")


def main() -> None:
    bt.DepositGrid.q = q_patched
    rows, alloc = [], []
    xs = [f"x_{b}" for b in bt.BUCKETS]
    for sname, over in SETTINGS.items():
        for w in WINDOWS:
            d = run(w, over)
            base = d[d["strategy"] == MAIN].set_index("qtr")
            for m in ["M0", "M0-H"] + list(LADDER):
                g = d[d["strategy"] == m].set_index("qtr")
                hard = g["slack_survival"].fillna(0) if "slack_survival" in g else pd.Series(0.0, index=g.index)
                bind = g["att_survival_bind"].astype(bool).mean() if "att_survival_bind" in g else np.nan
                rows.append({"setting": sname, "window": w, "strategy": m, "quarters": len(g),
                             "cum_pnl_bn": g["pnl"].sum(), "pnl_vol_bn": g["pnl"].std(),
                             "worst_q_bn": g["pnl"].min(), "min_lcr": g["lcr"].min(),
                             "min_survival_bn": g["survival_margin"].min(),
                             "hard_breach_q": int((g["status"] == "HARD_BREACH").sum()),
                             "survival_shortfall_bn": float(hard.sum()),
                             "exec_cost_mn": 1e3 * g["exec_cost"].sum(),
                             "survival_binding_freq": bind,
                             "avg_mbs_bn": g["x_mbs"].mean(), "avg_res_bn": g["x_res"].mean()})
                if m in LADDER:
                    alloc.append({"setting": sname, "window": w, "strategy": m,
                                  "alloc_dist_bn": float((g[xs] - base[xs]).abs().sum(1).mean() / 2)})
            print(f"  {sname} {w} done", flush=True)
    pd.DataFrame(rows).to_csv(RES / "ml_value.csv", index=False)
    pd.DataFrame(alloc).to_csv(RES / "ml_value_alloc.csv", index=False)
    r = pd.DataFrame(rows)
    print(r.pivot_table(index=["setting", "strategy"], columns="window",
                        values=["cum_pnl_bn", "pnl_vol_bn", "min_survival_bn"]).round(2).to_string())
    print(pd.DataFrame(alloc).pivot_table(index=["setting", "strategy"], columns="window",
                                          values="alloc_dist_bn").round(2).to_string())


if __name__ == "__main__":
    main()
