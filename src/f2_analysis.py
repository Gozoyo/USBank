"""Significance tests and figures for the F2 experiment.

Run:  python src/f2_analysis.py   (after f2_experiment.py dev and holdout)
Writes results/f2_tests.csv, results/f2_usb_2023.csv, results/fig_f2_usb_fan.png
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
TAUS = [0.05, 0.10, 0.50]


def pinball(y, q, tau):
    e = y - q
    return np.maximum(tau * e, (tau - 1) * e)


def nw_t(d: np.ndarray, lags: int = 2) -> float:
    """t-stat of the mean of d with a Newey-West variance (Diebold-Mariano style)."""
    d = np.asarray(d, float)
    n, m = len(d), d.mean()
    e = d - m
    v = e @ e / n
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    return m / np.sqrt(v / n) if v > 0 else np.nan


def tests() -> pd.DataFrame:
    rows = []
    for mode in ["dev", "holdout"]:
        # Panel: GX vs LOCAL and GL vs LOCAL; average loss per target quarter, then NW over quarters.
        p = pd.read_csv(RES / f"f2_panel_predictions_{mode}.csv")
        if mode == "dev":
            p = p[p["target_qtr"] >= "2015Q1"]
        for t in TAUS:
            pt = p[p["tau"] == t].copy()
            pt["loss"] = pinball(pt["y"], pt["q"], t)
            w = pt.pivot_table(index=["target_qtr", "CERT"], columns="model", values="loss").dropna()
            byq = w.groupby(level=0).mean()
            for a in ["GX", "GL", "CP"]:
                d = (byq[a] - byq["LOCAL"]).values
                rows.append({"sample": mode, "scope": "all banks", "tau": t, "compare": f"{a} - LOCAL",
                             "mean_loss_diff": d.mean(), "nw_t": nw_t(d), "n_quarters": len(d)})
        # USB: appendix models vs U2 (best local); core models vs U1 (no-model local benchmark).
        u = pd.read_csv(RES / f"f2_usb_predictions_{mode}.csv")
        if mode == "dev":
            u = u[u["target_qtr"] >= "2015Q1"]
        for t in TAUS:
            u["loss"] = pinball(u["y"], u[f"q{t}"], t)
            w = u.pivot_table(index="target_qtr", columns="model", values="loss")
            for a, base in [("D", "U2"), ("B", "U2"), ("GX", "U2"),
                            ("CL", "U1"), ("CB", "U1"), ("CB+", "U1")]:
                d = (w[a] - w[base]).dropna().values
                rows.append({"sample": mode, "scope": "USB", "tau": t, "compare": f"{a} - {base}",
                             "mean_loss_diff": d.mean(), "nw_t": nw_t(d) if len(d) > 5 else np.nan,
                             "n_quarters": len(d)})
    out = pd.DataFrame(rows)
    out.to_csv(RES / "f2_tests.csv", index=False)
    print(out.round(3).to_string(index=False))
    return out


def usb_2023_and_fan() -> None:
    u = pd.concat([pd.read_csv(RES / "f2_usb_predictions_dev.csv"),
                   pd.read_csv(RES / "f2_usb_predictions_holdout.csv")])
    sel = u[u["target_qtr"].isin(["2022Q4", "2023Q1", "2023Q3"])]
    sel.to_csv(RES / "f2_usb_2023.csv", index=False)
    print(sel.round(2).to_string(index=False))

    fig, axes = plt.subplots(1, 3, figsize=(15, 4), sharey=True)
    for ax, name, title in zip(axes, ["U1", "CB", "CB+"],
                               ["U1: USB's own history (no model)",
                                "CB: core equation, large peers only",
                                "CB+: CB + shrunk USB offset"]):
        g = u[(u["model"] == name) & (u["target_qtr"] >= "2015Q1")].sort_values("target_qtr")
        x = np.arange(len(g))
        ax.fill_between(x, g["q0.05"], g["q0.5"], color="#9ecae1", alpha=0.6, label="5%-50% band")
        ax.plot(x, g["q0.5"], color="#3182bd", lw=1.2, label="median forecast")
        ax.scatter(x, g["y"], s=10, color="black", label="actual", zorder=3)
        hold = (g["target_qtr"] >= "2026Q1").values
        if hold.any():
            ax.axvspan(x[hold][0] - 0.5, x[-1] + 0.5, color="#fdd0a2", alpha=0.5, label="2026 holdout")
        ticks = [i for i, q in enumerate(g["target_qtr"]) if q.endswith("Q1") and int(q[:4]) % 2 == 1]
        ax.set_xticks(ticks)
        ax.set_xticklabels([g["target_qtr"].iloc[i][:4] for i in ticks])
        ax.set_title(title, fontsize=10)
        ax.axhline(0, color="grey", lw=0.5)
    axes[0].set_ylabel("USB quarterly deposit growth, %")
    axes[0].legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    fig.savefig(RES / "fig_f2_usb_fan.png", dpi=150)


if __name__ == "__main__":
    tests()
    usb_2023_and_fan()
