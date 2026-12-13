"""F2 experiment: can borrowing other banks' data forecast USB's deposit growth quantiles?

Run:  python src/f2_experiment.py dev       # rolling backtest, target quarters 2015Q1-2025Q4
      python src/f2_experiment.py holdout   # frozen at 2025Q4, target quarters 2026Q1-2026Q3 (run once)

Target y = log deposit growth t -> t+1 (%). Quantiles TAUS. Models:
  U1  USB-only empirical quantile (expanding window)                 local, naive
  U2  USB-only linear quantile regression (4 macro/lag features)     local
  GL  pooled linear quantile regression, all peers, USB left out     global, linear
  GX  pooled quantile XGBoost, all peers, USB left out               global, ML      (approach A)
  GX+ pooled quantile XGBoost with USB in the training data          global, ML
  B   GL + shrunk USB-specific offset (partial pooling)              approach B
  D   GX + shrunk USB-specific offset (global model + local fix)     approach D
Core (explainable) family, used in the main text: ONE linear quantile-regression equation with
8 economically motivated drivers (X_CORE), estimated three ways that differ only in whose data
is borrowed:
  CL  USB only                                                        local
  CP  all peers (USB left out)                                        pooled
  CB  large peers only (assets >= $100bn at the time, USB left out)   pooled, similar banks
  CB+ CB + shrunk USB offset                                          partial pooling
The models above (U1..D) are kept as the appendix / robustness set.
Hyperparameters are fixed a priori (no tuning on any test quarter).
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import xgboost as xgb

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "data" / "processed" / "panel.csv"
RES = ROOT / "results"
RES.mkdir(exist_ok=True)

USB = 6548
TAUS = [0.05, 0.10, 0.50]
SHRINK_K = 8          # prior strength of the USB offset: weight = n / (n + K)
BURN_IN_START = "2010Q1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from periods import F2_EVAL, F2_FREEZE_TARGET, F2_HOLD, f2_train_cutoff  # noqa: E402
DEV, HOLDOUT = F2_EVAL, F2_HOLD
FREEZE = F2_FREEZE_TARGET   # last target a model frozen at the end of 2025Q4 may train on (2025Q3)

BANK_X = ["log_assets", "unins_sh", "nib_sh", "brok_sh", "time_sh", "core_sh", "cash_ta",
          "sec_ta", "afs_sh", "ust_ta", "mbs_ta", "ltd", "eq_ta", "t1_ratio", "borr_ta",
          "fhlb_ta", "unused_ta", "dep_cost", "d_dep_cost", "g_lag1", "g_lag2"]
MACRO_X = ["ff", "d_ff", "ff_cum4", "t10y", "d_t10y", "slope", "vix", "brent_chg", "cpi_yoy", "unrate"]
INTER_X = ["unins_x_dff", "unins_x_cum", "nib_x_cum", "sec_x_dt10"]
X_ALL = BANK_X + MACRO_X + INTER_X
X_USB = ["g_lag1", "d_ff", "ff_cum4", "slope"]
# Core drivers: momentum, run-prone funding, uninsured x rate hikes (2022-23 channel),
# non-interest-bearing deposits x cumulative hikes (disintermediation), size, capital,
# policy cycle, market stress.
X_CORE = ["g_lag1", "unins_sh", "unins_x_dff", "nib_x_cum", "log_assets", "eq_ta", "ff_cum4", "vix"]
BIG = np.log(1e8)     # $100bn in thousands
XGB_PARAMS = dict(objective="reg:quantileerror", quantile_alpha=np.array(TAUS), n_estimators=300,
                  learning_rate=0.05, max_depth=3, subsample=0.8, colsample_bytree=0.8,
                  min_child_weight=20, tree_method="hist", random_state=0)


def qkey(q: str) -> int:
    return int(q[:4]) * 4 + int(q[-1]) - 1


def pinball(y: np.ndarray, q: np.ndarray, tau: float) -> np.ndarray:
    e = y - q
    return np.maximum(tau * e, (tau - 1) * e)


def load() -> pd.DataFrame:
    f = pd.read_csv(PANEL)
    # Modelling sample: deposit-funded banks with >= $1bn assets; drop wind-downs.
    f = f[(f["dep"] > 0) & (f["log_assets"] >= np.log(1e6))]
    f = f[(f["dep"] / np.exp(f["log_assets"])) >= 0.3]
    f = f[f["y"].notna() & (f["y"] > -80)]
    f["tk"] = f["target_qtr"].map(qkey)
    return f.reset_index(drop=True)


class Clipper:
    """Winsorise at training 1/99 percentiles, fill NaN with training medians, standardise."""

    def fit(self, X: pd.DataFrame) -> "Clipper":
        self.lo, self.hi = X.quantile(0.01), X.quantile(0.99)
        Xc = X.clip(self.lo, self.hi, axis=1)
        self.med = Xc.median()
        Xc = Xc.fillna(self.med)
        self.mu, self.sd = Xc.mean(), Xc.std().replace(0, 1)
        return self

    def transform(self, X: pd.DataFrame, scale: bool = True) -> pd.DataFrame:
        Xc = X.clip(self.lo, self.hi, axis=1).fillna(self.med)
        return (Xc - self.mu) / self.sd if scale else Xc


def fit_qr(X: pd.DataFrame, y: pd.Series, tau: float) -> np.ndarray:
    res = sm.QuantReg(y.values, sm.add_constant(X.values, has_constant="add")).fit(q=tau, max_iter=2000)
    return res.params


def predict_qr(params: np.ndarray, X: pd.DataFrame) -> np.ndarray:
    return sm.add_constant(X.values, has_constant="add") @ params


def fit_models(train: pd.DataFrame) -> dict:
    """Fit every model on one training window. Returns predictors."""
    m: dict = {}
    peers = train[train["CERT"] != USB]
    usb = train[train["CERT"] == USB]

    clip = Clipper().fit(peers[X_ALL])
    Xp = clip.transform(peers[X_ALL])
    m["GL"] = (clip, {t: fit_qr(Xp, peers["y"], t) for t in TAUS})

    Xp_raw = clip.transform(peers[X_ALL], scale=False)
    gx = xgb.XGBRegressor(**XGB_PARAMS).fit(Xp_raw, peers["y"])
    m["GX"] = (clip, gx)

    clip_all = Clipper().fit(train[X_ALL])
    gxp = xgb.XGBRegressor(**XGB_PARAMS).fit(clip_all.transform(train[X_ALL], scale=False), train["y"])
    m["GX+"] = (clip_all, gxp)

    # Core family: same equation, different data.
    for name, d in [("CP", peers), ("CB", peers[peers["log_assets"] >= BIG])]:
        cc = Clipper().fit(d[X_CORE])
        m[name] = (cc, {t: fit_qr(cc.transform(d[X_CORE]), d["y"], t) for t in TAUS})
    if len(usb) >= 20:
        cc = Clipper().fit(usb[X_CORE])
        m["CL"] = (cc, {t: fit_qr(cc.transform(usb[X_CORE]), usb["y"], t) for t in TAUS})

    m["U1"] = {t: float(np.quantile(usb["y"], t)) for t in TAUS} if len(usb) else None
    if len(usb) >= 20:
        cu = Clipper().fit(usb[X_USB])
        m["U2"] = (cu, {t: fit_qr(cu.transform(usb[X_USB]), usb["y"], t) for t in TAUS})
    return m


def predict(m: dict, rows: pd.DataFrame) -> dict[str, np.ndarray]:
    """Return {model: array (n_rows, n_taus)} for the raw (unshifted) models."""
    out = {}
    clip, par = m["GL"]
    X = clip.transform(rows[X_ALL])
    out["GL"] = np.column_stack([predict_qr(par[t], X) for t in TAUS])
    clip, gx = m["GX"]
    out["GX"] = np.asarray(gx.predict(clip.transform(rows[X_ALL], scale=False))).reshape(len(rows), -1)
    clip, gxp = m["GX+"]
    out["GX+"] = np.asarray(gxp.predict(clip.transform(rows[X_ALL], scale=False))).reshape(len(rows), -1)
    for name in ["CP", "CB", "CL"]:
        if m.get(name):
            cc, par = m[name]
            Xc = cc.transform(rows[X_CORE])
            out[name] = np.column_stack([predict_qr(par[t], Xc) for t in TAUS])
    if m.get("U1"):
        out["U1"] = np.tile([m["U1"][t] for t in TAUS], (len(rows), 1))
    if m.get("U2"):
        cu, par = m["U2"]
        Xu = cu.transform(rows[X_USB])
        out["U2"] = np.column_stack([predict_qr(par[t], Xu) for t in TAUS])
    for k in out:  # enforce non-crossing quantiles
        out[k] = np.sort(out[k], axis=1)
    return out


def shrunk_offset(hist: pd.DataFrame, base: str) -> np.ndarray:
    """USB-specific shift per quantile from USB's *past* forecast errors only."""
    h = hist[hist["model"] == base]
    n = len(h)
    if n == 0:
        return np.zeros(len(TAUS))
    w = n / (n + SHRINK_K)
    return np.array([w * np.quantile(h["y"] - h[f"q{t}"], t) for t in TAUS])


def run(mode: str) -> None:
    f = load()
    if mode == "dev":
        targets = [q for q in sorted(f["target_qtr"].unique())
                   if qkey(BURN_IN_START) <= qkey(q) <= qkey(DEV[1])]
    else:
        targets = [q for q in sorted(f["target_qtr"].unique())
                   if qkey(HOLDOUT[0]) <= qkey(q) <= qkey(HOLDOUT[1])]
    usb_rows, panel_rows = [], []
    usb_hist = pd.DataFrame(columns=["model", "y"] + [f"q{t}" for t in TAUS])
    if mode == "holdout":  # offsets use the frozen dev-period USB forecast errors
        dev = pd.read_csv(RES / "f2_usb_predictions_dev.csv")
        usb_hist = dev[dev["model"].isin(["GL", "GX", "CB"])]

    fitted, fit_year = None, None
    for tq in targets:
        tk = qkey(tq)
        # Refit once a year (dev) at the first decision of the year, end of Q4 of the previous
        # year, on targets observable then (<= Q3 of the previous year); holdout uses FREEZE.
        cutoff = qkey(f2_train_cutoff(tq, mode))
        if fitted is None or (mode == "dev" and fit_year != tq[:4]):
            fitted = fit_models(f[f["tk"] <= cutoff])
            fit_year = tq[:4]
            print(f"  fitted on targets <= key {cutoff} for {tq[:4]}", flush=True)
        rows = f[f["tk"] == tk]
        preds = predict(fitted, rows)

        # Panel-wide evaluation (all banks incl. USB) for the global models vs bank-local naive.
        for name in ["GL", "GX", "CP"]:
            for j, t in enumerate(TAUS):
                panel_rows.append(pd.DataFrame({"target_qtr": tq, "CERT": rows["CERT"].values,
                                                "model": name, "tau": t, "y": rows["y"].values,
                                                "q": preds[name][:, j]}))
        hist_by_bank = f[f["tk"] <= cutoff].groupby("CERT")["y"]
        loc = {t: hist_by_bank.quantile(t) for t in TAUS}
        for j, t in enumerate(TAUS):
            panel_rows.append(pd.DataFrame({"target_qtr": tq, "CERT": rows["CERT"].values,
                                            "model": "LOCAL", "tau": t, "y": rows["y"].values,
                                            "q": rows["CERT"].map(loc[t]).values}))

        # USB rows.
        ui = np.where(rows["CERT"].values == USB)[0]
        if len(ui):
            i = ui[0]
            y = float(rows["y"].iloc[i])
            for name, P in preds.items():
                usb_rows.append({"target_qtr": tq, "model": name, "y": y,
                                 **{f"q{t}": P[i, j] for j, t in enumerate(TAUS)}})
            past = usb_hist[usb_hist["target_qtr"].map(qkey) <= cutoff] if len(usb_hist) else usb_hist
            for name, base in [("B", "GL"), ("D", "GX"), ("CB+", "CB")]:
                off = shrunk_offset(past, base)
                q = np.sort(preds[base][i] + off)
                usb_rows.append({"target_qtr": tq, "model": name, "y": y,
                                 **{f"q{t}": q[j] for j, t in enumerate(TAUS)}})
            if mode == "dev":
                usb_hist = pd.DataFrame(usb_rows)

    usb_df = pd.DataFrame(usb_rows)
    panel_df = pd.concat(panel_rows, ignore_index=True).dropna(subset=["q"])
    usb_df.to_csv(RES / f"f2_usb_predictions_{mode}.csv", index=False)
    panel_df.to_csv(RES / f"f2_panel_predictions_{mode}.csv", index=False)
    summarise(usb_df, panel_df, mode)


def summarise(usb_df: pd.DataFrame, panel_df: pd.DataFrame, mode: str) -> None:
    lo, hi = (DEV if mode == "dev" else HOLDOUT)
    u = usb_df[usb_df["target_qtr"].map(qkey).between(qkey(lo), qkey(hi))]
    p = panel_df[panel_df["target_qtr"].map(qkey).between(qkey(lo), qkey(hi))]
    rows = []
    for name, g in u.groupby("model"):
        r = {"scope": "USB", "model": name, "n": len(g)}
        for t in TAUS:
            r[f"pinball_{t}"] = pinball(g["y"].values, g[f"q{t}"].values, t).mean()
            r[f"cover_{t}"] = (g["y"] < g[f"q{t}"]).mean()
        rows.append(r)
    for name, g in p.groupby("model"):
        r = {"scope": "all banks", "model": name, "n": int(len(g) / len(TAUS))}
        for t in TAUS:
            gt = g[g["tau"] == t]
            r[f"pinball_{t}"] = pinball(gt["y"].values, gt["q"].values, t).mean()
            r[f"cover_{t}"] = (gt["y"] < gt["q"]).mean()
        rows.append(r)
    s = pd.DataFrame(rows)
    s.to_csv(RES / f"f2_summary_{mode}.csv", index=False)
    print(s.round(3).to_string(index=False))

    if mode == "dev":  # 2023Q1 stress: do the 5% quantiles rank the banks that ran?
        st = panel_df[(panel_df["target_qtr"] == "2023Q1") & (panel_df["tau"] == 0.05)]
        out = []
        for name, g in st.groupby("model"):
            worst = g.nsmallest(10, "y")
            out.append({"model": name, "n_banks": len(g),
                        "spearman_q05_vs_y": g["q"].corr(g["y"], method="spearman"),
                        "cover_q05": (g["y"] < g["q"]).mean(),
                        "worst10_mean_y": worst["y"].mean(),
                        "worst10_mean_q05": worst["q"].mean(),
                        "worst10_share_below_q05": (worst["y"] < worst["q"]).mean()})
        st_df = pd.DataFrame(out)
        st_df.to_csv(RES / "f2_stress_2023Q1.csv", index=False)
        print("\n2023Q1 stress check\n", st_df.round(3).to_string(index=False))
    meta = {"mode": mode, "taus": TAUS, "shrink_k": SHRINK_K, "x_core": X_CORE, "freeze": FREEZE, "xgb": {
        k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in XGB_PARAMS.items()}}
    (RES / f"f2_meta_{mode}.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "dev")
