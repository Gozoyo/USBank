"""Strategy backtest (layer 2), version 3: do the forecasts improve USB's balance-sheet decisions?

Run:  python src/backtest.py dev       # decisions 2022Q3..2025Q3, realised 2022Q4..2025Q4
      python src/backtest.py holdout   # decisions 2025Q4..2026Q2, realised 2026Q1..2026Q3
      python src/backtest.py dev c_min_dep=0.02   # PARAMS overrides for sensitivity (tagged output)

Strategy design: each strategy answers one question (factorial, not a menu).
  M0          what USB actually did (actual cash, AFS split by its MBS/Treasury mix, actual
              secured borrowing and pledged securities)                          benchmark
  M1          the same LP solved once at the first date, weights then held        value of rolling
  VAR-LIN     F1 VAR x F2 linear, rate-linked deposit stress                      MAIN
  XGB-LIN     F1 XGBoost instead of VAR                                           value of ML in F1
  VAR-XGB     F2 quantile XGBoost instead of linear                               value of ML in F2
  XGB-XGB     both ML                                                             interaction
  VAR-LIN-0   as MAIN, but deposit stress does not react to the rate scenario     value of F1->F2 link
  FWD-LIN     market forward curve centre + random-walk errors (industry baseline) appendix

Scenario set (the "for all s" of the survival constraint), built at every decision date:
  5 F1 scenarios: model centre, centre +/- the 5%/95% historical error of the level factor,
                  and of the slope factor
  6 BCBS IRRBB shocks applied to today's curve
  For each s, deposit stress = F2 conditional 5% quantile given that scenario's change in the
  3m and 10y yields, so rates and deposit outflows move together. Liquidity demand over the
  90-day horizon D(s) = deposit outflow(s) + non-deposit stressed outflows from USB's LCR
  disclosure (derivatives/collateral, credit and liquidity facilities, other contractual and
  contingent, maturing unsecured debt). Deposit run-off rows of the LCR are NOT added again.

Publication lag: decision at t uses USB's LCR disclosure for t-1 (released ~45 days after
quarter end); F2 trains only on targets <= t-1 (peer Call Reports lag). The 2022Q3 decision has
no earlier disclosure in the data and uses 2022Q3 (flagged in the log).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

sys.path.insert(0, str(Path(__file__).resolve().parent))
from periods import PERIODS as TIMELINE  # noqa: E402
from alm import (BUCKETS, cash_by_node, IRRBB_NAMES, PARAMS, hqla_split, lcr_levels, check_identity, irrbb_scenarios,  # noqa: E402
                 cet1_shock_loss, execute_liquidity, ledger_step, lcr, price_loss, solve, survival_value, swap_value)
from alm_mp import solve_mp  # noqa: E402
from f1_rates import fit_factors, load_curve, ns_curve  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
USB = 6548
TAU_M = np.array([3, 24, 60, 84])           # bucket maturities in months (bill, 2y, 5y, MBS)
# Decision periods: Test A (oos), Validation (dev), Test B (holdout), Forward test (src/periods.py).
PERIODS = {k: (p.start, p.end) for k, p in TIMELINE.items()}
STRATS = {  # name: (F1 centre model, F1 error model, F2 model, rate-linked deposit stress)
    "VAR-XGB": ("VAR", "VAR", "XGB", True),      # MAIN (dev selection: F1 VAR > XGB; F2 XGB > LIN)
    "XGB-XGB": ("XGB", "XGB", "XGB", True), "VAR-LIN": ("VAR", "VAR", "LIN", True),
    "XGB-LIN": ("XGB", "XGB", "LIN", True), "VAR-XGB-0": ("VAR", "VAR", "XGB", False),
    "FWD-XGB": ("FWD", "RW", "XGB", True),
    "VAR-XGB-MP": ("VAR", "VAR", "XGB", True),   # same inputs, multi-period C2 (alm_mp, v6)
    "VAR-XGB-MP-CF": ("VAR", "VAR", "XGB", True),  # multi-period C2 + all three layers (v7 MAIN)
    "VAR-XGB-CF": ("VAR", "VAR", "XGB", True),   # + payment-node cash-flow layer (v7 main)
    "VAR-XGB-MP-CF-TR": ("VAR", "VAR", "XGB", True),  # v7 MAIN + every bucket's pool share within
                                                      # track_band of USB's actual share (M0)
    "DED": ("VAR", "VAR", "XGB", True),          # + bond dedication of the stressed demand (v6)
    "IMM": ("VAR", "VAR", "XGB", True),          # + duration immunization of the book (v6)
}
ORDER = ["M0", "M1"] + list(STRATS) + ["M0-H"]
# M0-H: USB's actual book plus its disclosed pay-fixed fair-value-hedge swaps (10-K derivatives
# note, pay fixed/receive floating fair-value-hedge notional at Dec 31, $bn), modelled as 5y
# payer swaps. 10-Ks FY2014-FY2024: 2014-2019 none (fair value hedges covered fixed-rate debt
# only); 2020 0.1; 2021 16.65; 2022 5.542; 2023 24.139; 2024 29.739. From 2025 quarterly
# (10-Qs and FY2025 10-K). Interpolated linearly between dates; held flat after the last one.
USB_PAYFIX = {"2019Q4": 0.0, "2020Q4": 0.100, "2021Q4": 16.650, "2022Q4": 5.542, "2023Q4": 24.139,
              "2024Q4": 29.739, "2025Q1": 28.279, "2025Q2": 28.364, "2025Q3": 26.614,
              "2025Q4": 25.154, "2026Q1": 24.270, "2026Q2": 23.270, "2026Q3": 25.917}


def usb_payfix(t: str) -> float:
    ks = sorted(USB_PAYFIX)
    if t < ks[0]:
        return 0.0
    if t >= ks[-1]:
        return USB_PAYFIX[ks[-1]]
    i = max(j for j, k in enumerate(ks) if k <= t)
    a, b = ks[i], ks[i + 1]
    w = (pd.Period(t, "Q") - pd.Period(a, "Q")).n / (pd.Period(b, "Q") - pd.Period(a, "Q")).n
    return (1 - w) * USB_PAYFIX[a] + w * USB_PAYFIX[b]
# v5 switches (CLI key=value overrides; defaults = v5 main configuration)
PARAMS.update({"exec_on": 1.0,          # Liquidity Execution Module on (0 = v4 ledger)
               "shrink": -1.0,          # F1 shrinkage lambda; -1 = real-time combination weight
               "lcr_lag": 1.0,          # quarters between LCR disclosure and decision
               "lcr_proxy_mult": 1.0,   # scale of the frozen pre-2022Q3 outflow rates
               "lcr_proxy_avg": 0.0})   # 1 = proxy with the 2022Q3-2025Q4 average, not 2022Q3


def qnext(q: str, n: int = 1) -> str:
    return str(pd.Period(q, "Q") + n)


# ---------------------------------------------------------------- data
def usb_sheet() -> pd.DataFrame:
    p = pd.read_csv(RAW / "fdic_panel.csv")
    p = p[p["CERT"] == USB].copy()
    x = pd.read_csv(RAW / "usb_extra.csv")[["REPDTE", "LNRERES", "RWAJT", "RBCT1C", "SCPLEDGE",
                                            "SCGNM", "SCGTY"]]
    p = p.merge(x, on="REPDTE", how="left")
    p["qtr"] = pd.to_datetime(p["REPDTE"].astype(str)).dt.to_period("Q").astype(str)
    k = 1e6  # thousands -> $bn
    s = pd.DataFrame({"qtr": p["qtr"].values})
    s["assets"] = p["ASSET"].values / k
    s["dep"] = p["DEP"].values / k
    s["cash"] = p["CHBAL"].values / k
    s["afs"] = p["SCAF"].values / k
    s["htm"] = (p["SC"] - p["SCAF"]).values / k
    s["mbs_share"] = (p["SCMTGBK"] / p["SC"]).values
    # Ginnie Mae share of agency MBS pass-throughs (Level 1 HQLA); agency CMOs assumed alike
    s["gnma_share"] = (p["SCGNM"] / p["SCGTY"]).fillna(0).clip(0, 1).values
    s["pledged_afs"] = (p["SCPLEDGE"] * p["SCAF"] / p["SC"]).values / k
    s["loans"] = p["LNLSGR2"].values / k
    s["equity"] = p["EQTOT"].values / k
    s["borrow"] = (p["OTHBFHLB"].fillna(0) + p["FREPP"].fillna(0)).values / k   # secured
    s["oa"] = s["assets"] - s["cash"] - p["SC"].values / k - s["loans"]
    s["ol"] = s["assets"] - s["equity"] - s["dep"] - s["borrow"]   # incl. unsecured debt
    s["nf"] = s["dep"] + s["ol"] - s["htm"] - s["loans"] - s["oa"]
    s["lendable"] = PARAMS["loan_lendable"] * p["LNRERES"].values / k
    s["rwa"] = p["RWAJT"].values / k
    s["cet1"] = p["RBCT1C"].values / k
    return s.set_index("qtr").sort_index()


def m0_holdings(b: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Actual cash and AFS, AFS split by USB's securities mix (MBS share from the Call Report);
    the Treasury part is split 1/3 2y, 2/3 5y (assumption). Pledged AFS pro rata."""
    mbs = b["afs"] * b["mbs_share"]
    tsy = b["afs"] - mbs
    x = np.array([b["cash"], 0.0, tsy / 3, 2 * tsy / 3, mbs])
    e = np.r_[0.0, x[1:] * min(1.0, b["pledged_afs"] / max(b["afs"], 1e-9))]
    return x, e


def lcr_rows() -> pd.DataFrame:
    """USB LCR disclosure (holding company, quarterly averages) turned into rates per $ of its
    own deposit base, so they can be applied to USBNA's quarter-end deposits (entity and timing
    mismatch handled by ratios instead of dollar amounts)."""
    d = pd.read_csv(RAW / "usb_lcr_rows.csv")
    d["qtr"] = pd.to_datetime(d["quarter_end"]).dt.to_period("Q").astype(str)
    base = (d["row_5_unweighted"] + d["row_10_unweighted"] + d["row_11_unweighted"]) / 1e3
    out = pd.DataFrame({"qtr": d["qtr"], "dep_base": base})
    out["hqla_rate"] = d["row_1_weighted"] / 1e3 / base
    out["l2_rate"] = (d["row_3_weighted"] + d["row_4_weighted"]) / 1e3 / base   # Level 2A + 2B
    out["nco_rate"] = d["row_34_weighted"] / 1e3 / base
    nondep = d[[f"row_{r}_weighted" for r in (12, 15, 16, 17, 18)]].sum(axis=1) / 1e3
    out["nondep_rate"] = nondep / base
    out["dep_runoff_rate"] = (d["row_5_weighted"] + d["row_10_weighted"] + d["row_11_weighted"]) / 1e3 / base
    full = pd.period_range("2022Q3", out["qtr"].max(), freq="Q").astype(str)
    # a missing disclosure (2023Q3) carries the last published one forward: no look-ahead
    out = out.set_index("qtr").reindex(full).ffill()
    # Before 2022Q3 the rows are not in our data: the earliest disclosure's RATES (per $ of
    # deposits) are held constant (frozen proxy, flagged lag_ok=False in the log).
    early = pd.period_range("2005Q1", "2022Q2", freq="Q").astype(str)
    proxy = out.loc[:"2025Q4"].mean() if PARAMS["lcr_proxy_avg"] else out.iloc[0]
    proxy = proxy.copy()
    for c in ["nco_rate", "nondep_rate", "dep_runoff_rate"]:
        proxy[c] *= PARAMS["lcr_proxy_mult"]
    pre = pd.DataFrame([proxy.values] * len(early), index=early, columns=out.columns)
    return pd.concat([pre, out])


def l2_share(x: np.ndarray, e: np.ndarray, hqla_ex: float, hqla_ex_l1: float, gnma: float) -> float:
    """Level 2 share of HQLA before the 40% cap is applied (a value above 0.40 is capped)."""
    l1, l2 = lcr_levels(x, e, hqla_ex, hqla_ex_l1, gnma)
    return l2 / (l1 + l2)


def calibration(t: str, bs: pd.DataFrame, L: pd.DataFrame) -> dict:
    """LCR inputs for a decision at t, from the disclosure of t-1 (publication lag)."""
    tl = qnext(t, -int(PARAMS["lcr_lag"]))
    lag_ok = tl >= "2022Q3"                      # an actual (lagged) disclosure exists
    if tl not in bs.index or tl not in L.index:
        tl = t
    r, b_l, b_t = L.loc[tl], bs.loc[tl], bs.loc[t]
    x_l, e_l = m0_holdings(b_l)
    w1, w2 = hqla_split(b_l["gnma_share"])
    pool_hqla = float((x_l - e_l) @ (w1 + w2))
    hqla_ex_l = r["hqla_rate"] * b_l["dep"] - pool_hqla        # HQLA outside the pool (HTM etc.)
    # Level 2 part of it: USB's disclosed Level 2 HQLA minus the pool's Level 2 (agency MBS)
    pool_l2 = float((x_l - e_l) @ w2)
    ex_l2_l = float(np.clip(r["l2_rate"] * b_l["dep"] - pool_l2, 0.0, max(hqla_ex_l, 0.0)))
    scale = b_t["htm"] / b_l["htm"] if b_l["htm"] > 1e-6 else 0.0
    return {"nco": r["nco_rate"] * b_t["dep"], "nondep": r["nondep_rate"] * b_t["dep"],
            # HQLA outside the pool scales with HTM; USB had no HTM 2019Q4-2021Q3 (reclassified)
            "hqla_ex": max(0.0, hqla_ex_l * scale),
            "hqla_ex_l1": max(0.0, (hqla_ex_l - ex_l2_l) * scale),
            "gnma_share": b_t["gnma_share"],
            "lag_ok": lag_ok,
            "calib_qtr": tl}


def market() -> pd.DataFrame:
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
    m = pd.DataFrame({"y3m": q["DGS3MO"], "y2": q["DGS2"], "y5": q["DGS5"], "y7": q["DGS7"]}) / 100
    m["ymbs"] = fred_q("MORTGAGE30US") / 100 + PARAMS["mbs_spread"]
    m = m.join(Fq)
    m["ff"] = fred_q("DFF") / 100          # quarter-end effective fed funds (daily series)
    ior = pd.concat([fred_q("IOER"), fred_q("IORB")]).groupby(level=0).last()   # IOER until 2021Q2
    m["res_rate"] = (ior / 100).reindex(m.index).fillna(m["ff"])
    m.index = m.index.astype(str)
    return m


def f1_inputs(mode: str) -> pd.DataFrame:
    f = pd.read_csv(RES / "f1_forecasts_dev.csv")
    if mode in ("holdout", "forward"):
        f = pd.concat([f, pd.read_csv(RES / "f1_forecasts_holdout.csv")])
    if mode == "forward":
        f = pd.concat([f, pd.read_csv(RES / "f1_forecasts_forward.csv")])
    f = f[f["h"] == 3].copy()
    for c in "LSC":
        f[f"err_{c}"] = f[f"r_{c}"] - f[f"f_{c}"]
    return f


class DepositGrid:
    """F2 conditional quantiles for USB on a (d3m, d10) grid, by model and target quarter."""

    def __init__(self, mode: str):
        g = pd.read_csv(RES / "f2c_usb_grid_dev.csv")
        if mode in ("holdout", "forward"):
            g = pd.concat([g, pd.read_csv(RES / "f2c_usb_grid_holdout.csv")])
        if mode == "forward":
            g = pd.concat([g, pd.read_csv(RES / "f2c_usb_grid_forward.csv")])
        self.f = {}
        for (m, tq), h in g.groupby(["model", "target_qtr"]):
            a3, a10 = np.sort(h["d3m"].unique()), np.sort(h["d10"].unique())
            h = h.sort_values(["d3m", "d10"])
            self.f[(m, tq)] = {t: RegularGridInterpolator(
                (a3, a10), h[f"q{t}"].values.reshape(len(a3), len(a10)), bounds_error=False,
                fill_value=None) for t in (0.05, 0.1, 0.5)}

    def q(self, model: str, tq: str, d3m: float, d10: float, tau: float) -> float:
        return float(self.f[(model, tq)][tau]([[d3m, d10]])[0])


def cet1_hit(x: np.ndarray, rwa: float) -> float:
    return float((1 - PARAMS["tax"]) * (price_loss(irrbb_scenarios()) @ x).max()) / rwa


# ---------------------------------------------------------------- scenarios
def scenario_set(t: str, f0: np.ndarray, f1: pd.DataFrame, f1m: str, errm: str, f2m: str,
                 link: bool, grid: DepositGrid, dep: float, nondep: float) -> dict:
    origin = str(pd.Period(t, "Q").asfreq("M", "end"))
    row = f1[(f1["origin"] == origin) & (f1["model"] == f1m)]
    centre = row[["f_L", "f_S", "f_C"]].values[0] if len(row) else f0
    lam = shrink_weights(f1, f1m, origin)
    centre = f0 + lam * (centre - f0)            # y_used = (1 - lambda) y_current + lambda y_model
    past = f1[(f1["target"] <= origin) & (f1["model"] == errm)]
    E = past[["err_L", "err_S", "err_C"]].values
    if errm == f1m and f1m != "RW":              # errors of the SHRUNK forecast, real time
        rw = f1[(f1["target"] <= origin) & (f1["model"] == "RW")].set_index("origin")
        pm = past.set_index("origin").reindex(rw.index).dropna(subset=["f_L"])
        rw = rw.loc[pm.index]
        E = np.column_stack([(rw[f"r_{c}"] - rw[f"f_{c}"]) - lam[j] * (pm[f"f_{c}"] - rw[f"f_{c}"])
                             for j, c in enumerate("LSC")])
    qL, qS = np.quantile(E[:, 0], [0.05, 0.95]), np.quantile(E[:, 1], [0.05, 0.95])
    fan = [centre, centre + [qL[0], 0, 0], centre + [qL[1], 0, 0],
           centre + [0, qS[0], 0], centre + [0, qS[1], 0]]
    names = ["f1_centre", "f1_level_lo", "f1_level_hi", "f1_slope_lo", "f1_slope_hi"] + IRRBB_NAMES
    now = ns_curve(f0, TAU_M)
    dy = [np.r_[0.0, (ns_curve(c, TAU_M) - now) / 100] for c in fan]
    key = [(ns_curve(c, [3])[0] - ns_curve(f0, [3])[0], ns_curve(c, [120])[0] - ns_curve(f0, [120])[0])
           for c in fan]
    dy += list(irrbb_scenarios())
    key += [tuple(k) for k in irrbb_scenarios(np.array([0.25, 10.0])) * 100]
    tq = qnext(t)
    key_dep = key if link else [key[0]] * len(key)   # no link: deposit stress fixed at F1 centre
    gq = np.array([grid.q(f2m, tq, a, b, PARAMS["dep_tau"]) for a, b in key_dep])
    demand = np.maximum(0.0, -gq / 100) * dep + nondep
    return {"exp_dy": dy[0], "scen_dy": np.array(dy), "demand": demand, "g_q": gq, "names": names,
            "key": key, "lam": lam}


def shrink_weights(f1: pd.DataFrame, f1m: str, origin: str) -> np.ndarray:
    """Forecast shrinkage toward 'no change' (random walk), one lambda per NS factor.
    Fixed lambda if PARAMS['shrink'] >= 0. Otherwise the real-time combination weight
    lambda_k = clip( sum d*e / sum d^2, 0, 1 ), d = model - RW forecast change, e = realised - RW,
    over forecasts whose target is <= the decision date (no look-ahead; the backtest P&L is
    never used to pick lambda)."""
    if f1m in ("RW", "FWD"):
        return np.ones(3)
    if PARAMS["shrink"] >= 0:
        return np.full(3, PARAMS["shrink"])
    m = f1[(f1["target"] <= origin) & (f1["model"] == f1m)].set_index("origin")
    rw = f1[(f1["target"] <= origin) & (f1["model"] == "RW")].set_index("origin")
    j = m.index.intersection(rw.index)
    if len(j) < 12:
        return np.full(3, 0.5)
    lam = []
    for c in "LSC":
        d = (m.loc[j, f"f_{c}"] - rw.loc[j, f"f_{c}"]).values
        e = (rw.loc[j, f"r_{c}"] - rw.loc[j, f"f_{c}"]).values
        lam.append(float(np.clip((d * e).sum() / max((d * d).sum(), 1e-12), 0, 1)))
    return np.array(lam)


HIST_WORST_DEP = 4.08   # USB's worst quarterly deposit outflow in the data (2022Q4), %


def common_cash_nodes(x, e, k, h, dep, nondep) -> dict:
    """Payment-node margins on the common yardstick (six IRRBB shocks, USB's worst quarterly
    deposit outflow + LCR non-deposit outflows), worst over shocks, net of C_min ($bn)."""
    d = HIST_WORST_DEP / 100 * dep + nondep
    m = [cash_by_node(x, e, k, dy, d, h) for dy in irrbb_scenarios()]
    return {n: min(z[n] for z in m) - PARAMS["c_min_dep"] * dep for n in m[0]}


def common_stress(x, e, k, h, dep, nondep) -> float:
    """Model-independent yardstick, identical for every strategy: the six IRRBB shocks, each with
    USB's worst historical quarterly deposit outflow plus the LCR non-deposit outflows.
    Returns the worst 90-day survival margin net of C_min ($bn)."""
    d = HIST_WORST_DEP / 100 * dep + nondep
    return min(survival_value(x, e, k, dy, d, h) for dy in irrbb_scenarios()) - PARAMS["c_min_dep"] * dep


# ---------------------------------------------------------------- run
def run(mode: str, tag: str = "") -> None:
    bs, mk, L = usb_sheet(), market(), lcr_rows()
    f1, grid = f1_inputs(mode), DepositGrid(mode)
    first, last = PERIODS[mode]
    dec_q = [str(q) for q in pd.period_range(first, last, freq="Q")]
    x0, e0 = m0_holdings(bs.loc[first])
    # Same risk budget as the bank: unless set explicitly, the CET1 hit cap equals USB's own
    # worst-IRRBB after-tax AOCI exposure at the first decision date.
    if PARAMS.get("cet1_hit_cap_explicit", 0) == 0:
        PARAMS["cet1_hit_cap"] = cet1_shock_loss(x0) / bs.loc[first, "rwa"]
    st = {m: {"x": x0.copy(), "e": e0.copy(), "aoci": np.zeros(5), "b": bs.loc[first, "borrow"],
              "k": 0.0, "h": 0.0, "eq": bs.loc[first, "equity"], "earn_gap": 0.0} for m in ORDER}
    static = None
    log = []

    for t in dec_q:
        t1 = qnext(t)
        realise = t1 in bs.index and t1 in mk.index
        if not realise and mode != "forward":
            break
        b_t, m_t = bs.loc[t], mk.loc[t]
        b_1 = bs.loc[t1] if realise else b_t
        m_1 = mk.loc[t1] if realise else m_t
        cal = calibration(t, bs, L)
        y0 = np.array([m_t["res_rate"], m_t["y3m"], m_t["y2"], m_t["y5"], m_t["ymbs"]])
        dy_real = np.array([0.0, m_1["y3m"] - m_t["y3m"], m_1["y2"] - m_t["y2"],
                            m_1["y5"] - m_t["y5"], m_1["ymbs"] - m_t["ymbs"]])
        f0 = m_t[["L", "S", "C"]].values.astype(float)
        base = {"y0": y0, "res_rate": m_t["res_rate"], "ff": m_t["ff"], "nco": cal["nco"],
                "hqla_ex": cal["hqla_ex"], "hqla_ex_l1": cal["hqla_ex_l1"], "gnma_share": cal["gnma_share"],
                "lendable": b_t["lendable"], "rwa": b_t["rwa"],
                "dep": b_t["dep"]}
        d_nf = b_1["nf"] - b_t["nf"]
        results = {}
        if not realise:
            print(f"forward: {t} decisions recorded; outcome quarter {t1} not yet published")
        for m in ORDER:
            s = st[m]
            info = {"qtr": t, "strategy": m, "status": "ok", "lag_ok": cal["lag_ok"]}
            x_prev = s["x"]
            sc = None
            if m in ("M0", "M0-H") or (m == "M1" and static is not None):
                if m in ("M0", "M0-H"):
                    x, e = m0_holdings(b_t)
                    b, k, h = b_t["borrow"], 0.0, (usb_payfix(t) if m == "M0-H" else 0.0)
                    if m == "M0-H":                  # accumulated swap P&L sits in reserves
                        x = x.copy(); x[0] += s["eq"] - st["M0"]["eq"]
                else:
                    info["status"] = "held"
                    b = static["b_ratio"] * b_t["assets"]
                    x = static["w"] * (b_t["nf"] + s["eq"] + b)
                    e = static["e_ratio"] * x
                    k = static["k_ratio"] * b_t["assets"]
                    h = static["h_ratio"] * b_t["assets"]
                trade = x[1:] - x_prev[1:]
                tc = float(PARAMS["tc"][1:] @ np.abs(trade))
                sell = np.maximum(-trade, 0)
            else:
                f1m, errm, f2m, link = STRATS["VAR-XGB" if m == "M1" else m]
                sc = scenario_set(t, f0, f1, f1m, errm, f2m, link, grid, b_t["dep"], cal["nondep"])
                inp = dict(base, pool_fixed=b_t["nf"] + s["eq"], x_prev=x_prev,
                           exp_dy=sc["exp_dy"], scen_dy=sc["scen_dy"], scen_demand=sc["demand"])
                if "-MP" in m:
                    inp.update(eq=s["eq"], cet1=b_t["cet1"] + s["earn_gap"],
                               mbs_ref=m0_holdings(b_t)[0][4], cf_nodes=float("-CF" in m))
                    if m.endswith("-TR"):
                        x_usb = m0_holdings(b_t)[0]
                        inp["w_ref"] = x_usb / x_usb.sum()
                    sol = solve_mp(inp)
                    sp = solve(inp)                  # value of planning vs the one-quarter LP
                    fx = solve_mp(dict(inp, fix0=sp)) if sp["ok"] else {"ok": False}
                    if sol["phase"] == 1 and fx.get("ok") and fx["phase"] == 1:
                        info["mp_value_bn"] = sol["plan_value"] - fx["plan_value"]
                        info["mp_dx_bn"] = float(np.abs(sol["x"] - sp["x"]).sum() / 2)
                else:
                    sol = solve(dict(inp, dedicate=m == "DED", immunize=m == "IMM",
                                         **({"cf_nodes": 1.0} if m == "VAR-XGB-CF" else {})))
                if not sol["ok"]:
                    raise RuntimeError(f"{m} {t}: {sol['msg']}")
                x, e, b, k, tc, sell = sol["x"], sol["e"], sol["b"], sol["k"], sol["tc"], sol["sell"]
                h = sol["h"]
                info["status"] = sol["status"]
                for tau, pl in enumerate(sol.get("plan", [])):      # C2-MP: the H-quarter plan
                    info.update({f"plan{tau}_pnl": pl["pnl"], f"plan{tau}_equity": pl["E"],
                                 f"plan{tau}_mbs": pl["x"][4], f"plan{tau}_res": pl["x"][0],
                                 f"plan{tau}_swap": pl["h"], f"plan{tau}_borrow": pl["b"]})
                info.update({f"lam_{c}": v for c, v in zip("LSC", sc["lam"])})
                for cn, a in sol["attrib"].items():
                    info.update({f"att_{cn}_slack": a["slack"], f"att_{cn}_shadow": a["shadow"],
                                 f"att_{cn}_bind": a["binding"]})
                info.update({f"slack_{kk}": v for kk, v in sol["slack"].items()})
                if m == "M1":
                    static = {"w": x / x.sum(), "b_ratio": b / b_t["assets"],
                              "e_ratio": np.divide(e, x, out=np.zeros(5), where=x > 1e-9),
                              "k_ratio": k / b_t["assets"], "h_ratio": h / b_t["assets"]}
            sell_frac = np.r_[0.0, np.clip(np.divide(sell, x_prev[1:], out=np.zeros(4),
                                                     where=x_prev[1:] > 1e-9), 0, 1)]
            check_identity(x.sum(), b_t["htm"], b_t["loans"], b_t["oa"], b_t["dep"], b, b_t["ol"],
                           s["eq"], tol=1e-4)
            # Liquidity at the decision date (common yardsticks, same for every strategy).
            info.update({
                "lcr": lcr(x, e, cal["hqla_ex"], cal["nco"], cal["hqla_ex_l1"], cal["gnma_share"]),
                "lcr_uncapped": sum(lcr_levels(x, e, cal["hqla_ex"], cal["hqla_ex_l1"],
                                               cal["gnma_share"])) / cal["nco"],
                "hqla_l2_share": l2_share(x, e, cal["hqla_ex"], cal["hqla_ex_l1"], cal["gnma_share"]),
                "survival_margin": common_stress(x, e, k, h, b_t["dep"], cal["nondep"]),
                "swap_notional": h,
                **{f"cash_node_d{n}": v for n, v in common_cash_nodes(x, e, k, h, b_t["dep"],
                                                                      cal["nondep"]).items()},
                "pool": x.sum(), **{f"x_{n}": v for n, v in zip(BUCKETS, x)},
                "encumbered": e.sum(), "borrow": b, "contingent": k,
                "collateral_room": b_t["lendable"] + float((1 - PARAMS["repo_haircut"]) @ e) - b - k,
                "dur_pool": float(PARAMS["dur"] @ x) / x.sum(),
                "cet1_hit_irrbb_bp": 1e4 * cet1_shock_loss(x, h) / b_t["rwa"],
                "cet1_dec_bn": b_t["cet1"] + s["earn_gap"],
                "cet1_post_shock_pct": 100 * (b_t["cet1"] + s["earn_gap"] - cet1_shock_loss(x, h))
                / (b_t["rwa"] + PARAMS["rw"][4] * (x[4] - m0_holdings(b_t)[0][4]))})
            if sc is not None:
                info["min_dep_q05"] = float(sc["g_q"].min())
                info["max_demand"] = float(sc["demand"].max())
            results[m] = {"x": x, "e": e, "b": b, "k": k, "h": h, "tc": tc, "sell_frac": sell_frac,
                          "info": info}

        if not realise:                      # forward test: decisions only, outcome pending
            for m in ORDER:
                log.append({**results[m]["info"], "pnl": np.nan, "outcome": "pending"})
            break
        # Realise the quarter: M0 first (it defines the bank's other equity changes).
        r0 = results["M0"]
        led0 = ledger_step(r0["x"], st["M0"]["aoci"], r0["b"], 0.0, r0["sell_frac"], r0["tc"], y0,
                           dy_real, m_t["res_rate"], m_t["ff"], d_nf, 0.0)
        d_rest = (b_1["equity"] - b_t["equity"]) - (1 - PARAMS["tax"]) * led0["pnl"]
        earn0 = (1 - PARAMS["tax"]) * (led0["nii"] + led0["realised"] - r0["tc"])
        for m in ORDER:
            r, s = results[m], st[m]
            led = ledger_step(r["x"], s["aoci"], r["b"], r["k"], r["sell_frac"], r["tc"], y0, dy_real,
                              m_t["res_rate"], m_t["ff"], d_nf, d_rest, r["h"])
            res_pre = led["x"][0]
            ex = {"cost": 0.0, "realised": 0.0, "b": r["b"], "shortfall": 0.0, "raised": 0.0,
                  "trough": r["x"][0] + sum(v for v in led["flows"].values() if v < 0), "acts": {}}
            if PARAMS["exec_on"]:
                ex = execute_liquidity(led["x"], led["aoci"], r["b"], r["k"], led["flows"], r["x"][0],
                                       b_t["lendable"], m_t["ff"])
                led["x"], led["aoci"] = ex["x"], ex["aoci"]
                led["pnl"] -= ex["cost"]
                led["realised"] += ex["realised"]
            eq_next = s["eq"] + d_rest + (1 - PARAMS["tax"]) * led["pnl"]
            gap = led["x"].sum() - ex["b"] - (b_1["nf"] + eq_next)          # stock-flow check
            assert abs(gap) < 1e-6, f"{m} {t}: ledger gap {gap}"
            earn = (1 - PARAMS["tax"]) * (led["nii"] + led["realised"] - r["tc"] - ex["cost"])
            s["earn_gap"] += earn - earn0
            cet1_ex = b_1["cet1"] + s["earn_gap"]
            aoci_at = (1 - PARAMS["tax"]) * led["aoci"].sum()
            rwa = b_1["rwa"] + float(PARAMS["rw"] @ (led["x"] - led0["x"]))
            log.append({**r["info"], "pnl": led["pnl"], "nii": led["nii"], "realised_gain": led["realised"],
                        "d_aoci": led["d_aoci"], "tc": r["tc"], "equity": s["eq"],
                        "cet1_ex_aoci_pct": 100 * cet1_ex / rwa,
                        "cet1_incl_aoci_pct": 100 * (cet1_ex + aoci_at) / rwa,
                        "reserves_end": led["x"][0], "reserves_end_pre_exec": res_pre,
                        "cash_trough_pre_exec": ex["trough"], "exec_raised": ex["raised"],
                        "exec_cost": ex["cost"], "exec_shortfall": ex["shortfall"],
                        **{f"exec_{kk}": v for kk, v in ex["acts"].items()},
                        **{f"flow_{kk}": v for kk, v in led["flows"].items()}})
            s.update({"x": led["x"], "e": r["e"], "aoci": led["aoci"], "b": ex["b"], "k": r["k"],
                      "eq": eq_next})

    df = pd.DataFrame(log)
    out_dir(tag).mkdir(exist_ok=True)
    df.to_csv(out_dir(tag) / f"bt_log_{mode}{tag}.csv", index=False)
    if mode != "forward":
        summarise(df, mode + tag)


def summarise(df: pd.DataFrame, mode: str) -> None:
    out = []
    for m in ORDER:
        g = df[df["strategy"] == m]
        if g.empty:
            continue
        hard = g.get("slack_lcr", pd.Series(0.0, index=g.index)).fillna(0) \
            + g.get("slack_survival", pd.Series(0.0, index=g.index)).fillna(0)
        out.append({
            "strategy": m, "quarters": len(g), "cum_pnl_bn": g["pnl"].sum(),
            "cum_nii_bn": g["nii"].sum(), "pnl_vol_bn": g["pnl"].std(), "worst_q_pnl_bn": g["pnl"].min(),
            "min_lcr": g["lcr"].min(), "min_survival_margin_bn": g["survival_margin"].min(),
            "min_reserves_end_bn": g["reserves_end"].min(),
            "min_cash_trough_pre_exec_bn": g["cash_trough_pre_exec"].min(),
            "exec_q": int((g["exec_raised"] > 1e-9).sum()), "exec_raised_bn": g["exec_raised"].sum(),
            "exec_cost_mn": 1e3 * g["exec_cost"].sum(),
            "exec_unresolved_bn": g["exec_shortfall"].sum(),
            "min_cet1_ex_aoci_pct": g["cet1_ex_aoci_pct"].min(),
            "min_cet1_incl_aoci_pct": g["cet1_incl_aoci_pct"].min(),
            "max_cet1_hit_bp": g["cet1_hit_irrbb_bp"].max(),
            "avg_mbs_bn": g["x_mbs"].mean(), "avg_dur": g["dur_pool"].mean(),
            "avg_borrow_bn": g["borrow"].mean(), "avg_contingent_bn": g["contingent"].mean(),
            "avg_encumbered_bn": g["encumbered"].mean(), "avg_swap_bn": g["swap_notional"].mean(),
            "hard_breach_q": int((g["status"] == "HARD_BREACH").sum()),
            "lcr_below_min_q": int((g["lcr"] < PARAMS["lcr_min"] - 1e-6).sum()),
            "limit_exceeded_q": int((g["status"] == "limit_exceeded").sum()),
            "hard_shortfall_bn": float(hard.sum()),
        })
    s = pd.DataFrame(out)
    s.to_csv(out_dir(mode if "_" in mode else "") / f"bt_summary_{mode}.csv", index=False)
    print(s.round(3).to_string(index=False))


def out_dir(tag: str) -> Path:
    """Main runs go to results/; tagged sensitivity runs to results/runs/."""
    return RES / "runs" if tag else RES


def apply_override(k: str, v: float) -> None:
    """key=value override; *_mult keys scale array parameters (robustness checks)."""
    if k == "tc_mult":
        PARAMS["tc"] = PARAMS["tc"] * v
    elif k == "mbs_dur_mult":                   # MBS duration and (negative) convexity together
        PARAMS["dur"] = PARAMS["dur"].copy(); PARAMS["cvx"] = PARAMS["cvx"].copy()
        PARAMS["dur"][4] *= v; PARAMS["cvx"][4] *= v
    else:
        PARAMS[k] = v


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "dev"
    tag = ""
    for arg in sys.argv[2:]:
        k, v = arg.split("=")
        apply_override(k, float(v))
        if k == "cet1_hit_cap":
            PARAMS["cet1_hit_cap_explicit"] = 1
        tag += f"_{k}{v}"
    run(mode, tag)
