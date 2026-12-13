"""F2 conditional on the rate path: the F1 -> F2 transmission.

For every future rate scenario s, what is the distribution of USB's deposit growth next quarter?

    Q_tau( g_{i,t+1} | Z_{i,t}, d3m_{t+1}(s), d10_{t+1}(s) )

Z = the 8 core drivers (f2_experiment.X_CORE, all known at t). The rate path enters through the
quarter-end change in the 3-month and 10-year Treasury yields over the target quarter, alone and
interacted with the bank's uninsured and non-interest-bearing deposit shares (deposit-beta and
disintermediation channels). Estimated on large peers (assets >= $100bn, USB left out), like CB.

Models (same data, same features):
  LIN   linear quantile regression                   (main, explainable)
  XGB   quantile XGBoost, fixed hyper-parameters     (ML comparison, original Model 2 plan)

Publication lag: a decision at the end of quarter t may only train on targets <= t-1, because
peers' Call Reports for quarter t are published about 30-60 days later. USB's own data at t are
known internally, so USB's features at t are used for its prediction.

Output for USB, every target quarter: the predicted 5/10/50% quantiles on a grid of
(d3m, d10) in percentage points, so the backtest can read the deposit stress for any rate
scenario. Also an evaluation at the realised rate change (conditional accuracy) and at no change.

Run:  python src/f2_conditional.py dev       (targets 2015Q1..2025Q4)
      python src/f2_conditional.py holdout   (frozen: trained on targets <= 2025Q3; 2026Q1..Q3)
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from f2_experiment import (BIG, PANEL, RES, TAUS, USB, X_CORE, Clipper, fit_qr, load,  # noqa: E402
                           pinball, predict_qr, qkey)
from periods import F2_EVAL, F2_FREEZE_TARGET, F2_HOLD, f2_train_cutoff  # noqa: E402

warnings.filterwarnings("ignore")
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
RATE = ["d3m_next", "d10_next", "unins_x_d3m", "nib_x_d3m"]
X_COND = X_CORE + RATE
GRID_3M = np.round(np.arange(-3.0, 3.01, 0.25), 2)
GRID_10 = np.round(np.arange(-2.0, 2.01, 0.25), 2)
DEV, HOLDOUT, FREEZE = F2_EVAL, F2_HOLD, F2_FREEZE_TARGET   # src/periods.py
XGB_P = dict(objective="reg:quantileerror", quantile_alpha=np.array(TAUS), n_estimators=300,
             learning_rate=0.05, max_depth=3, subsample=0.8, colsample_bytree=0.8,
             min_child_weight=20, tree_method="hist", random_state=0)


def quarter_end_rates() -> pd.DataFrame:
    out = {}
    for sid in ["DGS3MO", "DGS10"]:
        d = pd.read_csv(RAW / f"fred_{sid}.csv")
        d.columns = ["date", "v"]
        s = pd.Series(pd.to_numeric(d["v"], errors="coerce").values,
                      index=pd.to_datetime(d["date"])).dropna()
        out[sid] = s.groupby(s.index.to_period("Q")).last()
    r = pd.DataFrame(out)
    r.index = r.index.astype(str)
    return r


def add_rate_features(f: pd.DataFrame) -> pd.DataFrame:
    r = quarter_end_rates()
    d = r.diff()
    f = f.copy()
    f["d3m_next"] = f["target_qtr"].map(d["DGS3MO"])
    f["d10_next"] = f["target_qtr"].map(d["DGS10"])
    return with_interactions(f)


def with_interactions(f: pd.DataFrame) -> pd.DataFrame:
    f["unins_x_d3m"] = f["unins_sh"] * f["d3m_next"]
    f["nib_x_d3m"] = f["nib_sh"] * f["d3m_next"]
    return f


class CondClipper(Clipper):
    """Winsorise the bank/macro drivers; never clip the scenario rate variables, so that a
    rate scenario outside the historical range is extrapolated rather than capped."""

    def fit(self, X):
        super().fit(X)
        for c in RATE:
            self.lo[c], self.hi[c] = -np.inf, np.inf
        return self


def fit(train: pd.DataFrame) -> dict:
    d = train[(train["CERT"] != USB) & (train["log_assets"] >= BIG)].dropna(subset=["d3m_next"])
    cc = CondClipper().fit(d[X_COND])
    lin = {t: fit_qr(cc.transform(d[X_COND]), d["y"], t) for t in TAUS}
    gx = xgb.XGBRegressor(**XGB_P).fit(cc.transform(d[X_COND], scale=False), d["y"])
    return {"cc": cc, "LIN": lin, "XGB": gx, "n": len(d)}


def predict(m: dict, rows: pd.DataFrame) -> dict[str, np.ndarray]:
    X = m["cc"].transform(rows[X_COND])
    lin = np.column_stack([predict_qr(m["LIN"][t], X) for t in TAUS])
    gx = np.asarray(m["XGB"].predict(m["cc"].transform(rows[X_COND], scale=False))).reshape(len(rows), -1)
    return {"LIN": np.sort(lin, 1), "XGB": np.sort(gx, 1)}


def scenario_rows(row: pd.Series) -> pd.DataFrame:
    g3, g10 = np.meshgrid(GRID_3M, GRID_10, indexing="ij")
    R = pd.DataFrame([row] * g3.size).reset_index(drop=True)
    R["d3m_next"], R["d10_next"] = g3.ravel(), g10.ravel()
    return with_interactions(R)


def run(mode: str) -> None:
    f = add_rate_features(load())
    # USB rows for prediction come from the unfiltered panel: a quarter whose realised growth is
    # excluded (e.g. the 2023Q2 Union Bank merger) still needs a forecast for the backtest.
    usb_all = pd.read_csv(PANEL)
    usb_all = add_rate_features(usb_all[usb_all["CERT"] == USB])
    lo, hi = DEV if mode == "dev" else HOLDOUT
    targets = [q for q in sorted(usb_all["target_qtr"].dropna().unique()) if qkey(lo) <= qkey(q) <= qkey(hi)]
    grid_rows, eval_rows, fitted, fit_key = [], [], None, None
    for tq in targets:
        # Train on targets observable at the decision date (end of tq-1) after publication lag.
        # Dev: refit at the first decision of each year (end of Q4 of the previous year).
        cutoff = qkey(f2_train_cutoff(tq, mode))
        if fitted is None or (mode == "dev" and fit_key != tq[:4]):
            fitted, fit_key = fit(f[f["tk"] <= cutoff]), tq[:4]
            print(f"  {tq[:4]}: fitted on {fitted['n']} large-peer rows, targets <= key {cutoff}", flush=True)
        u = usb_all[usb_all["target_qtr"] == tq]
        if u.empty:
            continue
        row = u.iloc[0]
        G = scenario_rows(row)
        P = predict(fitted, G)
        for name, Q in P.items():
            grid_rows.append(pd.DataFrame({"target_qtr": tq, "model": name, "d3m": G["d3m_next"],
                                           "d10": G["d10_next"],
                                           **{f"q{t}": Q[:, j] for j, t in enumerate(TAUS)}}))
        # Evaluation: at the realised rate change (conditional) and at no change.
        if pd.isna(row["y"]) or row["y"] <= -80:
            continue
        for label, d3, d10 in [("realised", row["d3m_next"], row["d10_next"]), ("no_change", 0.0, 0.0)]:
            R = with_interactions(pd.DataFrame([row]).assign(d3m_next=d3, d10_next=d10))
            for name, Q in predict(fitted, R).items():
                eval_rows.append({"target_qtr": tq, "model": name, "rates": label, "y": row["y"],
                                  "d3m": d3, "d10": d10, **{f"q{t}": Q[0, j] for j, t in enumerate(TAUS)}})
    grid = pd.concat(grid_rows, ignore_index=True)
    grid.to_csv(RES / f"f2c_usb_grid_{mode}.csv", index=False)
    ev = pd.DataFrame(eval_rows)
    ev.to_csv(RES / f"f2c_usb_eval_{mode}.csv", index=False)
    out = []
    for (name, lab), g in ev.groupby(["model", "rates"]):
        r = {"model": name, "rates": lab, "n": len(g)}
        for t in TAUS:
            r[f"pinball_{t}"] = pinball(g["y"].values, g[f"q{t}"].values, t).mean()
            r[f"cover_{t}"] = (g["y"] < g[f"q{t}"]).mean()
        out.append(r)
    s = pd.DataFrame(out)
    s.to_csv(RES / f"f2c_summary_{mode}.csv", index=False)
    print(s.round(3).to_string(index=False))
    if mode == "dev":
        coefs(f)


def coefs(f: pd.DataFrame) -> None:
    """Rate sensitivity of USB's deposit quantiles at end-2025 (pp of growth per +100bp)."""
    m = fit(f[f["tk"] <= qkey(FREEZE)])
    row = f[(f["CERT"] == USB)].sort_values("tk").iloc[-1]
    out = []
    for d3, d10 in [(0, 0), (1, 0), (0, 1), (2, 0), (-1, 0), (3, 1.5)]:
        R = with_interactions(pd.DataFrame([row]).assign(d3m_next=d3, d10_next=d10))
        for name, Q in predict(m, R).items():
            out.append({"model": name, "d3m": d3, "d10": d10, **{f"q{t}": Q[0, j] for j, t in enumerate(TAUS)}})
    s = pd.DataFrame(out)
    s.to_csv(RES / "f2c_rate_response.csv", index=False)
    print("\nUSB deposit-growth quantiles by rate scenario (features of", row["qtr"], ")\n",
          s.round(2).to_string(index=False))


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "dev")
