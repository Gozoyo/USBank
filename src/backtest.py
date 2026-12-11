"""Strategy backtest (layer 2): do the forecasts improve USB's balance-sheet decisions?

Run:  python src/backtest.py dev       # decisions 2022Q3..2025Q3, realised quarters 2022Q4..2025Q4
      python src/backtest.py holdout   # decisions 2025Q4..2026Q2, realised 2026Q1..2026Q3 (run once)

Strategies (all start from USBNA's actual balance sheet at the first decision date):
  M0  bank baseline: actual cash, AFS and borrowings each quarter (AFS split 1/3 2y, 2/3 5y)
  M1  static LP: solved once at the first decision date (no forecasts, fixed +/-200bp scenarios),
      weights and borrowing ratio then held
  M2  rolling LP, VAR rate forecast (centre and scenarios) + F2 peer-tail deposit scenarios
  M3  rolling LP, XGBoost rate forecast (centre and scenarios) + F2 peer-tail deposit scenarios
  M4  rolling LP, forward-curve centre + random-walk error scenarios + F2 (authors' robust variant)
Realised returns use the actual Treasury curve; liquidity metrics are a common conditional stress test.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alm import BUCKETS, PARAMS, bucket_returns, check_identity, liquidity_metrics, solve  # noqa: E402
from f1_rates import LAM, fit_factors, load_curve, ns_curve  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
USB = 6548
N_SCEN = 400
RNG = np.random.default_rng(583)
TAU_B = np.array([3, 24, 60])             # bill, 2y, 5y maturities in months
PERIODS = {"dev": ("2022Q3", "2025Q3"), "holdout": ("2025Q4", "2026Q2")}


def qnext(q: str) -> str:
    return str(pd.Period(q, "Q") + 1)


def usb_sheet() -> pd.DataFrame:
    p = pd.read_csv(RAW / "fdic_panel.csv")
    p = p[p["CERT"] == USB].copy()
    p["qtr"] = pd.to_datetime(p["REPDTE"].astype(str)).dt.to_period("Q").astype(str)
    s = pd.DataFrame({"qtr": p["qtr"]})
    k = 1e6  # thousands -> $bn
    s["assets"] = p["ASSET"].values / k
    s["dep"] = p["DEP"].values / k
    s["cash"] = p["CHBAL"].values / k
    s["afs"] = p["SCAF"].values / k
    s["htm"] = (p["SC"] - p["SCAF"]).values / k
    s["loans"] = p["LNLSGR2"].values / k
    s["equity"] = p["EQTOT"].values / k
    s["borrow"] = (p["OTHBOR"].fillna(0) + p["FREPP"].fillna(0)).values / k
    s["oa"] = s["assets"] - s["cash"] - p["SC"].values / k - s["loans"]
    s["ol"] = s["assets"] - s["equity"] - s["dep"] - s["borrow"]
    s["nf"] = s["dep"] + s["ol"] - s["htm"] - s["loans"] - s["oa"]
    return s.set_index("qtr").sort_index()


def lcr_calibration() -> pd.DataFrame:
    """USB quarterly LCR disclosures: weighted HQLA and net cash outflows ($bn).

    NCO = HQLA / LCR (the reported ratio already includes the Category III outflow
    adjustment). Quarters not collected (2023Q3, 2023Q4) are interpolated linearly.
    """
    d = pd.read_csv(RAW / "usb_lcr_disclosures.csv")
    d["qtr"] = pd.to_datetime(d["quarter_end"]).dt.to_period("Q").astype(str)
    d["hqla"] = d["hqla_mn"] / 1000
    d["nco"] = d["hqla"] / (d["lcr_pct"] / 100)
    full = pd.period_range("2022Q3", d["qtr"].max(), freq="Q").astype(str)
    return d.set_index("qtr")[["hqla", "nco", "lcr_pct"]].reindex(full).interpolate()


def market() -> pd.DataFrame:
    """Quarter-end par yields (decimals) and NS factors, plus reserve and fed funds rates."""
    y = load_curve()
    F = fit_factors(y)
    q = y.groupby(y.index.asfreq("Q")).last()
    Fq = F.groupby(F.index.asfreq("Q")).last()

    def fred_q(sid):
        df = pd.read_csv(RAW / f"fred_{sid}.csv")
        df.columns = ["d", "v"]
        s = pd.Series(pd.to_numeric(df["v"], errors="coerce").values,
                      index=pd.to_datetime(df["d"])).dropna()
        return s.groupby(s.index.to_period("Q")).last()
    m = pd.DataFrame({"y3m": q["DGS3MO"], "y2": q["DGS2"], "y5": q["DGS5"]}) / 100
    m = m.join(Fq)
    m["ff"] = fred_q("FEDFUNDS") / 100
    m["iorb"] = fred_q("IORB") / 100
    m["res_rate"] = m["iorb"].fillna(m["ff"])     # IORB from 2021-07; fed funds before
    m.index = m.index.astype(str)
    return m


def f1_inputs(mode: str) -> pd.DataFrame:
    f = pd.read_csv(RES / "f1_forecasts_dev.csv")
    if mode == "holdout":
        f = pd.concat([f, pd.read_csv(RES / "f1_forecasts_holdout.csv")])
    f = f[f["h"] == 3].copy()
    for c in "LSC":
        f[f"err_{c}"] = f[f"r_{c}"] - f[f"f_{c}"]
    return f


def f2_inputs(mode: str) -> pd.DataFrame:
    u = pd.read_csv(RES / "f2_usb_predictions_dev.csv")
    if mode == "holdout":
        u = pd.concat([u, pd.read_csv(RES / "f2_usb_predictions_holdout.csv")])
    return u[u["model"] == "GL"].set_index("target_qtr")   # undamped peer tail (report 6.4)


def growth_scenarios(qrow: pd.Series, n: int) -> np.ndarray:
    """Sample deposit growth from the predicted quantiles (5/10/50), linear tail below 5%."""
    q05, q10, q50 = qrow["q0.05"], qrow["q0.1"], qrow["q0.5"]
    u = RNG.uniform(0.0, 0.5, n)                       # only the lower half matters for outflows
    slope = (q10 - q05) / 0.05
    g = np.where(u < 0.05, q05 - (0.05 - u) * slope,
                 np.where(u < 0.10, q05 + (u - 0.05) * slope, q10 + (u - 0.10) * (q50 - q10) / 0.40))
    return g


def rate_scenarios(f0: np.ndarray, centre: np.ndarray, errs: np.ndarray, n: int) -> tuple:
    """Expected and scenario changes in bucket yields from factor forecasts (decimals)."""
    y_now = ns_curve(f0, TAU_B)
    exp_dy = (ns_curve(centre, TAU_B) - y_now) / 100
    pick = errs[RNG.integers(0, len(errs), n)]
    scen = (ns_curve(centre + pick, TAU_B) - y_now) / 100
    return exp_dy, scen


def run(mode: str, tag: str = "") -> None:
    bs, mk = usb_sheet(), market()
    f1, f2 = f1_inputs(mode), f2_inputs(mode)
    first, last = PERIODS[mode]
    dec_q = [str(q) for q in pd.period_range(first, last, freq="Q")]
    lcr = lcr_calibration()

    strategies = ["M0", "M1", "M2", "M3", "M4"]
    s0 = bs.loc[first]
    x_act0 = np.array([s0["cash"], 0.0, s0["afs"] / 3, 2 * s0["afs"] / 3])
    state = {m: {"x": x_act0.copy(), "b": s0["borrow"], "k": 0.0, "eq": s0["equity"]} for m in strategies}
    static_w, static_b = None, None
    log = []

    for t in dec_q:
        b_t, m_t = bs.loc[t], mk.loc[t]
        # Quarter-specific calibration: M0's proxy LCR equals the disclosed LCR.
        hqla_ex = lcr.loc[t, "hqla"] - (b_t["cash"] + b_t["afs"])
        PARAMS["nco_to_dep"] = lcr.loc[t, "nco"] / b_t["dep"]
        t1 = qnext(t)
        if t1 not in bs.index or t1 not in mk.index:
            break
        b_1, m_1 = bs.loc[t1], mk.loc[t1]
        y0 = np.array([m_t["res_rate"], m_t["y3m"], m_t["y2"], m_t["y5"]])
        dy_real = np.array([0.0, m_1["y3m"] - m_t["y3m"], m_1["y2"] - m_t["y2"], m_1["y5"] - m_t["y5"]])
        r_real = bucket_returns(y0, dy_real, m_t["res_rate"])
        f0 = mk.loc[t, ["L", "S", "C"]].values.astype(float)
        origin = str(pd.Period(t, "Q").asfreq("M", "end"))
        hist = f1[f1["target"] <= origin]
        g_scen = growth_scenarios(f2.loc[t1], N_SCEN) if t1 in f2.index else None

        for m in strategies:
            st = state[m]
            pool_fixed = b_t["nf"] + st["eq"]
            info = {"qtr": t, "strategy": m, "status": "ok"}
            if m == "M0":
                x = np.array([b_t["cash"], 0.0, b_t["afs"] / 3, 2 * b_t["afs"] / 3])
                bor, k = b_t["borrow"], 0.0
                tc = float(PARAMS["tc"] @ np.abs(x - st["x"]))
            elif m == "M1" and static_w is not None:
                info["status"] = "held"
                bor = static_b * b_t["assets"]
                x = static_w * (pool_fixed + bor)
                k = 0.0
                tc = float(PARAMS["tc"] @ np.abs(x - st["x"]))
            else:
                if m == "M1":   # static: no forecasts, deterministic +/-200bp and regulatory demand
                    exp_dy = np.zeros(3)
                    scen_dy = np.array([[0.02] * 3, [-0.02] * 3, [0.0] * 3])
                    g = np.full(3, -PARAMS["nco_to_dep"] * 100 * (1 - PARAMS["stress_overlay"]))
                else:
                    model = {"M2": "VAR", "M3": "XGB", "M4": "FWD"}[m]
                    err_model = "RW" if m == "M4" else model
                    errs = hist[hist["model"] == err_model][["err_L", "err_S", "err_C"]].values
                    row = f1[(f1["origin"] == origin) & (f1["model"] == model)]
                    centre = row[["f_L", "f_S", "f_C"]].values[0] if len(row) else f0
                    exp_dy, scen_dy = rate_scenarios(f0, centre, errs, N_SCEN)
                    g = g_scen
                    if g is None:
                        g = np.full(N_SCEN, 0.0)
                # Relaxation ladder, softest first; the regulatory LCR is the last to go.
                cur_loss = float(PARAMS["dur"] @ st["x"]) * PARAMS["basel_shock"] / st["eq"]
                ladder = [
                    ("full", True, {}),
                    ("trade_limit_lifted", True, {"max_trade": 10.0}),
                    ("loss_cap_grandfathered", True,
                     {"max_trade": 10.0, "loss_cap_eq": max(PARAMS["loss_cap_eq"], cur_loss + 1e-6)}),
                    ("no_cvar", False,
                     {"max_trade": 10.0, "loss_cap_eq": max(PARAMS["loss_cap_eq"], cur_loss + 1e-6)}),
                    ("no_cvar_no_lcr", False,
                     {"max_trade": 10.0, "loss_cap_eq": max(PARAMS["loss_cap_eq"], cur_loss + 1e-6),
                      "lcr_min": 0.0}),
                ]
                sol = None
                for name, use_cvar, over in ladder:
                    saved = {kk: PARAMS[kk] for kk in over}
                    PARAMS.update(over)
                    sol = solve(pool_fixed, st["x"], st["eq"], b_t["assets"], b_t["dep"], hqla_ex,
                                y0, m_t["res_rate"], m_t["ff"], np.r_[0.0, exp_dy],
                                np.column_stack([np.zeros(len(scen_dy)), scen_dy]), g, use_cvar=use_cvar)
                    PARAMS.update(saved)
                    if sol["ok"]:
                        info["status"] = name
                        break
                if not sol["ok"]:
                    raise RuntimeError(f"{m} {t}: {sol['msg']}")
                x, bor, k, tc = sol["x"], sol["b"], sol["k"], sol["tc"]
                if m == "M1":
                    static_w, static_b = x / x.sum(), bor / b_t["assets"]

            # C1: identity at decision time, then realise the quarter.
            check_identity(x.sum(), b_t["htm"], b_t["loans"], b_t["oa"], b_t["dep"], bor, b_t["ol"],
                           st["eq"] + (x.sum() - bor - pool_fixed), tol=1e-4)
            pnl = float(r_real @ x) - (m_t["ff"] + PARAMS["borrow_spread"]) * 0.25 * bor \
                - PARAMS["commit_fee"] * 0.25 * k - tc
            lm = liquidity_metrics(x, k, b_t["dep"], hqla_ex)
            log.append({**info, "pool": x.sum(), **{f"x_{n}": v for n, v in zip(BUCKETS, x)},
                        "borrow": bor, "contingent": k, "pnl": pnl, "tc": tc,
                        "pool_ret_pct": 100 * float(r_real @ x) / x.sum(), "equity": st["eq"],
                        "dur_pool": float(PARAMS["dur"] @ x) / x.sum(), **lm})
            st.update({"x": x * (1 + r_real), "b": bor, "k": k, "pnl": pnl})

        # Equity roll: actual equity change, minus the baseline pool P&L, plus each strategy's own.
        pnl0 = [r for r in log if r["qtr"] == t and r["strategy"] == "M0"][0]["pnl"]
        d_rest = (b_1["equity"] - b_t["equity"]) - (1 - PARAMS["tax"]) * pnl0
        for m in strategies:
            st = state[m]
            st["eq"] = st["eq"] + d_rest + (1 - PARAMS["tax"]) * st["pnl"]
            st["x"] = st["x"] * (b_1["nf"] + st["b"] + st["eq"]) / max(st["x"].sum(), 1e-9) \
                if m != "M0" else st["x"]   # deposits flow in/out of the pool pro rata

    df = pd.DataFrame(log)
    df.to_csv(RES / f"bt_log_{mode}{tag}.csv", index=False)
    summarise(df, mode + tag)


def summarise(df: pd.DataFrame, mode: str) -> None:
    out = []
    for m, g in df.groupby("strategy"):
        out.append({
            "strategy": m, "quarters": len(g),
            "cum_pnl_bn": g["pnl"].sum(),
            "mean_pool_ret_pct_q": g["pool_ret_pct"].mean(),
            "worst_q_pnl_bn": g["pnl"].min(),
            "pnl_vol_bn": g["pnl"].std(),
            "min_lcr": g["lcr"].min(), "min_m_star": g["m_star"].min(),
            "avg_borrow_bn": g["borrow"].mean(), "avg_contingent_bn": g["contingent"].mean(),
            "avg_dur": g["dur_pool"].mean(), "total_tc_bn": g["tc"].sum(),
            "relaxed_quarters": int((~g["status"].isin(["ok", "full", "held"])).sum()),
            "lcr_or_cvar_dropped": int(g["status"].isin(["no_cvar", "no_cvar_no_lcr"]).sum()),
            "final_equity_bn": g["equity"].iloc[-1],
        })
    s = pd.DataFrame(out)
    s.to_csv(RES / f"bt_summary_{mode}.csv", index=False)
    print(s.round(3).to_string(index=False))


if __name__ == "__main__":
    # Optional overrides for sensitivity runs, e.g.  python src/backtest.py dev stress_overlay=1.0
    mode = sys.argv[1] if len(sys.argv) > 1 else "dev"
    tag = ""
    for arg in sys.argv[2:]:
        k, v = arg.split("=")
        PARAMS[k] = float(v)
        tag += f"_{k}{v}"
    run(mode, tag)
