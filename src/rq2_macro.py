"""RQ2, long history: how do interest-rate changes move aggregate deposits (the deposits channel)?

Data (FRED, H.8): deposits of large domestically chartered commercial banks, weekly, from 1985
(DPSLCBW027SBOG); all commercial banks from 1973 (DPSACBW027SBOG). Quarter-end values.

Specification (quantile regression, tau = 5/10/50%), y = log growth of large-bank deposits over
quarter t+1 minus nominal GDP growth over t+1 (deposits relative to the size of the economy):
    y_{t+1} = a + b1 d3m_{t+1} + b2 d10_{t+1} + b3 ff_t + b4 y_t + b5 mbase_g_{t+1} + b6 baa_t + e
d3m, d10: quarter-end change in the 3-month and 10-year Treasury yields over t+1 (the scenario
variables shared with F1); mbase_g: monetary base growth over t+1 (QE / reserve creation);
baa: Baa-Treasury credit spread at t (stress). Nominal GDP for t+1 is used only to define the
target, never as a forecast input in the system.

Stability (anti-overfitting): the same equation on 1985-2007 and 2008-2025; and a local
projection of cumulative deposit growth h = 1..8 quarters on the fed funds change (DSS 2017).
Development sample ends 2025Q4 (2026 is not used).

Run:  python src/rq2_macro.py   -> results/rq2_macro_coefs.csv, rq2_lp.csv, fig_rq2_macro.png
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parents[1]
RAW, RES = ROOT / "data" / "raw", ROOT / "results"
TAUS = [0.05, 0.10, 0.50]
X = ["d3m", "d10", "ff", "y_lag", "mbase_g", "baa"]
LAST = "2025Q4"


def fq(sid: str, how: str = "last") -> pd.Series:
    d = pd.read_csv(RAW / f"fred_{sid}.csv")
    d.columns = ["d", "v"]
    s = pd.Series(pd.to_numeric(d["v"], errors="coerce").values, index=pd.to_datetime(d["d"])).dropna()
    g = s.groupby(s.index.to_period("Q"))
    return g.last() if how == "last" else g.mean()


def build() -> pd.DataFrame:
    m = pd.DataFrame({"dep": fq("DPSLCBW027SBOG"), "gdp": fq("GDP"), "mb": fq("BOGMBASE"),
                      "y3m": fq("DGS3MO"), "y10": fq("DGS10"), "ff": fq("DFF"), "baa": fq("BAA10Y")})
    m["g_dep"] = np.log(m["dep"]).diff() * 100
    m["g_gdp"] = np.log(m["gdp"]).diff() * 100
    m["y"] = m["g_dep"] - m["g_gdp"]                 # quarter t's excess deposit growth
    m["d3m"], m["d10"] = m["y3m"].diff(), m["y10"].diff()
    m["mbase_g"] = np.log(m["mb"]).diff() * 100
    # Row t+1 holds the target and the scenario variables; predetermined ones are lagged.
    m["y_lag"] = m["y"].shift(1)
    m["ff"] = m["ff"].shift(1)
    m["baa"] = m["baa"].shift(1)
    m.index = m.index.astype(str)
    return m.dropna(subset=["y"] + X).loc[:LAST]


def fit(d: pd.DataFrame, tau: float):
    return sm.QuantReg(d["y"].values, sm.add_constant(d[X].values)).fit(q=tau, max_iter=5000)


def main() -> None:
    d = build()
    rows = []
    for name, sub in [("1985-2025", d), ("1985-2007", d.loc[:"2007Q4"]), ("2008-2025", d.loc["2008Q1":])]:
        for t in TAUS:
            r = fit(sub, t)
            for v, b, se in zip(["const"] + X, r.params, r.bse):
                rows.append({"sample": name, "n": len(sub), "tau": t, "var": v, "coef": b, "se": se,
                             "t": b / se})
    c = pd.DataFrame(rows)
    c.to_csv(RES / "rq2_macro_coefs.csv", index=False)
    show = c[c["var"].isin(["d3m", "d10", "mbase_g", "baa"])].pivot_table(
        index=["var", "tau"], columns="sample", values="coef").round(2)
    tval = c[c["var"].isin(["d3m", "d10"])].pivot_table(index=["var", "tau"], columns="sample",
                                                         values="t").round(1)
    print(f"quarters: {len(d)} ({d.index[0]}..{d.index[-1]})\ncoefficients (pp per 1pp)\n", show,
          "\nt-stats\n", tval)

    # Local projection (median and 10% quantile): cumulative excess deposit growth h quarters
    # ahead on the fed funds change in quarter t+1 (DSS-style), controls as above.
    ffq = fq("DFF")
    ffq.index = ffq.index.astype(str)
    lp = []
    full = d.copy()
    full["dff"] = ffq.diff().reindex(full.index)
    for h in range(1, 9):
        cum = full["y"][::-1].rolling(h, min_periods=h).sum()[::-1]       # y_{t+1}+..+y_{t+h}
        dd = full.assign(cum=cum).dropna(subset=["cum", "dff"])
        Z = sm.add_constant(dd[["dff", "y_lag", "ff", "baa"]].values)
        for t in [0.10, 0.50]:
            r = sm.QuantReg(dd["cum"].values, Z).fit(q=t, max_iter=5000)
            lp.append({"h": h, "tau": t, "coef_dff": r.params[1], "se": r.bse[1]})
    lp = pd.DataFrame(lp)
    lp.to_csv(RES / "rq2_lp.csv", index=False)
    print("\nlocal projection: cumulative excess deposit growth per +1pp fed funds\n",
          lp.pivot(index="h", columns="tau", values="coef_dff").round(2))

    fig, ax = plt.subplots(1, 2, figsize=(12, 4))
    for t, col in [(0.10, "#d62728"), (0.50, "#3182bd")]:
        g = lp[lp["tau"] == t]
        ax[0].plot(g["h"], g["coef_dff"], marker="o", color=col, label=f"{int(t*100)}% quantile")
        ax[0].fill_between(g["h"], g["coef_dff"] - 1.65 * g["se"], g["coef_dff"] + 1.65 * g["se"],
                           color=col, alpha=0.15)
    ax[0].axhline(0, color="grey", lw=0.6)
    ax[0].set_xlabel("quarters after the rate change")
    ax[0].set_ylabel("cumulative deposit growth vs GDP, pp")
    ax[0].set_title("Large-bank deposits after +100bp fed funds, 1985-2025", fontsize=10)
    ax[0].legend(fontsize=8)
    ax[1].scatter(d["d3m"], d["y"], s=8, color="#555")
    ax[1].set_xlabel("change in 3m yield over the quarter, pp")
    ax[1].set_ylabel("excess deposit growth, %")
    ax[1].set_title("Quarterly data, 1985-2025", fontsize=10)
    fig.tight_layout()
    fig.savefig(RES / "fig_rq2_macro.png", dpi=150)


if __name__ == "__main__":
    main()
