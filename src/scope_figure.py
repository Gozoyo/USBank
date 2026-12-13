"""Balance Sheet Scope figure: what C2 decides, what is exogenous, what evolves (v8).
USB (USBNA Call Report) at 2026Q2, $bn.  ->  results/fig_balance_sheet_scope.png"""
from pathlib import Path

import matplotlib.pyplot as plt

import backtest as bt

RES = Path(__file__).resolve().parents[1] / "results"
DEC, EXO, EVO, DEP = "#008F7A", "#C9D6D3", "#B8740F", "#6B5BD2"


def main(q: str = "2026Q2") -> None:
    b = bt.usb_sheet().loc[q]
    assets = [("Reserves (cash at Fed)", b["cash"], DEC, "decided"),
              ("AFS securities: bills, 2y, 5y, agency MBS", b["afs"], DEC, "decided"),
              ("HTM securities", b["htm"], EXO, "held fixed"),
              ("Loans", b["loans"], EXO, "held fixed"),
              ("Other assets", b["oa"], EXO, "held fixed")]
    liab = [("Deposits", b["dep"], DEP, "exogenous, stressed by F2"),
            ("Secured borrowing (FHLB, repo)", b["borrow"], DEC, "decided"),
            ("Other liabilities", b["ol"], EXO, "held fixed"),
            ("Equity", b["equity"], EVO, "evolves with P&L")]
    fig, ax = plt.subplots(figsize=(13, 6.6))
    W, XL = 1.0, 3.2
    for xpos, items in [(0, assets), (XL, liab)]:
        y = sum(v for _, v, _, _ in items)
        side = -1 if xpos == 0 else 1
        for name, v, c, role in items:
            y -= v
            ax.bar(xpos, v, W, bottom=y, color=c, edgecolor="white", linewidth=2)
            mid = y + v / 2
            if v > 25:
                ax.text(xpos, mid, f"${v:,.0f}bn", ha="center", va="center", fontsize=11,
                        color="white" if c in (DEC, DEP, EVO) else "#1B2A2F", weight="bold")
            lab = f"{name}\n{role}" + ("" if v > 25 else f" · ${v:,.0f}bn")
            ax.annotate(lab, (xpos + side * W / 2, mid), xytext=(xpos + side * (W / 2 + 0.2), mid),
                        ha="right" if side < 0 else "left", va="center", fontsize=10, color="#1B2A2F",
                        arrowprops=dict(arrowstyle="-", color="#9FB8B4", lw=0.8))
    tot = b["assets"]
    ax.text(0, tot + 12, f"Assets  ${tot:,.0f}bn", ha="center", fontsize=12, color="#1B2A2F", weight="bold")
    ax.text(XL, tot + 12, "Liabilities + equity", ha="center", fontsize=12, color="#1B2A2F", weight="bold")
    pool = b["cash"] + b["afs"]
    ax.text(XL / 2, tot * 0.5,
            "Liquidity pool\n"
            f"Reserves + AFS\n= ${pool:,.0f}bn\n= NF + b + E\n\n"
            f"NF = Dep + OL\n− HTM − Loans − OA\n= ${b['nf']:,.0f}bn",
            ha="center", va="center", fontsize=10.5, color="#1B2A2F",
            bbox=dict(boxstyle="round,pad=0.6", fc="#EEF4F3", ec="none"))
    for c, lab in [(DEC, "Decided by C2"), (DEP, "Exogenous, stressed by F2"), (EXO, "Held at reported value"),
                   (EVO, "Evolves with the strategy's P&L")]:
        ax.bar(0, 0, color=c, label=lab)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.12), ncol=4, frameon=False, fontsize=10)
    ax.set_xlim(-2.6, XL + 2.6); ax.set_ylim(0, tot + 40)
    ax.axis("off")
    ax.set_title(f"Balance sheet scope: U.S. Bank N.A., {q} (Call Report, $bn)", loc="left",
                 fontsize=13, color="#1B2A2F")
    fig.tight_layout()
    fig.savefig(RES / "fig_balance_sheet_scope.png", dpi=200)


if __name__ == "__main__":
    main()
