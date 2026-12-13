"""Project timeline figure: data coverage, gaps and the evaluation periods (src/periods.py).
Run:  python src/timeline_figure.py   ->  results/fig_timeline.png"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from periods import FREEZE_Q, ORDER, PERIODS  # noqa: E402

RES = Path(__file__).resolve().parents[1] / "results"
INK, MUTED, GRID = "#1B2A2F", "#5B6B70", "#DDE5E4"
TEAL, VIOLET, OCHRE, PALE, GAP = "#008F7A", "#6B5BD2", "#B8740F", "#9FB8B4", "#C0392B"
ROLE_COL = {"oos": TEAL, "dev": VIOLET, "holdout": OCHRE, "forward": INK}


def x(q: str) -> float:
    """Decimal year at the START of a quarter ('2015Q1' -> 2015.0)."""
    p = pd.Period(q, "Q")
    return p.year + (p.quarter - 1) / 4


def main() -> None:
    fig, ax = plt.subplots(figsize=(14, 6.2))
    rows = [  # label, start, end, colour, gaps [(start, end, text)], note
        ("Treasury curve, fed funds, VIX, oil (FRED, daily)", "2005Q1", "2026Q4", PALE, [], "from 1962; shown from 2005"),
        ("CPI, unemployment (FRED, monthly)", "2005Q1", "2026Q4", PALE, [], "used with a 1-month release lag"),
        ("Call Reports, 318 banks (FDIC)", "2005Q1", "2026Q3", TEAL, [], "peers enter training with a 1-quarter lag"),
        ("USB CET1 capital (FDIC)", "2014Q1", "2026Q3", TEAL, [("2005Q1", "2013Q4", "missing")], ""),
        ("USB LCR disclosures (PDF tables)", "2022Q3", "2026Q3", TEAL,
         [("2005Q1", "2022Q2", "none: 2022Q3 rates held fixed"), ("2023Q3", "2023Q3", "")], "2023Q3 missing: carried forward"),
        ("USB pay-fixed swap notionals (10-K/10-Q)", "2019Q4", "2026Q3", OCHRE, [], "year-ends, quarterly from 2025"),
    ]
    n = len(rows)
    for i, (lab, a, b, c, gaps, note) in enumerate(rows):
        y = n - i + 1.6
        ax.barh(y, x(b) + 0.25 - x(a), left=x(a), height=0.5, color=c, edgecolor="white")
        for g0, g1, gt in gaps:
            ax.barh(y, x(g1) + 0.25 - x(g0), left=x(g0), height=0.5, color="white", edgecolor=GAP, hatch="////", lw=0.8)
            if gt:
                ax.text(x(g0) + 0.15, y, gt, va="center", fontsize=9, color=GAP,
                        bbox=dict(boxstyle="square,pad=0.15", fc="white", ec="none"))
        ax.text(2004.6, y, lab, ha="right", va="center", fontsize=10, color=INK)
        if note:
            ax.text(x(b) + 0.4, y, note, va="center", fontsize=9, color=MUTED)

    # evaluation periods (decision quarters)
    yb = 0.9
    ax.text(2004.6, yb, "Evaluation periods\n(decision quarters)", ha="right", va="center", fontsize=10, color=INK, weight="bold")
    ax.barh(yb, x("2015Q1") - 2005, left=2005, height=0.7, color=GRID)
    ax.text(2005.2, yb, "History only: models are trained on it, nothing is scored", va="center", fontsize=9, color=MUTED)
    for k in ORDER:
        p = PERIODS[k]
        w = x(p.end) + 0.25 - x(p.start)
        ax.barh(yb, w, left=x(p.start), height=0.7, color=ROLE_COL[k], edgecolor="white")
        txt = f"{p.label}\n{p.span} · {p.n}q" if w > 4 else f"{p.label}\n{p.n}q"
        if w > 2:
            ax.text(x(p.start) + w / 2, yb, txt, ha="center", va="center", fontsize=9, color="white", weight="bold")
    for k, dy in [("holdout", -0.75), ("forward", -1.25)]:
        p = PERIODS[k]
        ax.annotate(f"{p.label} {p.span}", xy=(x(p.start) + 0.12, yb - 0.35), xytext=(2027.4, yb + dy),
                    fontsize=9, color=ROLE_COL[k], arrowprops=dict(arrowstyle="-", color=ROLE_COL[k], lw=0.8))
    fz = x(FREEZE_Q) + 0.25
    ax.axvline(fz, color=INK, lw=1, ls="--", ymin=0.02, ymax=0.98)
    ax.text(fz - 0.1, n + 2.45, "models frozen (end 2025Q4)", ha="right", fontsize=9, color=INK)

    ax.set_xlim(2005, 2033.5)
    ax.set_ylim(-0.7, n + 2.7)
    ax.set_yticks([])
    ax.set_xticks(range(2005, 2028, 2))
    ax.tick_params(axis="x", colors=MUTED, labelsize=10)
    for s in ["top", "right", "left"]:
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.set_title("Project timeline: data coverage, gaps and evaluation periods", loc="left", fontsize=13, color=INK)
    fig.subplots_adjust(left=0.25, right=0.98, top=0.93, bottom=0.07)
    fig.savefig(RES / "fig_timeline.png", dpi=160)
    print("wrote results/fig_timeline.png")


if __name__ == "__main__":
    main()
