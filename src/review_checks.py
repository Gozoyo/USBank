"""Checks added for the paper revision (review items 2, 6, 7, 8, 14, 15, 16). Reads existing backtest logs only.

Run:  python src/review_checks.py
  -> results/review_vol_robustness.csv   item 2: Test A volatility gap without 2022Q1 / 2020Q1, block lengths, IQR
     results/review_shadow_prices.csv    item 7: average shadow price and binding quarters per constraint
     results/fig_return_risk.png         item 8: return against volatility, main model, benchmarks, DED/IMM, LCR floors
     results/review_horizon.csv          item 15: cumulative P&L by planning horizon
     results/review_cet1_gap.csv         item 16: per-quarter CET1-hit gap, model minus USB, with an interval
     results/review_mp_robustness.csv    item 14: the 18 robustness checks for the multi-period main model
     results/review_reg_cet1.csv         item 6: regulatory CET1 (AOCI excluded) with swaps designated or not
Log quarters are decision quarters; the outcome lands in the next quarter (decision 2021Q4 -> outcome 2022Q1).
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from alm import PARAMS
from v5_experiments import ROBUST

RES = Path(__file__).resolve().parents[1] / "results"
MAIN = "VAR-XGB-MP-CF"
N_BOOT = 5000
TAX = PARAMS["tax"]
WINDOWS = [("oos", "Test A"), ("dev", "Validation"), ("holdout", "Test B")]


def block_idx(T: int, block: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, T - block + 1, (N_BOOT, int(np.ceil(T / block))))
    return (starts[:, :, None] + np.arange(block)).reshape(N_BOOT, -1)[:, :T]


def log(w: str, tag: str = "") -> pd.DataFrame:
    return pd.read_csv(RES / (f"runs/bt_log_{w}{tag}.csv" if tag else f"bt_log_{w}.csv"))


def vol_robustness() -> pd.DataFrame:
    P = log("oos").pivot(index="qtr", columns="strategy", values="pnl")
    sd = lambda a: a.std(1, ddof=1)                                                  # noqa: E731
    iqr = lambda a: np.quantile(a, .75, axis=1) - np.quantile(a, .25, axis=1)        # noqa: E731
    out = []
    for label, drop in [("all 30 quarters", []), ("without 2022Q1", ["2021Q4"]),
                        ("without 2022Q1 and 2020Q1", ["2021Q4", "2019Q4"])]:
        Q = P.drop(index=drop)
        for ref in ["M0", "M0-H"]:
            row = {"sample": label, "vs": ref, "sd_diff": Q[MAIN].std() - Q[ref].std()}
            for b in [1, 2, 4, 6]:
                idx = block_idx(len(Q), b)
                d = sd(Q[MAIN].values[idx]) - sd(Q[ref].values[idx])
                row[f"sd_lo90_b{b}"], row[f"sd_hi90_b{b}"] = np.quantile(d, [.05, .95])
            idx = block_idx(len(Q), 2)
            d = iqr(Q[MAIN].values[idx]) - iqr(Q[ref].values[idx])
            q = lambda s: s.quantile(.75) - s.quantile(.25)                           # noqa: E731
            row.update(iqr_diff=q(Q[MAIN]) - q(Q[ref]), iqr_lo90=np.quantile(d, .05), iqr_hi90=np.quantile(d, .95))
            out.append(row)
    return pd.DataFrame(out)


def shadow_prices() -> pd.DataFrame:
    out = []
    for w, lab in WINDOWS:
        m = log(w).query("strategy == @MAIN")
        for c in ["cet1", "hedge", "survival", "lcr", "turnover", "cash_floor", "capital", "collateral"]:
            out.append({"window": lab, "constraint": c, "avg_shadow_mn": m[f"att_{c}_shadow"].mean(),
                        "binding_quarters": int(m[f"att_{c}_bind"].astype(bool).sum()), "quarters": len(m)})
    return pd.DataFrame(out)


def horizon_table() -> pd.DataFrame:
    out = []
    for w, lab in WINDOWS:
        row = {"window": lab}
        for h, tag in [(1, "_mp_horizon1"), (4, ""), (8, "_mp_horizon8")]:
            s = pd.read_csv(RES / (f"runs/bt_summary_{w}{tag}.csv" if tag else f"bt_summary_{w}.csv")).set_index("strategy")
            row[f"H{h}_cum_pnl"], row[f"H{h}_vol"] = s.loc[MAIN, "cum_pnl_bn"], s.loc[MAIN, "pnl_vol_bn"]
        out.append(row)
    return pd.DataFrame(out)


def cet1_gap() -> pd.DataFrame:
    out = []
    for w, lab in WINDOWS[:2]:
        C = log(w).pivot(index="qtr", columns="strategy", values="cet1_hit_irrbb_bp")
        for ref in ["M0", "M0-H"]:
            g = (C[MAIN] - C[ref]).values
            m = g[block_idx(len(g), 2)].mean(1)
            out.append({"window": lab, "vs": ref, "mean_gap_bp": g.mean(), "mean_lo90": np.quantile(m, .05),
                        "mean_hi90": np.quantile(m, .95), "median_gap_bp": np.median(g),
                        "share_quarters_model_lower": (g < 0).mean(), "max_model": C[MAIN].max(), "max_usb": C[ref].max()})
    return pd.DataFrame(out)


ROBUST_CHECKS = [("base" if name == "v5 main" else name, "".join(f"_{k}{v}" for k, v in over.items()))
                 for name, over in ROBUST]


def cap_binding_quarters(L: pd.DataFrame) -> int:
    """Quarters in which the main model sits at the capital-shock limit (within 1bp). The limit is
    USB's own exposure at the window's first decision (backtest.run); slack_cet1 is the overshoot
    variable, always zero here, so it cannot measure binding."""
    m0 = L[L["strategy"] == "M0"].sort_values("qtr")
    cap = m0["cet1_hit_irrbb_bp"].iloc[0]
    return int((L.loc[L["strategy"] == MAIN, "cet1_hit_irrbb_bp"] >= cap - 1).sum())


def mp_robustness() -> pd.DataFrame:
    """Item 14: the v5 robustness checks read for the multi-period main model (every tagged run
    already holds it), next to the single-period strategy the paper reported before."""
    out = []
    for name, tag in ROBUST_CHECKS:
        for w, lab in WINDOWS:
            L = log(w, tag)
            P = L.pivot(index="qtr", columns="strategy", values="pnl")
            row = {"check": name, "window": lab, "main_cum_pnl": P[MAIN].sum(), "main_vol": P[MAIN].std(),
                   "main_worst_q": P[MAIN].min(), "pnl_vs_M0H": P[MAIN].sum() - P["M0-H"].sum(),
                   "vol_vs_M0": P[MAIN].std() - P["M0"].std(), "vol_vs_M0H": P[MAIN].std() - P["M0-H"].std(),
                   "sp_vol_vs_M0": P["VAR-XGB"].std() - P["M0"].std(),
                   "cet1_binding_q": cap_binding_quarters(L)}
            if w == "oos":
                idx = block_idx(len(P), 2)
                d = P[MAIN].values[idx].std(1, ddof=1) - P["M0-H"].values[idx].std(1, ddof=1)
                row["vol_vs_M0H_lo90"], row["vol_vs_M0H_hi90"] = np.quantile(d, [.05, .95])
            out.append(row)
    return pd.DataFrame(out)


def usb_cet1() -> pd.Series:
    """USB's reported CET1 ($bn) by quarter (USBNA Call Report, as the backtest reads it)."""
    from backtest import usb_sheet
    return usb_sheet()["cet1"]


def reg_cet1_paths(d: pd.DataFrame, cet1: pd.Series, tax: float = TAX) -> pd.DataFrame:
    """Item 6: regulatory CET1 (USB excludes AOCI) under two treatments of the pay-fixed swaps.

    The ledger books the swap's mark-to-market in AOCI, so the logged cet1_ex_aoci_pct keeps it out of
    CET1. That equals a designated fair-value hedge whose swap mark and hedged-bond basis adjustment
    cancel in earnings. Undesignated: the after-tax mark goes through earnings into CET1. A designated
    hedge within the 80-125% effectiveness band leaves -25%..+20% of the mark in earnings (ineff_lo/hi).
    Rows are decision quarters; CET1 is measured at the end of the outcome quarter.
    """
    earn = lambda g: (1 - tax) * (g["nii"] + g["realised_gain"] - g["tc"] - g["exec_cost"])  # noqa: E731
    e0 = earn(d[d["strategy"] == "M0"]).set_axis(d.loc[d["strategy"] == "M0", "qtr"])
    out = []
    for m, g in d.groupby("strategy", sort=False):
        g = g.set_index("qtr")
        gap = (earn(g) - e0.reindex(g.index)).cumsum()
        nxt = [str(pd.Period(q, "Q") + 1) for q in g.index]
        cet1_bn = cet1.reindex(nxt).values + gap.values
        rwa = 100 * cet1_bn / g["cet1_ex_aoci_pct"].values
        swap = 100 * (1 - tax) * g["flow_swap_margin"].cumsum().values / rwa
        out.append(pd.DataFrame({"strategy": m, "qtr": g.index, "cet1_bn": cet1_bn, "rwa": rwa,
                                 "pct_designated": g["cet1_ex_aoci_pct"].values,
                                 "pct_undesignated": g["cet1_ex_aoci_pct"].values + swap,
                                 "pct_ineff_lo": g["cet1_ex_aoci_pct"].values - .25 * swap,
                                 "pct_ineff_hi": g["cet1_ex_aoci_pct"].values + .20 * swap}))
    return pd.concat(out, ignore_index=True)


TREATMENTS = {"designated": "pct_designated", "undesignated": "pct_undesignated",
              "designated, 80% effective": "pct_ineff_lo", "designated, 125% effective": "pct_ineff_hi"}


def reg_cet1_table() -> pd.DataFrame:
    """Item 6 summary: regulatory CET1 ratio (%) of the main model and USB's book with its hedges
    (M0-H), against USB's reported ratio (M0, no swaps), per treatment of the swaps."""
    cet1, out = usb_cet1(), []
    for w, lab in WINDOWS:
        P = reg_cet1_paths(log(w), cet1)
        usb = P[P["strategy"] == "M0"].set_index("qtr")["pct_designated"]
        d = log(w)
        for m in [MAIN, "M0-H", "M0"]:
            g = P[P["strategy"] == m].set_index("qtr")
            # the ledger realises a sold bond's whole AOCI; with a basis adjustment part of it would
            # already be in earnings, so the designated path is off by at most this (pp of RWA)
            real = 100 * (1 - TAX) * d.loc[d["strategy"] == m, "realised_gain"].abs().sum() / g["rwa"].mean()
            for name, col in TREATMENTS.items():
                gap = g[col] - usb
                out.append({"window": lab, "strategy": m, "treatment": name, "min_pct": g[col].min(),
                            "end_pct": g[col].iloc[-1], "sd_change_pp": g[col].diff().std(),
                            "gap_min_pp": gap.min(), "gap_max_pp": gap.max(),
                            "gap_sd_change_pp": gap.diff().std(), "realised_abs_pp": real})
    return pd.DataFrame(out)


def return_risk_figure() -> None:
    """Return against volatility; styled like fig_energy_case (no top/right spines, light y-grid)."""
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.0))
    styles = {"M0": ("USB book (M0)", "#6B5BD2", "s"), "M0-H": ("USB + hedges (M0-H)", "#9A8FE0", "s"),
              MAIN: ("Main model, LCR 100%", "#008F7A", "o"), "DED": ("Dedication", "#B8740F", "^"),
              "IMM": ("Immunization", "#C0392B", "v")}
    for ax, (w, lab) in zip(axes, WINDOWS[:2]):
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#DDE5E4", lw=0.8)
        ax.tick_params(colors="#5B6B70", labelsize=10)
        s = pd.read_csv(RES / f"bt_summary_{w}.csv").set_index("strategy")
        for k, (name, col, mk) in styles.items():
            ax.scatter(s.loc[k, "pnl_vol_bn"], s.loc[k, "cum_pnl_bn"], c=col, marker=mk, s=60, label=name, zorder=3)
        for floor, mk in [("1.1", "D"), ("1.2", "P")]:
            t = pd.read_csv(RES / f"runs/bt_summary_{w}_lcr_min{floor}.csv").set_index("strategy")
            ax.scatter(t.loc[MAIN, "pnl_vol_bn"], t.loc[MAIN, "cum_pnl_bn"], c="#7FC8BB", marker=mk, s=50,
                       label=f"Main model, LCR {int(float(floor) * 100)}%", zorder=3)
        ax.set_title(f"{lab}: cumulative P&L against volatility, $bn", loc="left", fontsize=12, color="#1B2A2F")
        ax.set_xlabel("Quarterly P&L volatility, $bn", color="#1B2A2F", fontsize=10)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="center right", frameon=False, fontsize=10)
    fig.tight_layout(rect=(0, 0, 0.83, 1))
    fig.savefig(RES / "fig_return_risk.png", dpi=200)


if __name__ == "__main__":
    for name, f in [("review_vol_robustness", vol_robustness), ("review_shadow_prices", shadow_prices),
                    ("review_horizon", horizon_table), ("review_cet1_gap", cet1_gap),
                    ("review_mp_robustness", mp_robustness), ("review_reg_cet1", reg_cet1_table)]:
        d = f()
        d.to_csv(RES / f"{name}.csv", index=False)
        print(name); print(d.round(2).to_string(index=False)); print()
    return_risk_figure()
