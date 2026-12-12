"""LCR checks on the USB-vs-model comparison (supplement, part 2).

Run from the USBank repo root:   python supplement/lcr/lcr.py
(also runs from the sister workspace: .venv/bin/python handoff_usbank/pr2_lcr/lcr.py)
Writes lcr_results.md next to this file. Read-only on the rest of the repo.

1. USB's published LCR vs the team's LCR proxy for USB (M0) and for the model.
2. The Level 2 cap (12 CFR 249.21(d)): Level 2 assets count only up to 0.6667 x Level 1 (40% of HQLA).
   alm.lcr and the LP's LCR row (alm.solve, alm_mp.solve_mp) have no cap and treat all agency MBS as Level 2A.
3. Ginnie Mae MBS are Level 1 (12 CFR 249.20(a)(4)); Fannie Mae and Freddie Mac MBS are Level 2A (249.20(b)(1)), and they are most of USB's AFS MBS (usb_afs_mbs_mix.csv).
   So the capped LCR depends on the Ginnie Mae share g of the MBS bucket; we report it at g = 0, at USB's
   observed share, and the break-even g* that keeps each quarter at 100%.
4. M0's securities split (backtest.m0_holdings) vs USB's actual AFS mix in Schedule RC-B.

Assumptions (labelled in the output): HQLA outside the pool (calibration's hqla_ex) counts as Level 1, the
most favourable case for the model; pledged securities per bucket are not logged, so the capped LCR is shown
for both extremes (all pledges from Level 1, all from MBS) where they differ; the 'adjusted excess HQLA'
part of 249.21 (unwinding of secured transactions) is not modelled.
Built-in checks (asserts) confirm the inputs reproduce the team's logged LCR before anything new is computed.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TEAM = next(p for p in (HERE.parents[1], HERE.parents[1] / "USBank") if (p / "src" / "backtest.py").exists())
sys.modules.setdefault("xgboost", types.ModuleType("xgboost"))   # imported by f1_rates, unused here
sys.path.insert(0, str(TEAM / "src"))
import backtest as bt  # noqa: E402
from alm import PARAMS, lcr  # noqa: E402

MAIN = "VAR-XGB-MP-CF"
STRATS = ["M0", "VAR-XGB", MAIN]          # USB, the frozen v4/v5 main, the v7 main
WINDOWS = {"oos": "2015Q1-2022Q2", "dev": "2022Q3-2025Q3", "holdout": "2025Q4-2026Q2"}
L1_CAP = 0.6667                            # 12 CFR 249.21(d)(1): Level 2 amount above 0.6667 x Level 1 is excluded
OUT: list[str] = []
B = ["x_res", "x_bill", "x_n2y", "x_n5y", "x_mbs"]


def table(df: pd.DataFrame, title: str, note: str = "", digits: int = 2) -> None:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:,.{digits}f}")
    OUT.append(f"### {title}\n")
    OUT.append("| " + " | ".join(map(str, df.columns)) + " |")
    OUT.append("|" + "---|" * len(df.columns))
    for _, r in df.iterrows():
        OUT.append("| " + " | ".join(str(v) for v in r.values) + " |")
    OUT.append(f"\n{note}\n" if note else "")


def capped_lcr(l1: float, mbs: float, g: float, nco: float) -> float:
    """LCR with Ginnie Mae share g of the (unencumbered) MBS bucket in Level 1 and the Level 2 cap."""
    lev1 = l1 + g * mbs
    lev2 = PARAMS["hqla_w"][4] * (1 - g) * mbs
    return (lev1 + min(lev2, L1_CAP * lev1)) / nco


def breakeven_g(l1: float, mbs: float, nco: float) -> float:
    """Smallest Ginnie Mae share keeping the capped LCR at or above 1 (0 if already met; nan if never)."""
    if capped_lcr(l1, mbs, 0.0, nco) >= 1 - 1e-9:
        return 0.0
    if capped_lcr(l1, mbs, 1.0, nco) < 1 - 1e-9:
        return np.nan
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if capped_lcr(l1, mbs, mid, nco) >= 1 else (mid, hi)
    return hi


def mbs_mix() -> pd.DataFrame:
    m = pd.read_csv(HERE / "usb_afs_mbs_mix.csv")
    m["qtr"] = pd.to_datetime(m["quarter_end"]).dt.to_period("Q").astype(str)
    p = m.pivot_table(index="qtr", columns="category", values="amount_usd_bn", aggfunc="sum")
    tot = p.sum(axis=1)
    return pd.DataFrame({"AFS MBS $bn": tot, "Ginnie Mae pass-through $bn": p["mbs_gnma"],
                         "agency CMO $bn": p["cmo_agency"],
                         "g low (pass-throughs only)": p["mbs_gnma"] / tot,
                         "g high (+ all agency CMOs)": (p["mbs_gnma"] + p["cmo_agency"]) / tot})


def rows_for(d: pd.DataFrame, bs, LR) -> pd.DataFrame:
    """Per strategy-quarter: logged LCR, uncapped recomputation bounds, Level 1 and MBS (both pledge cases)."""
    out = []
    for _, r in d[d.strategy.isin(STRATS)].iterrows():
        c = bt.calibration(r["qtr"], bs, LR)
        x = r[B].to_numpy(float)
        enc = r["encumbered"]
        if r["strategy"] == "M0":                       # M0's pledges per bucket are known exactly
            _, e = bt.m0_holdings(bs.loc[r["qtr"]])
            assert np.isclose(lcr(x, e, c["hqla_ex"], c["nco"]), r["lcr"]), f"M0 LCR not reproduced {r['qtr']}"
            cases = [(x[:4].sum() - e[:4].sum() + c["hqla_ex"], x[4] - e[4])]
        else:                                           # extremes: pledges all from Level 1, or all from MBS
            cases = [(x[:4].sum() - enc + c["hqla_ex"], x[4]), (x[:4].sum() + c["hqla_ex"], x[4] - enc)]
            unc = [(l1 + PARAMS["hqla_w"][4] * mb) / c["nco"] for l1, mb in cases]
            assert min(unc) - 1e-6 <= r["lcr"] <= max(unc) + 1e-6, f"{r['strategy']} LCR outside bounds {r['qtr']}"
        out.append({"strategy": r["strategy"], "qtr": r["qtr"], "lcr": r["lcr"], "nco": c["nco"], "cases": cases})
    return pd.DataFrame(out)


def fmt_range(vals) -> str:
    lo, hi = min(vals), max(vals)
    return f"{lo:.2f}" if np.isclose(lo, hi, atol=0.005) else f"{lo:.2f}-{hi:.2f}"


def main() -> None:
    bs, LR = bt.usb_sheet(), bt.lcr_rows()
    L = {w: pd.read_csv(TEAM / "results" / f"bt_log_{w}.csv") for w in WINDOWS}
    R = {w: rows_for(d, bs, LR) for w, d in L.items()}
    mix = mbs_mix()
    OUT.append("# LCR checks: results (generated by lcr.py; do not edit by hand)\n")
    OUT.append("All checks passed: M0's logged LCR is reproduced exactly, and every model quarter's logged LCR lies "
               "inside the recomputed bounds, before anything new is computed.\n")

    # 1. published vs proxy
    pub = pd.read_csv(TEAM / "data" / "raw" / "usb_lcr_rows.csv")
    pub["qtr"] = pd.to_datetime(pub["quarter_end"]).dt.to_period("Q").astype(str)
    pub = pub.set_index("qtr")["avg_lcr_pct"]
    rows = []
    for w in ("dev", "holdout"):
        for q, g in R[w].groupby("qtr"):
            s = g.set_index("strategy")["lcr"]
            c = bt.calibration(q, bs, LR)
            x_l, e_l = bt.m0_holdings(bs.loc[c["calib_qtr"]])
            pool = float((x_l - e_l) @ PARAMS["hqla_w"])
            grp = LR.loc[c["calib_qtr"], "hqla_rate"] * bs.loc[c["calib_qtr"], "dep"]
            rows.append({"window": w, "quarter": q, "published LCR %": pub.get(q, np.nan),
                         "proxy, USB (M0) %": 100 * s["M0"], f"proxy, {MAIN} %": 100 * s[MAIN],
                         "outside-pool HQLA clamped to 0": "yes" if pool > grp else "no"})
    t = pd.DataFrame(rows)
    table(t.drop(columns="window"), "1a. USB's published LCR vs the proxy, by decision quarter",
          "Published = USB's average LCR for the quarter (holding company, 85% outflow adjustment), from the "
          "disclosure table the team already reads (data/raw/usb_lcr_rows.csv). 2023Q3-Q4 are not in that file. "
          "'Clamped' = in the calibration quarter, USBNA's own pool HQLA exceeded the group HQLA scaled to USBNA "
          "deposits, so backtest.calibration set HQLA outside the pool to max(0, negative) = 0. The group figure "
          "excludes the bank's excess HQLA (disclosure footnote 3; 12 CFR 249.22(b)(3)).", digits=1)
    s = t.groupby("window")[["published LCR %", "proxy, USB (M0) %", f"proxy, {MAIN} %"]].mean()
    s["clamped quarters"] = t.groupby("window")["outside-pool HQLA clamped to 0"].apply(
        lambda v: f"{(v == 'yes').sum()} of {len(v)}")
    table(s.reset_index(), "1b. Window averages", digits=1)

    # 2. M0's securities split vs RC-B
    rows = []
    for q in mix.index:
        if q not in bs.index:
            continue
        x, _ = bt.m0_holdings(bs.loc[q])
        rows.append({"quarter": q, "M0 AFS total": x[1:].sum(), "M0 'MBS'": x[4], "M0 'Treasuries' (2y+5y)": x[2] + x[3],
                     "RC-B AFS MBS": mix.loc[q, "AFS MBS $bn"], "of which Ginnie Mae": mix.loc[q, "Ginnie Mae pass-through $bn"]})
    if rows:
        table(pd.DataFrame(rows), "2. M0's securities split vs USB's AFS mix (USBNA, $bn)",
              "backtest.m0_holdings splits AFS by the *whole-portfolio* mortgage share (SCMTGBK / SC, HTM included), "
              "so M0 holds more AFS 'MBS' than RC-B shows. Everything else in AFS (Treasuries, but also agency "
              "debt, municipals, ABS and other securities in RC-B items 2, 3, 5 and 6, which are not all Level 1) "
              "lands in M0's 'Treasuries' (Level 1) or 'MBS' (Level 2A) buckets. Source for RC-B: "
              "usb_afs_mbs_mix.csv (USBNA Call Reports, Schedule RC-B, fair value). Only 4Q25-3Q26 are in our data.")

    # 3. Level 2 cap and Ginnie Mae share
    table(mix.reset_index().rename(columns={"qtr": "quarter"}), "3a. Ginnie Mae share of USB's AFS MBS (USBNA)",
          "Ginnie Mae pass-throughs are Level 1 (12 CFR 249.20(a)(4): full faith and credit of the U.S. government); Fannie Mae and Freddie Mac MBS are Level 2A (249.20(b)(1)). Agency CMOs may be "
          "Ginnie Mae or GSE collateral (the Call Report does not split them), hence a low and a high share.")
    g_obs = (mix["g low (pass-throughs only)"].min(), mix["g high (+ all agency CMOs)"].max())
    rows = []
    for w, df in R.items():
        for st in STRATS:
            g = df[df.strategy == st]
            caps0 = [[capped_lcr(l1, mb, 0.0, n) for l1, mb in cs] for cs, n in zip(g["cases"], g["nco"])]
            capsl = [[capped_lcr(l1, mb, g_obs[0], n) for l1, mb in cs] for cs, n in zip(g["cases"], g["nco"])]
            gstar = [max(breakeven_g(l1, mb, n) for l1, mb in cs) for cs, n in zip(g["cases"], g["nco"])]
            worst0 = [min(v) for v in caps0]
            worstl = [min(v) for v in capsl]
            rows.append({"window": WINDOWS[w], "strategy": st, "LCR as logged (avg / min)": f"{g['lcr'].mean():.2f} / {g['lcr'].min():.2f}",
                         "capped, all MBS Level 2A (avg / min)": f"{fmt_range([np.mean([v[i] for v in caps0]) for i in range(len(caps0[0]))])} / {min(worst0):.2f}",
                         "quarters < 100% (all 2A)": f"{sum(v < 1 - 1e-9 for v in worst0)} of {len(g)}",
                         f"capped, Ginnie share {g_obs[0]:.0%} (avg / min)": f"{np.mean(worstl):.2f} / {min(worstl):.2f}",
                         f"quarters < 100% (Ginnie {g_obs[0]:.0%})": f"{sum(v < 1 - 1e-9 for v in worstl)} of {len(g)}",
                         "max Ginnie share needed (g*)": f"{max(gstar):.0%}"})
    table(pd.DataFrame(rows), "3b. LCR with the Level 2 cap",
          f"'All MBS Level 2A' is the model's own classification (alm.PARAMS hqla_w = 0.85 for MBS) plus the cap. "
          f"The Ginnie column applies USB's lowest observed share ({g_obs[0]:.0%}, pass-throughs only, 4Q25-3Q26) "
          f"to every quarter and every strategy: an assumption, since the model's MBS bucket has no issuer and "
          f"USB's mix before 4Q25 is not in our data. g* = the Ginnie share each quarter would need for the capped "
          f"LCR to reach 100%; the column shows the largest across the window. Pledges: worst of the two extremes. "
          f"Observed range of USB's share: {g_obs[0]:.0%}-{g_obs[1]:.0%}. The capped figures are upper bounds: "
          f"249.21(a)(4) subtracts the greater of the unadjusted and the adjusted excess (unwinding secured "
          f"transactions maturing within 30 days, 249.21(f)-(h)), and only the unadjusted one is computed here. "
          f"The Regulation D reserve requirement deducted from Level 1 (249.21(b)(1)) has been zero since March 2020; before that it is not deducted here either, which also makes the figures upper bounds.")
    (HERE / "lcr_results.md").write_text("\n".join(OUT))
    print("\n".join(OUT))


if __name__ == "__main__":
    main()
