"""USB's disclosed hedges in the M0 benchmark (supplement to the USB-vs-model comparison).

Run from the USBank repo root:   python supplement/hedges/hedges.py
(also runs from the sister workspace: .venv/bin/python handoff_usbank/pr1_hedges/hedges.py)
Writes hedges_results.md next to this file. Read-only on the rest of the repo.

M0 (USB's actual book) holds no swaps. USB discloses pay-fixed fair value hedges on its AFS securities
(usb_hedges.csv, with filing references). This script adds them to M0 with the team's own swap pricing
(alm.swap_value), CET1-shock metric (alm.cet1_shock_loss) and block bootstrap (replica of
src/bt_robustness.py), and compares with the v7 main strategy.

Built-in checks (asserts) confirm it reproduces the team's logged swap P&L, M0 CET1 hits, cumulative
P&L, volatility and bootstrap intervals before adding anything.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
# The team repo root: two levels up inside the repo (supplement/hedges/), else ../../USBank (sister workspace).
TEAM = next(p for p in (HERE.parents[1], HERE.parents[1] / "USBank") if (p / "src" / "backtest.py").exists())
sys.modules.setdefault("xgboost", types.ModuleType("xgboost"))   # imported by f1_rates, unused here
sys.path.insert(0, str(TEAM / "src"))
import backtest as bt  # noqa: E402
from alm import PARAMS, cet1_shock_loss, swap_value  # noqa: E402

MAIN = "VAR-XGB-MP-CF"                      # the team's v7 main strategy
WINDOWS = {"oos": "2015Q1-2022Q2", "dev": "2022Q3-2025Q3", "holdout": "2025Q4-2026Q2"}
OUT: list[str] = []


def table(df: pd.DataFrame, title: str, note: str = "", digits: int = 2) -> None:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:,.{digits}f}")
    cols = [str(c) for c in df.columns]
    OUT.append(f"### {title}\n")
    OUT.append("| " + " | ".join(cols) + " |")
    OUT.append("|" + "---|" * len(cols))
    for _, r in df.iterrows():
        OUT.append("| " + " | ".join(str(v) for v in r.values) + " |")
    OUT.append(f"\n{note}\n" if note else "")


def logs() -> dict[str, pd.DataFrame]:
    return {w: pd.read_csv(TEAM / "results" / f"bt_log_{w}.csv") for w in WINDOWS}


# ---------------------------------------------------------------- 1. hedges
def swap_pnl_per_dollar(mk: pd.DataFrame, t: str) -> float:
    """Pre-tax quarterly P&L per $ of a pay-fixed 5y swap decided at t, as in alm.ledger_step."""
    m_t, m_1 = mk.loc[t], mk.loc[bt.qnext(t)]
    dy = np.array([0.0, 0.0, 0.0, m_1["y5"] - m_t["y5"], 0.0])
    return (m_t["ff"] - (m_t["y5"] + PARAMS["swap_spread"])) * 0.25 + swap_value(dy)


def net_duration(r: pd.Series, h: float) -> float:
    x = r[["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]].to_numpy(float)
    return float(PARAMS["dur"] @ x - PARAMS["dur"][3] * h) / x.sum()


def hedge_overlay(g0: pd.DataFrame, mk, bs, h: pd.Series) -> pd.DataFrame:
    """M0 plus a pay-fixed overlay h (by decision quarter). The swap P&L is additive in the team's
    ledger; its margin cash is not routed through their execution module (second-order)."""
    g = g0.copy()
    g["h"] = g["qtr"].map(h).astype(float)
    g["s"] = [swap_pnl_per_dollar(mk, t) for t in g["qtr"]]
    g["pnl_h"] = g["pnl"] + g["h"] * g["s"]
    g["hit_h"] = [1e4 * cet1_shock_loss(r[["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]].to_numpy(float), r["h"])
                  / bs.loc[r["qtr"], "rwa"] for _, r in g.iterrows()]
    g["dur_h"] = [net_duration(r, r["h"]) for _, r in g.iterrows()]
    return g


def stats(pnl: pd.Series, hit: pd.Series, dur: pd.Series) -> dict:
    return {"cum P&L $bn": pnl.sum(), "quarterly vol $bn": pnl.std(), "worst quarter $bn": pnl.min(),
            "max CET1 hit (bp RWA)": hit.max(), "avg net duration (yrs)": dur.mean()}


def hedge_path(qtrs, fv: pd.Series, how: str) -> pd.Series:
    """Disclosed notional by decision quarter: 'step' = latest disclosure at or before the quarter;
    'interp' = straight line between disclosures (flat after the last one)."""
    pts = pd.Series(fv.values, index=[pd.Period(q, "Q").ordinal for q in fv.index]).sort_index()
    o = np.array([pd.Period(q, "Q").ordinal for q in qtrs])
    vals = [pts[pts.index <= x].iloc[-1] for x in o] if how == "step" else np.interp(o, pts.index, pts.values)
    return pd.Series(np.asarray(vals, float), index=list(qtrs))


def bootstrap(p_model: np.ndarray, p_ref: np.ndarray) -> dict:
    """Model minus reference, 90% intervals: replicates src/bt_robustness.py (moving blocks of 2
    quarters, 5000 draws, numpy seed 0)."""
    n_boot, block, T = 5000, 2, len(p_model)
    rng = np.random.default_rng(0)
    starts = rng.integers(0, T - block + 1, (n_boot, int(np.ceil(T / block))))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n_boot, -1)[:, :T]
    d = p_model - p_ref
    d_vol = p_model[idx].std(1, ddof=1) - p_ref[idx].std(1, ddof=1)
    return {"cum_diff": d.sum(), "cum_lo": np.quantile(d[idx].sum(1), 0.05), "cum_hi": np.quantile(d[idx].sum(1), 0.95),
            "vol_diff": p_model.std(ddof=1) - p_ref.std(ddof=1),
            "vol_lo": np.quantile(d_vol, 0.05), "vol_hi": np.quantile(d_vol, 0.95)}


def part1(L: dict, mk, bs) -> None:
    hed = pd.read_csv(HERE / "usb_hedges.csv")
    hed["qtr"] = pd.to_datetime(hed["date"]).dt.to_period("Q").astype(str)
    fv = hed.set_index("qtr")["fv_payfixed_usd_mn"] / 1e3

    # --- reproduce the team's numbers first
    for w, d in L.items():
        m = d[(d.strategy == MAIN) & (d.swap_notional > 1e-6)]
        implied = m["swap_notional"] * [swap_pnl_per_dollar(mk, t) for t in m["qtr"]]
        gap = (m["flow_swap_interest"] + m["flow_swap_margin"] - implied).abs().max()
        assert gap < 1e-9, f"swap P&L not reproduced in {w}: {gap}"
        g0 = d[d.strategy == "M0"]
        hit0 = [1e4 * cet1_shock_loss(r[["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]].to_numpy(float))
                / bs.loc[r["qtr"], "rwa"] for _, r in g0.iterrows()]
        assert np.allclose(hit0, g0["cet1_hit_irrbb_bp"]), f"M0 CET1 hit not reproduced in {w}"
        summ = pd.read_csv(TEAM / "results" / f"bt_summary_{w}.csv").set_index("strategy")
        for s in ("M0", MAIN):
            q = d[d.strategy == s]["pnl"]
            assert np.isclose(q.sum(), summ.loc[s, "cum_pnl_bn"]) and np.isclose(q.std(), summ.loc[s, "pnl_vol_bn"])
        if w != "holdout":
            P = d.pivot(index="qtr", columns="strategy", values="pnl")
            mine = bootstrap(P[MAIN].values, P["M0"].values)
            ref = pd.read_csv(TEAM / "results" / f"bt_bootstrap_{w}.csv")
            ref = ref[(ref.case == "base") & (ref.strategy == MAIN) & (ref.vs == "M0")].iloc[0]
            for k_m, k_r in [("cum_lo", "cum_lo90"), ("cum_hi", "cum_hi90"), ("vol_lo", "vol_lo90"), ("vol_hi", "vol_hi90")]:
                assert np.isclose(mine[k_m], ref[k_r]), f"bootstrap not reproduced in {w}: {k_m}"

    t = hed[["date", "fv_payfixed_usd_mn", "cf_payfixed_usd_mn", "source", "location"]].rename(columns={
        "fv_payfixed_usd_mn": "fair value pay-fixed ($mn)", "cf_payfixed_usd_mn": "cash flow pay-fixed ($mn)"})
    table(t, "1. Pay-fixed swaps USB discloses (consolidated U.S. Bancorp)",
          "Fair value pay-fixed swaps hedge fixed-rate assets: available-for-sale securities. Cash flow pay-fixed "
          "swaps hedge floating-rate liabilities, outside the team's securities pool, and are not added. "
          "Disclosures are year-ends plus 2Q26 and 3Q26; no quarterly 10-Qs before 2026 were used.")

    # 1b. point-in-time CET1 hit at quarters where a disclosure exists and the team has an M0 row
    rows = []
    for w, d in L.items():
        for q in fv.index:
            g0 = d[(d.strategy == "M0") & (d.qtr == q)]
            if g0.empty:
                continue
            r = g0.iloc[0]
            x = r[["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]].to_numpy(float)
            mrow = d[(d.strategy == MAIN) & (d.qtr == q)].iloc[0]
            rows.append({"quarter": q, "disclosed FV pay-fixed $bn": fv[q],
                         "USB as modelled (no swaps)": r["cet1_hit_irrbb_bp"],
                         "USB + disclosed hedge": 1e4 * cet1_shock_loss(x, fv[q]) / bs.loc[q, "rwa"],
                         "model (v7 main)": mrow["cet1_hit_irrbb_bp"],
                         "USB net duration, no swaps": net_duration(r, 0.0),
                         "USB net duration, with hedge": net_duration(r, fv[q]),
                         "model net duration": net_duration(mrow, mrow["swap_notional"])})
    table(pd.DataFrame(rows), "2. Worst-shock CET1 hit (bp of RWA, after tax) at disclosure dates",
          "The team's own metric (alm.cet1_shock_loss: six Basel shocks plus the 54bp MBS spread shock; the "
          "swap hedges the Treasury rate only). Duration in years, net of swaps, on the team's bucket durations.")

    # 1c. every window, USB with its disclosed hedge path, plus the team's bootstrap test
    rows = []
    for w, d in L.items():
        g0 = d[d.strategy == "M0"].sort_values("qtr")
        mm = d[d.strategy == MAIN].sort_values("qtr")
        mdur = pd.Series([net_duration(r, r["swap_notional"]) for _, r in mm.iterrows()])
        variants = [("USB as modelled (no swaps)", g0["pnl"], g0["cet1_hit_irrbb_bp"],
                     pd.Series([net_duration(r, 0) for _, r in g0.iterrows()]))]
        for how, label in (("step", "USB + hedge (last disclosure)"), ("interp", "USB + hedge (interpolated)")):
            g = hedge_overlay(g0, mk, bs, hedge_path(g0["qtr"], fv, how))
            variants.append((label, g["pnl_h"], g["hit_h"], g["dur_h"]))
        for label, pnl, hit, dur in variants:
            row = {"window": WINDOWS[w], "benchmark": label, **stats(pnl, hit, dur)}
            if w != "holdout":
                b = bootstrap(mm["pnl"].values, pnl.values)
                row["model minus USB: cum P&L [90%]"] = f"{b['cum_diff']:+.2f} [{b['cum_lo']:+.2f}, {b['cum_hi']:+.2f}]"
                row["model minus USB: vol [90%]"] = f"{b['vol_diff']:+.2f} [{b['vol_lo']:+.2f}, {b['vol_hi']:+.2f}]"
            rows.append(row)
        rows.append({"window": WINDOWS[w], "benchmark": "model (v7 main)",
                     **stats(mm["pnl"], mm["cet1_hit_irrbb_bp"], mdur)})
    table(pd.DataFrame(rows).fillna(""), "3. Model vs USB with and without its disclosed hedges",
          "Hedge path per decision quarter: 'last disclosure' carries the latest disclosed notional forward; "
          "'interpolated' draws a straight line between disclosures. Bootstrap intervals replicate the team's "
          "src/bt_robustness.py exactly (checked against results/bt_bootstrap_*.csv); an interval that excludes 0 "
          "is 'significant' in the team's sense. Holdout: 3 quarters, no bootstrap, descriptive only.")

    # 1e. the model's own risk budget is set from USB's unhedged exposure at each window's first date
    rows = []
    for w, d in L.items():
        r = d[d.strategy == "M0"].sort_values("qtr").iloc[0]
        q = r["qtr"]
        x = r[["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]].to_numpy(float)
        h0 = hedge_path([q], fv, "step").iloc[0]
        cap0, cap_h = cet1_shock_loss(x) / bs.loc[q, "rwa"], cet1_shock_loss(x, h0) / bs.loc[q, "rwa"]
        rows.append({"window": WINDOWS[w], "first decision": q, "USB hedge $bn": h0,
                     "cap now (bp)": 1e4 * cap0, "cap with hedge (bp)": 1e4 * cap_h,
                     "re-run command (team's environment; not run by us)":
                     "same" if np.isclose(cap0, cap_h) else
                     f"`python src/backtest.py {w} cet1_hit_cap={cap_h:.5f} cet1_hit_cap_explicit=1`"})
    table(pd.DataFrame(rows), "4. The model's CET1-shock budget, per window",
          "backtest.run sets the model's cap to USB's own worst-shock loss at the window's first date, computed "
          "with no swaps. 'cap with hedge' adds USB's last disclosed hedge at that date (dev: end-2021, $16.65bn; "
          "by end-2022 it was $5.54bn, so the dev figure is an upper bound on the hedge).")


def main() -> None:
    L, mk, bs = logs(), bt.market(), bt.usb_sheet()
    OUT.append("# USB's disclosed hedges: results (generated by hedges.py; do not edit by hand)\n")
    OUT.append("All checks passed: the script reproduces the team's logged swap P&L, M0 CET1 hits, cumulative "
               "P&L, volatility and bootstrap intervals before adding anything.\n")
    part1(L, mk, bs)
    (HERE / "hedges_results.md").write_text("\n".join(OUT))
    print("\n".join(OUT))


if __name__ == "__main__":
    main()
