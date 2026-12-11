"""C1 balance-sheet engine and C2 CVaR linear program for U.S. Bank N.A. (USBNA).

Units: $bn. One period = one quarter. All parameters are listed in PARAMS with their basis.

Balance sheet (Call Report, FDIC BankFind):
  Assets       = Pool (cash + AFS, decided) + HTM + Loans + OtherAssets   (last three exogenous)
  Liabilities  = Deposits + Borrowings (decided) + OtherLiabilities        (deposits exogenous)
  Equity       = evolves with the strategy's own P&L
Net exogenous funding NF = Dep + OtherLiab - HTM - Loans - OtherAssets, so
  Pool = NF + Borrowings + Equity                                           (identity A = L + E)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linprog

BUCKETS = ["res", "bill", "n2y", "n5y"]          # reserves, 3m bill, 2y note, 5y note
PARAMS = {
    "dur": np.array([0.0, 0.24, 1.9, 4.6]),       # modified duration, years (par bonds)
    "cvx": np.array([0.0, 0.06, 4.6, 24.0]),      # convexity, years^2
    "tc": np.array([0.0, 0.00005, 0.0001, 0.0002]),  # bid-ask cost per $ traded
    "sale_haircut": np.array([0.0, 0.0, 0.01, 0.02]),  # fire-sale discount in stress
    "borrow_spread": 0.0030,      # secured term funding over fed funds (FHLB-like), annual
    "commit_fee": 0.0010,         # fee on pre-positioned, undrawn contingent capacity, annual
    "contingent_haircut": 0.30,   # share of undrawn capacity not usable in stress (collateral haircut)
    "tax": 0.21,
    "nco_to_dep": 111.455 / 533.475,  # USB 4Q25 LCR net outflows / USBNA deposits
    "lcr_min": 1.00,
    "basel_shock": 0.02,          # +200bp parallel for the value-loss cap
    "loss_cap_eq": 0.04,          # max buffer loss under the shock, share of equity (authors' choice)
    "stress_overlay": 0.50,       # share of regulatory 30-day outflow always added to stress demand
    "cvar_alpha": 0.95,
    "max_trade": 0.25,            # max share of the pool traded per quarter (operational)
    "borrow_cap_assets": 0.10,
    "contingent_cap_assets": 0.10,
}


@dataclass
class State:
    """Strategy-specific state at a quarter end, after rebalancing."""
    qtr: str
    x: np.ndarray                 # bucket holdings, $bn market value
    borrow: float
    contingent: float
    equity: float
    hist: list = field(default_factory=list)


def bucket_returns(y0: np.ndarray, dy: np.ndarray, res_rate: float) -> np.ndarray:
    """Quarterly total return of constant-maturity buckets. y0, dy in decimals."""
    carry = np.r_[res_rate, y0[1:]] * 0.25
    price = -PARAMS["dur"] * dy + 0.5 * PARAMS["cvx"] * dy ** 2
    price[0] = 0.0
    return carry + price


def solve(pool_fixed: float, x_prev: np.ndarray, equity: float, assets: float, dep: float,
          hqla_ex: float, y0: np.ndarray, res_rate: float, ff: float,
          exp_dy: np.ndarray, scen_dy: np.ndarray | None, scen_g: np.ndarray | None,
          use_cvar: bool = True) -> dict:
    """C2: one-quarter LP.

    pool_fixed = NF + equity (pool before any borrowing). Variables:
      x(4) holdings, b borrowing, k contingent capacity, buy(4), sell(4), eta, u(S).
    Objective: max expected quarterly return - borrowing cost - fee - trading cost.
    Constraints: pool identity, LCR, +200bp loss cap, trade limits, CVaR of stress shortfall <= 0.
    """
    P = PARAMS
    nb = len(BUCKETS)
    S = 0 if scen_dy is None else len(scen_dy)
    nv = nb + 2 + 2 * nb + (1 + S if use_cvar and S else 0)
    ix = lambda name: {"x": 0, "b": nb, "k": nb + 1, "buy": nb + 2, "sell": 2 * nb + 2,
                       "eta": 3 * nb + 2, "u": 3 * nb + 3}[name]

    r_exp = bucket_returns(y0, exp_dy, res_rate)
    c = np.zeros(nv)
    c[:nb] = -r_exp
    c[ix("b")] = (ff + P["borrow_spread"]) * 0.25
    c[ix("k")] = P["commit_fee"] * 0.25
    c[ix("buy"):ix("buy") + nb] = P["tc"]
    c[ix("sell"):ix("sell") + nb] = P["tc"]

    A_eq, b_eq, A_ub, b_ub = [], [], [], []
    row = np.zeros(nv); row[:nb] = 1; row[ix("b")] = -1
    A_eq.append(row); b_eq.append(pool_fixed)                      # sum x - b = NF + E
    for i in range(nb):                                            # x - buy + sell = x_prev
        row = np.zeros(nv); row[i] = 1; row[ix("buy") + i] = -1; row[ix("sell") + i] = 1
        A_eq.append(row); b_eq.append(x_prev[i])

    nco = P["nco_to_dep"] * dep
    row = np.zeros(nv); row[:nb] = -1                              # HQLA >= lcr_min * NCO
    A_ub.append(row); b_ub.append(hqla_ex - P["lcr_min"] * nco)
    row = np.zeros(nv); row[:nb] = P["dur"] * P["basel_shock"]     # loss cap
    A_ub.append(row); b_ub.append(P["loss_cap_eq"] * equity)
    row = np.zeros(nv); row[ix("buy"):ix("buy") + nb] = 1          # turnover limit
    A_ub.append(row); b_ub.append(P["max_trade"] * max(pool_fixed, 1.0))

    if use_cvar and S:
        # Stress demand: deposit outflow from the F2 quantile path + regulatory overlay.
        demand = np.maximum(0.0, -scen_g / 100.0) * dep + P["stress_overlay"] * nco
        alpha = P["cvar_alpha"]
        row = np.zeros(nv); row[ix("eta")] = 1; row[ix("u"):] = 1.0 / ((1 - alpha) * S)
        A_ub.append(row); b_ub.append(0.0)                         # CVaR <= 0
        for s in range(S):
            dy = scen_dy[s]
            v = 1 - P["dur"] * np.maximum(dy, 0) - P["sale_haircut"]   # sale value per $ held
            row = np.zeros(nv)
            row[:nb] = -v
            row[ix("k")] = -(1 - P["contingent_haircut"])
            row[ix("eta")] = -1
            row[ix("u") + s] = -1
            A_ub.append(row); b_ub.append(-demand[s])                # u_s >= demand - value - eta

    bounds = [(0, None)] * nb + [(0, P["borrow_cap_assets"] * assets),
                                 (0, P["contingent_cap_assets"] * assets)] + [(0, None)] * (2 * nb)
    if use_cvar and S:
        bounds += [(None, None)] + [(0, None)] * S
    res = linprog(c, A_ub=np.array(A_ub), b_ub=np.array(b_ub), A_eq=np.array(A_eq),
                  b_eq=np.array(b_eq), bounds=bounds, method="highs")
    if res.status != 0:
        return {"ok": False, "msg": res.message}
    z = res.x
    return {"ok": True, "x": z[:nb], "b": z[ix("b")], "k": z[ix("k")],
            "traded": z[ix("buy"):ix("buy") + nb].sum() + z[ix("sell"):ix("sell") + nb].sum(),
            "tc": float(P["tc"] @ (z[ix("buy"):ix("buy") + nb] + z[ix("sell"):ix("sell") + nb])),
            "exp_ret": float(r_exp @ z[:nb])}


def check_identity(pool: float, htm: float, loans: float, oa: float, dep: float, borrow: float,
                   ol: float, equity: float, tol: float = 1e-6) -> float:
    """C1 stock-flow check: A - (L + E) must be ~0. Returns the gap; raises if broken."""
    gap = (pool + htm + loans + oa) - (dep + borrow + ol + equity)
    if abs(gap) > tol:
        raise AssertionError(f"balance sheet identity broken: gap {gap:.6f}bn")
    return gap


def liquidity_metrics(x: np.ndarray, k: float, dep: float, hqla_ex: float) -> dict:
    """Common, strategy-independent stress test: regulatory outflow + rates +200bp."""
    P = PARAMS
    nco = P["nco_to_dep"] * dep
    v = x @ (1 - P["dur"] * 0.02 - P["sale_haircut"]) + k * (1 - P["contingent_haircut"])
    return {"lcr": (x.sum() + hqla_ex) / nco, "m_star": v / nco}
