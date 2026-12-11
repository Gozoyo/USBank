"""F2 model search on the development sample only (targets 2012Q1..2025Q4), with the selection
rule fixed before looking at results:

  primary   mean pinball loss (tau 5/10/50, equal weight) over all large banks (assets >= $100bn),
            evaluated at the REALISED rate change (the model is used conditionally on scenarios)
  secondary the same for USB alone, and 5%-quantile coverage
  sanity    the rate response for USB must have the sign found in the long-history study
            (higher short rates -> lower median deposit growth)
  tie rule  if two models are within 1% on the primary metric, keep the simpler one.

Variants (all linear-in-parameters unless stated; trained on large peers, publication lag):
  V1 CORE     8 core drivers, no rate-scenario variables           (does the rate path help?)
  V0 LIN      CORE + d3m, d10 and their interactions (current F2)
  V2 HIER     CORE + agg_hat(s) + unins x d3m + nib x d3m, where agg_hat is the median excess
              growth of AGGREGATE large-bank deposits predicted by the long-history macro
              equation (rq2_macro, re-estimated each year on data up to the cutoff) -- the rate
              effect comes from 40 years of data, the bank's deviation from the panel
  V3 LS       location-scale: median from the V0 equation, dispersion sigma(x) from a linear
              model of |residual| on the core drivers; quantiles = mu + sigma * q_eps(tau)
  V4 XGB      quantile XGBoost on the V0 features (ML comparison)

Run:  python src/f2_variants.py   -> results/f2v_scores.csv, f2v_predictions.csv
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import xgboost as xgb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from f2_conditional import RATE, XGB_P, CondClipper, add_rate_features  # noqa: E402
from f2_experiment import BIG, TAUS, USB, X_CORE, Clipper, fit_qr, load, pinball, predict_qr, qkey  # noqa: E402
import rq2_macro  # noqa: E402

warnings.filterwarnings("ignore")
RES = Path(__file__).resolve().parents[1] / "results"
FIRST, LAST = "2012Q1", "2025Q4"
X_HIER = X_CORE + ["agg_hat", "unins_x_d3m", "nib_x_d3m"]


def macro_median_model(cutoff_q: str):
    d = rq2_macro.build().loc[:cutoff_q]
    d = d.loc["2008Q1":] if len(d.loc["2008Q1":]) >= 24 else d     # post-2008 regime (rq2 finding)
    r = sm.QuantReg(d["y"].values, sm.add_constant(d[rq2_macro.X].values)).fit(q=0.5, max_iter=5000)
    return r.params, d


def macro_inputs() -> pd.DataFrame:
    return rq2_macro.build()


def agg_hat(params, rows: pd.DataFrame, mac: pd.DataFrame) -> np.ndarray:
    """Predicted aggregate excess deposit growth for each row's target quarter, using the row's
    own rate scenario (d3m_next, d10_next) and the macro state known at the decision date."""
    m = mac.reindex(rows["target_qtr"].values)
    Z = np.column_stack([np.ones(len(rows)), rows["d3m_next"].values, rows["d10_next"].values,
                         m["ff"].values, m["y_lag"].values, m["mbase_g"].fillna(0).values * 0,
                         m["baa"].values])
    # mbase growth of the target quarter is not known at the decision date: set to 0 (neutral)
    return Z @ params


class Models:
    def __init__(self, train: pd.DataFrame, mac: pd.DataFrame, cutoff_q: str):
        d = train[(train["log_assets"] >= BIG) & (train["CERT"] != USB)].dropna(subset=["d3m_next"])
        self.mp, _ = macro_median_model(cutoff_q)
        self.mac = mac
        d = d.assign(agg_hat=agg_hat(self.mp, d, mac))
        self.c_core = Clipper().fit(d[X_CORE])
        self.core = {t: fit_qr(self.c_core.transform(d[X_CORE]), d["y"], t) for t in TAUS}
        Xc = X_CORE + RATE
        self.c_lin = CondClipper().fit(d[Xc])
        Xl = self.c_lin.transform(d[Xc])
        self.lin = {t: fit_qr(Xl, d["y"], t) for t in TAUS}
        self.c_h = CondClipper().fit(d[X_HIER])
        self.c_h.lo["agg_hat"], self.c_h.hi["agg_hat"] = -np.inf, np.inf
        self.hier = {t: fit_qr(self.c_h.transform(d[X_HIER]), d["y"], t) for t in TAUS}
        # location-scale
        mu = predict_qr(self.lin[0.5], Xl)
        res = d["y"].values - mu
        Xs = sm.add_constant(self.c_core.transform(d[X_CORE]).values)
        self.sig_b = np.linalg.lstsq(Xs, np.abs(res), rcond=None)[0]
        sig = np.maximum(Xs @ self.sig_b, 0.25)
        self.q_eps = {t: np.quantile(res / sig, t) for t in TAUS}
        self.gx = xgb.XGBRegressor(**XGB_P).fit(self.c_lin.transform(d[Xc], scale=False), d["y"])

    def predict(self, rows: pd.DataFrame) -> dict[str, np.ndarray]:
        rows = rows.assign(agg_hat=agg_hat(self.mp, rows, self.mac))
        Xk = self.c_core.transform(rows[X_CORE])
        Xl = self.c_lin.transform(rows[X_CORE + RATE])
        out = {"V1_CORE": np.column_stack([predict_qr(self.core[t], Xk) for t in TAUS]),
               "V0_LIN": np.column_stack([predict_qr(self.lin[t], Xl) for t in TAUS]),
               "V2_HIER": np.column_stack([predict_qr(self.hier[t], self.c_h.transform(rows[X_HIER]))
                                           for t in TAUS])}
        mu = predict_qr(self.lin[0.5], Xl)
        sig = np.maximum(sm.add_constant(Xk.values, has_constant="add") @ self.sig_b, 0.25)
        out["V3_LS"] = np.column_stack([mu + sig * self.q_eps[t] for t in TAUS])
        out["V4_XGB"] = np.asarray(self.gx.predict(self.c_lin.transform(rows[X_CORE + RATE], scale=False)))
        return {k: np.sort(v.reshape(len(rows), -1), 1) for k, v in out.items()}


def main() -> None:
    f = add_rate_features(load())
    mac = macro_inputs()
    targets = [q for q in sorted(f["target_qtr"].unique()) if qkey(FIRST) <= qkey(q) <= qkey(LAST)]
    preds, m, year = [], None, None
    for tq in targets:
        if m is None or year != tq[:4]:
            cutoff = int(tq[:4]) * 4 - 2
            cut_q = str(pd.Period(f"{tq[:4]}Q1", "Q") - 2)
            m, year = Models(f[f["tk"] <= cutoff], mac, cut_q), tq[:4]
            print(f"  {year}: trained on targets <= {cut_q}", flush=True)
        rows = f[(f["target_qtr"] == tq) & (f["log_assets"] >= BIG)].dropna(subset=["d3m_next"])
        if rows.empty:
            continue
        P = m.predict(rows)
        for name, Q in P.items():
            preds.append(pd.DataFrame({"target_qtr": tq, "CERT": rows["CERT"].values, "model": name,
                                       "y": rows["y"].values,
                                       **{f"q{t}": Q[:, j] for j, t in enumerate(TAUS)}}))
    p = pd.concat(preds, ignore_index=True)
    p.to_csv(RES / "f2v_predictions.csv", index=False)
    rows = []
    for scope, g0 in [("large banks", p), ("USB", p[p["CERT"] == USB]),
                      ("stress 2022Q4-2023Q2", p[p["target_qtr"].isin(["2022Q4", "2023Q1", "2023Q2"])])]:
        for name, g in g0.groupby("model"):
            r = {"scope": scope, "model": name, "n": len(g)}
            pl = [pinball(g["y"].values, g[f"q{t}"].values, t).mean() for t in TAUS]
            r.update({f"pinball_{t}": v for t, v in zip(TAUS, pl)})
            r["pinball_avg"] = float(np.mean(pl))
            r.update({f"cover_{t}": (g["y"] < g[f"q{t}"]).mean() for t in TAUS})
            rows.append(r)
    s = pd.DataFrame(rows)
    s.to_csv(RES / "f2v_scores.csv", index=False)
    print(s.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
