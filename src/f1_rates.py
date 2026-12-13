"""F1: Treasury yield-curve forecasting with Nelson-Siegel factors.

Run:  python src/f1_rates.py dev       # monthly origins, targets 2010-01 .. 2025-12
      python src/f1_rates.py holdout   # models frozen at 2025-12, targets in 2026 (run once)

Curve: FRED constant-maturity yields (1m..30y), month-end. Factors: Nelson-Siegel
level/slope/curvature with Diebold-Li lambda = 0.0609 (maturity in months), fitted by OLS.
Models for the factors h months ahead (h = 1, 3):
  RW    random walk (no change)                                   benchmark
  FWD   forward rates implied by today's fitted curve
  AR    univariate AR(1) per factor (the Diebold-Li 2006 specification)
  VAR   VAR(1) on factor levels, expanding window, iterated
  TPF   term-premium-adjusted forwards: the forward move implied by the ACM risk-neutral curve
        (Adrian-Crump-Moench 2013, NY Fed), i.e. forwards with the term premium stripped out
  XGB   XGBoost on factor changes with lags and macro features (one model per factor x h)
Outputs results/f1_forecasts_<mode>.csv (factor forecasts + realised), f1_summary_<mode>.csv.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
RES.mkdir(exist_ok=True)

TENORS = {"DGS1MO": 1, "DGS3MO": 3, "DGS6MO": 6, "DGS1": 12, "DGS2": 24, "DGS3": 36,
          "DGS5": 60, "DGS7": 84, "DGS10": 120, "DGS20": 240, "DGS30": 360}
LAM = 0.0609
HS = [1, 3]
EVAL_TAU = [3, 24, 60, 120]          # maturities (months) reported
FACT = ["L", "S", "C"]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from periods import F1_EVAL, F1_HOLD_LAST  # noqa: E402
DEV_FIRST, DEV_LAST = F1_EVAL          # evaluation targets; holdout models frozen at DEV_LAST
HOLD_LAST = F1_HOLD_LAST
XGB_P = dict(n_estimators=200, learning_rate=0.05, max_depth=2, subsample=0.8,
             colsample_bytree=0.8, min_child_weight=10, random_state=0)


def ns_loadings(tau: np.ndarray, lam: float = LAM) -> np.ndarray:
    x = lam * np.asarray(tau, float)
    f1 = (1 - np.exp(-x)) / x
    return np.column_stack([np.ones_like(x), f1, f1 - np.exp(-x)])


def ns_curve(factors: np.ndarray, tau) -> np.ndarray:
    return np.asarray(factors) @ ns_loadings(np.atleast_1d(tau)).T


def load_curve() -> pd.DataFrame:
    cols = {}
    for sid in TENORS:
        df = pd.read_csv(RAW / f"fred_{sid}.csv")
        df.columns = ["date", sid]
        df["date"] = pd.to_datetime(df["date"])
        s = pd.to_numeric(df[sid], errors="coerce")
        cols[sid] = pd.Series(s.values, index=df["date"]).dropna()
    y = pd.DataFrame(cols)
    y = y.groupby(y.index.to_period("M")).last()   # month-end
    return y.loc["2002-01":]


def fit_factors(y: pd.DataFrame) -> pd.DataFrame:
    tau = np.array([TENORS[c] for c in y.columns])
    out = []
    for per, row in y.iterrows():
        ok = row.notna().values
        X = ns_loadings(tau[ok])
        b, *_ = np.linalg.lstsq(X, row.values[ok], rcond=None)
        out.append(b)
    return pd.DataFrame(out, index=y.index, columns=FACT)


def load_macro_monthly() -> pd.DataFrame:
    def m(sid, how="mean"):
        df = pd.read_csv(RAW / f"fred_{sid}.csv")
        df.columns = ["date", sid]
        df["date"] = pd.to_datetime(df["date"])
        s = pd.Series(pd.to_numeric(df[sid], errors="coerce").values, index=df["date"]).dropna()
        g = s.groupby(s.index.to_period("M"))
        return g.mean() if how == "mean" else g.last()
    mac = pd.DataFrame({"ff": m("FEDFUNDS"), "vix": m("VIXCLS"), "brent": m("DCOILBRENTEU"),
                        "cpi": m("CPIAUCSL", "last"), "unrate": m("UNRATE")})
    mac["cpi_yoy"] = (mac["cpi"] / mac["cpi"].shift(12) - 1) * 100
    mac["brent_chg3"] = np.log(mac["brent"]).diff(3) * 100
    # CPI and unemployment for month t are published in month t+1: lag them one month.
    mac[["cpi_yoy", "unrate"]] = mac[["cpi_yoy", "unrate"]].shift(1)
    return mac[["ff", "vix", "cpi_yoy", "unrate", "brent_chg3"]]


def features(F: pd.DataFrame, mac: pd.DataFrame) -> pd.DataFrame:
    X = F.copy()
    for c in FACT:
        X[f"d1_{c}"] = F[c].diff(1)
        X[f"d3_{c}"] = F[c].diff(3)
    X = X.join(mac)
    X["ff_minus_short"] = X["ff"] - (F["L"] + F["S"])   # policy rate vs curve short end
    return X


def var1_fit(Fz: np.ndarray):
    Y, Xl = Fz[1:], np.column_stack([np.ones(len(Fz) - 1), Fz[:-1]])
    B, *_ = np.linalg.lstsq(Xl, Y, rcond=None)
    return B


def var1_forecast(B, f0, h):
    f = np.asarray(f0, float)
    for _ in range(h):
        f = np.r_[1.0, f] @ B
    return f


def ar1_fit(Fz: np.ndarray) -> np.ndarray:
    """Per-factor AR(1) with intercept: returns (3, 2) array of [c, phi]."""
    out = []
    for j in range(Fz.shape[1]):
        X = np.column_stack([np.ones(len(Fz) - 1), Fz[:-1, j]])
        b, *_ = np.linalg.lstsq(X, Fz[1:, j], rcond=None)
        out.append(b)
    return np.array(out)


def ar1_forecast(P: np.ndarray, f0, h: int) -> np.ndarray:
    f = np.asarray(f0, float).copy()
    for _ in range(h):
        f = P[:, 0] + P[:, 1] * f
    return f


def load_acm_rn() -> pd.DataFrame:
    """ACM risk-neutral zero yields, 1-10y, month-end (%). Fitted to NS factors.

    Caveat: the ACM model is estimated by the NY Fed on the full sample, so these series carry
    parameter look-ahead; the TPF results are an upper bound on a real-time implementation.
    """
    d = pd.read_excel(RAW / "acm_term_premium.xls", sheet_name="ACM Monthly")
    d.index = pd.to_datetime(d["DATE"], format="%d-%b-%Y").dt.to_period("M")
    rn = d[[f"ACMRNY{i:02d}" for i in range(1, 11)]]
    tau = np.arange(1, 11) * 12.0
    B, *_ = np.linalg.lstsq(ns_loadings(tau), rn.values.T, rcond=None)
    return pd.DataFrame(B.T, index=d.index, columns=FACT)


def fwd_factors(f0: np.ndarray, h: int) -> np.ndarray:
    """Fit NS factors to the forward curve implied h months ahead by today's curve."""
    tau = np.array(sorted(TENORS.values()), float)
    y_h = ns_curve(f0, [h])[0]
    y_th = ns_curve(f0, tau + h)
    fwd = ((tau + h) * y_th - h * y_h) / tau
    b, *_ = np.linalg.lstsq(ns_loadings(tau), fwd, rcond=None)
    return b


def run(mode: str) -> None:
    y = load_curve()
    F = fit_factors(y)
    X = features(F, load_macro_monthly()).dropna()
    xcols = [c for c in X.columns]
    periods = list(X.index)
    rows = []
    if mode == "dev":
        origins = [p for p in periods if pd.Period(DEV_FIRST) - 3 <= p]
    else:
        origins = [p for p in periods if pd.Period(DEV_LAST) - 3 < p]
    xgb_models, fit_key = {}, None
    F_rn = load_acm_rn()
    for o in origins:
        for h in HS:
            tgt = o + h
            if tgt not in F.index:
                continue
            if mode == "dev" and not (pd.Period(DEV_FIRST) <= tgt <= pd.Period(DEV_LAST)):
                continue
            if mode == "holdout" and not (pd.Period(DEV_LAST) < tgt <= pd.Period(HOLD_LAST)):
                continue
            # Training data: only pairs whose target is observed by the origin (and by the freeze).
            last_obs = min(o, pd.Period(DEV_LAST)) if mode == "holdout" else o
            Ftr = F.loc[:last_obs]
            B = var1_fit(Ftr.values)
            f0 = F.loc[o].values
            preds = {"RW": f0, "FWD": fwd_factors(f0, h), "VAR": var1_forecast(B, f0, h),
                     "AR": ar1_forecast(ar1_fit(Ftr.values), f0, h)}
            if o in F_rn.index:   # risk-neutral expected move, added to today's observed curve
                frn = F_rn.loc[o].values
                preds["TPF"] = f0 + (fwd_factors(frn, h) - frn)
            key = (h, last_obs.year if mode == "dev" else "frozen")
            if key not in xgb_models:
                Xtr = X.loc[: last_obs - h]
                Ytr = (F.shift(-h) - F).loc[Xtr.index]
                xgb_models[key] = {c: xgb.XGBRegressor(**XGB_P).fit(Xtr[xcols], Ytr[c]) for c in FACT}
            mdl = xgb_models[key]
            preds["XGB"] = f0 + np.array([mdl[c].predict(X.loc[[o], xcols])[0] for c in FACT])
            real = F.loc[tgt].values
            for name, p in preds.items():
                r = {"origin": str(o), "target": str(tgt), "h": h, "model": name}
                r.update({f"f_{c}": p[i] for i, c in enumerate(FACT)})
                r.update({f"r_{c}": real[i] for i, c in enumerate(FACT)})
                yh, yr = ns_curve(p, EVAL_TAU), y.loc[tgt].reindex(
                    [k for k, v in TENORS.items() if v in EVAL_TAU]).values
                r.update({f"e_{t}m": (yh[i] - yr[i]) * 100 for i, t in enumerate(EVAL_TAU)})  # bp
                rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(RES / f"f1_forecasts_{mode}.csv", index=False)
    summarise(df, mode)


def dm_t(d: np.ndarray, h: int) -> float:
    d = d[~np.isnan(d)]
    n, e = len(d), d - d.mean()
    v = e @ e / n
    for k in range(1, h):
        v += 2 * (1 - k / h) * (e[k:] @ e[:-k]) / n
    return d.mean() / np.sqrt(v / n) if v > 0 else np.nan


def summarise(df: pd.DataFrame, mode: str) -> None:
    ecols = [f"e_{t}m" for t in EVAL_TAU]
    out = []
    for (h, name), g in df.groupby(["h", "model"]):
        r = {"h_months": h, "model": name, "n": len(g)}
        for c in ecols:
            r[f"rmse_{c[2:]}"] = np.sqrt((g[c] ** 2).mean())
        r["rmse_avg"] = np.sqrt((g[ecols] ** 2).mean(axis=1).mean())
        rw = df[(df.h == h) & (df.model == "RW")].set_index("origin")[ecols]
        me = g.set_index("origin")[ecols]
        d = ((me ** 2).mean(axis=1) - (rw ** 2).mean(axis=1)).values
        r["dm_t_vs_RW"] = dm_t(d, h) if name != "RW" else np.nan
        out.append(r)
    s = pd.DataFrame(out)
    s.to_csv(RES / f"f1_summary_{mode}.csv", index=False)
    print(s.round(2).to_string(index=False))


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "dev")
