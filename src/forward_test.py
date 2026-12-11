"""Forward test (v5): record the system's decision for 2026Q3 BEFORE its outcome (2026Q4 Call
Report, published ~end of January 2027) exists. Uses the models frozen for the 2026 holdout
(F1 fitted on data <= 2025-12; F2 fitted on targets <= 2025Q3) -- nothing is re-estimated.

Run:  python src/forward_test.py   -> results/f1_forecasts_forward.csv, f2c_usb_grid_forward.csv,
                                      bt_log_forward.csv (decisions; outcome = pending)
Evaluate later (after the data update):  python src/collect_data.py ; then re-run this decision
through the ledger with  python src/backtest.py forward  (realises automatically once 2026Q4
is in the data) -- see docs/forward_test_preregistration.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f1_rates as F1  # noqa: E402
import f2_conditional as F2  # noqa: E402

RES = Path(__file__).resolve().parents[1] / "results"
ORIGIN, H = pd.Period("2026-09", "M"), 3


def f1_forward() -> None:
    y = F1.load_curve()
    F = F1.fit_factors(y)
    X = F1.features(F, F1.load_macro_monthly()).dropna()
    last = pd.Period(F1.DEV_LAST, "M")                 # frozen like the holdout
    Ftr = F.loc[:last]
    f0 = F.loc[ORIGIN].values
    preds = {"RW": f0, "FWD": F1.fwd_factors(f0, H), "VAR": F1.var1_forecast(F1.var1_fit(Ftr.values), f0, H),
             "AR": F1.ar1_forecast(F1.ar1_fit(Ftr.values), f0, H)}
    Xtr = X.loc[: last - H]
    Ytr = (F.shift(-H) - F).loc[Xtr.index]
    mdl = {c: xgb.XGBRegressor(**F1.XGB_P).fit(Xtr, Ytr[c]) for c in F1.FACT}
    preds["XGB"] = f0 + np.array([mdl[c].predict(X.loc[[ORIGIN]])[0] for c in F1.FACT])
    rows = [{"origin": str(ORIGIN), "target": str(ORIGIN + H), "h": H, "model": n,
             **{f"f_{c}": p[i] for i, c in enumerate(F1.FACT)}, **{f"r_{c}": np.nan for c in F1.FACT}}
            for n, p in preds.items()]
    pd.DataFrame(rows).to_csv(RES / "f1_forecasts_forward.csv", index=False)
    print(pd.DataFrame(rows)[["model", "f_L", "f_S", "f_C"]].round(3).to_string(index=False))


def f2_forward() -> None:
    f = F2.add_rate_features(F2.load())
    u = pd.read_csv(F2.PANEL)
    u = u[u["CERT"] == F2.USB].copy()
    row = u[u["qtr"] == "2026Q3"].iloc[0].copy()
    row["target_qtr"] = "2026Q4"
    m = F2.fit(f[f["tk"] <= F2.qkey(F2.FREEZE)])
    G = F2.scenario_rows(row)
    P = F2.predict(m, G)
    out = pd.concat([pd.DataFrame({"target_qtr": "2026Q4", "model": n, "d3m": G["d3m_next"], "d10": G["d10_next"],
                                   **{f"q{t}": Q[:, j] for j, t in enumerate(F2.TAUS)}}) for n, Q in P.items()])
    out.to_csv(RES / "f2c_usb_grid_forward.csv", index=False)
    z = out[(out["d3m"] == 0) & (out["d10"] == 0)]
    print("F2 USB 2026Q4 deposit growth quantiles at unchanged rates:\n", z.round(2).to_string(index=False))


if __name__ == "__main__":
    f1_forward()
    f2_forward()
    import backtest as bt
    bt.run("forward")
    d = pd.read_csv(RES / "bt_log_forward.csv")
    print(d[["strategy", "x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs", "borrow", "swap_notional", "lcr",
             "survival_margin", "cet1_hit_irrbb_bp", "outcome"]].round(2).to_string(index=False))
