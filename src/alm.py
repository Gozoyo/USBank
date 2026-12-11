"""C1 balance-sheet engine and C2 optimiser for U.S. Bank N.A. (USBNA), version 3.

Units: $bn. One period = one quarter.

C1 balance sheet (Call Report, FDIC BankFind)
  Assets       = Reserves + Securities (bill, 2y, 5y, agency MBS; decided) + HTM + Loans + OtherAssets
  Liabilities  = Deposits + Secured borrowing b (FHLB + repo; decided) + OtherLiabilities
  Equity       = evolves with the strategy's own P&L
  NF = Dep + OtherLiab - HTM - Loans - OtherAssets  (exogenous net funding), so
  Reserves + sum(Securities) = NF + b + Equity                       (A = L + E)
Flows each quarter (explicit, see ledger_step):
  Securities_i(t+1) = Securities_i(t) + Buy_i - Sell_i + price change_i
  b(t+1)            = b(t) + new borrowing - repayment
  Reserves(t+1)     = Reserves(t) + Sales - Purchases + net new borrowing - trading cost
                      + coupons + reserve interest - funding cost - fee - tax
                      + deposit flow + other exogenous flows

C2 LP (one quarter, rolling). Variables:
  x_i (5)   holdings incl. reserves           buy_i, sell_i (4)  securities trades
  e_i (4)   securities pledged (encumbered)   b  secured term borrowing   k  pre-positioned,
  undrawn secured capacity (fee-bearing)      slack variables: report breaches, never hide them
Objective: max expected quarterly economic return
           = interest income + market-value change - funding cost - fee - trading cost
Constraints:
  pool identity; trade accounting; e_i <= x_i
  collateral:  b + k <= lendable loans + sum (1 - repo haircut_i) e_i
  LCR (30-day, regulatory): unencumbered HQLA >= LCR_min x NCO
  survival (90-day, every scenario s): C(x, s) = reserves + sum unencumbered securities x
           (1 - price loss_i(s) - fire-sale haircut_i) + k - margin calls(s) - D(s) >= C_min
  internal limits (soft): turnover; after-tax AOCI loss under each BCBS IRRBB shock <= cap x RWA
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog

BUCKETS = ["res", "bill", "n2y", "n5y", "mbs"]
SEC = slice(1, 5)                                  # securities buckets
BUCKET_TAU = np.array([0.0, 0.25, 2.0, 5.0, 7.0])  # maturity used for rate moves (years)
PARAMS = {
    "dur": np.array([0.0, 0.24, 1.9, 4.6, 5.5]),          # modified / effective duration, years
    "cvx": np.array([0.0, 0.06, 4.6, 24.0, -80.0]),       # convexity, years^2 (MBS negative)
    "tc": np.array([0.0, 0.00005, 0.0001, 0.0002, 0.0004]),   # bid-ask per $ traded
    "sale_haircut": np.array([0.0, 0.0, 0.01, 0.02, 0.04]),   # fire-sale discount in stress
    "repo_haircut": np.array([0.0, 0.02, 0.03, 0.05, 0.07]),  # collateral haircut (FHLB/repo)
    "hqla_w": np.array([1.0, 1.0, 1.0, 1.0, 0.85]),           # Level 1; agency MBS as Level 2A
    "rw": np.array([0.0, 0.0, 0.0, 0.0, 0.20]),               # risk weights (GSE MBS 20%)
    "mbs_spread": -0.0075,       # MBS yield = 30y mortgage rate - 75bp (servicing + g-fee)
    "loan_lendable": 0.60,       # lendable value per $ of 1-4 family residential loans
    "borrow_spread": 0.0030,     # secured term funding over fed funds, annual
    "commit_fee": 0.0010,        # fee on pre-positioned, undrawn capacity, annual
    "tax": 0.21,
    "lcr_min": 1.00,
    "c_min_dep": 0.01,           # survival floor C_min, share of deposits (authors' choice)
    "dep_tau": 0.05,             # deposit stress = conditional 5% quantile of F2
    "cet1_hit_cap": 0.0050,      # after-tax AOCI loss, worst IRRBB shock, <= 50bp of RWA
    "max_trade": 0.25,           # max share of securities bought per quarter (operational)
    "pen_hard": 1e3,             # penalty per $ of regulatory / survival shortfall
    "pen_soft": 1e1,             # penalty per $ of internal-limit breach
}

IRRBB_USD = {"parallel": 0.02, "short": 0.03, "long": 0.015}   # BCBS d368 (2016) Annex 2, USD
IRRBB_NAMES = ["parallel_up", "parallel_down", "steepener", "flattener", "short_up", "short_down"]


def irrbb_scenarios(tau: np.ndarray = BUCKET_TAU) -> np.ndarray:
    """Six standardised BCBS IRRBB shocks at maturities tau (years), decimals."""
    P, S, L = IRRBB_USD["parallel"], IRRBB_USD["short"], IRRBB_USD["long"]
    sh, lo = S * np.exp(-tau / 4), L * (1 - np.exp(-tau / 4))
    return np.array([np.full_like(tau, P), np.full_like(tau, -P), -0.65 * sh + 0.9 * lo,
                     0.8 * sh - 0.6 * lo, sh, -sh])


def price_loss(dy: np.ndarray) -> np.ndarray:
    """Value loss per $ held for yield changes dy (rows = scenarios). Reserves carry none."""
    dy = np.atleast_2d(np.asarray(dy, float))
    loss = PARAMS["dur"] * dy - 0.5 * PARAMS["cvx"] * dy ** 2
    loss[:, 0] = 0.0
    return loss


def carry(y0: np.ndarray, res_rate: float) -> np.ndarray:
    return np.r_[res_rate, y0[1:]] * 0.25


def bucket_returns(y0: np.ndarray, dy: np.ndarray, res_rate: float) -> np.ndarray:
    """Quarterly total return of constant-maturity buckets (carry + price). Decimals."""
    return carry(y0, res_rate) - price_loss(dy)[0]


def cet1_shock_loss(x: np.ndarray) -> float:
    """After-tax value loss of the holdings under the worst BCBS IRRBB shock."""
    return float((1 - PARAMS["tax"]) * (price_loss(irrbb_scenarios()) @ x).max())


def survival_coeffs(dy_s: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-$ liquidity value of unencumbered holdings, and margin call per $ pledged, in s."""
    lp = np.maximum(price_loss(dy_s)[0], 0.0)
    v = 1.0 - lp - PARAMS["sale_haircut"]
    margin = (1 - PARAMS["repo_haircut"]) * lp
    return v, margin


def survival_value(x, e, k, dy_s, demand) -> float:
    """C(x, s) - D(s): liquidity left after the 90-day stress s. e has 5 entries (e[0] = 0)."""
    v, margin = survival_coeffs(dy_s)
    return float((x - e) @ v - e @ margin + k - demand)


def solve(inp: dict) -> dict:
    """C2 LP. inp keys: pool_fixed, x_prev(5), y0(5), res_rate, ff, exp_dy(5), scen_dy (S,5),
    scen_demand (S,), nco, hqla_ex, lendable, rwa, dep."""
    P = PARAMS
    S = len(inp["scen_dy"])
    nb, ns = 5, 4
    I = {"x": 0, "buy": 5, "sell": 9, "e": 13, "b": 17, "k": 18, "s_lcr": 19, "s_trade": 20,
         "s_cet1": 21, "s_surv": 22}
    nv = 22 + S
    r_exp = bucket_returns(inp["y0"], inp["exp_dy"], inp["res_rate"])
    c = np.zeros(nv)
    c[:nb] = -r_exp
    c[I["buy"]:I["buy"] + ns] = P["tc"][SEC]
    c[I["sell"]:I["sell"] + ns] = P["tc"][SEC]
    c[I["b"]] = (inp["ff"] + P["borrow_spread"]) * 0.25
    c[I["k"]] = P["commit_fee"] * 0.25
    c[I["s_lcr"]] = P["pen_hard"]
    c[I["s_surv"]:] = P["pen_hard"]
    c[I["s_trade"]] = c[I["s_cet1"]] = P["pen_soft"]

    Aeq, beq, Aub, bub = [], [], [], []

    def row():
        return np.zeros(nv)
    r = row(); r[:nb] = 1; r[I["b"]] = -1
    Aeq.append(r); beq.append(inp["pool_fixed"])                     # sum x - b = NF + E
    for j in range(ns):                                              # x - buy + sell = x_prev
        r = row(); r[1 + j] = 1; r[I["buy"] + j] = -1; r[I["sell"] + j] = 1
        Aeq.append(r); beq.append(inp["x_prev"][1 + j])
    for j in range(ns):                                              # e <= x
        r = row(); r[I["e"] + j] = 1; r[1 + j] = -1
        Aub.append(r); bub.append(0.0)
    r = row(); r[I["b"]] = 1; r[I["k"]] = 1                         # collateral
    r[I["e"]:I["e"] + ns] = -(1 - P["repo_haircut"][SEC])
    Aub.append(r); bub.append(inp["lendable"])
    r = row(); r[:nb] = -P["hqla_w"]; r[I["e"]:I["e"] + ns] = P["hqla_w"][SEC]   # LCR
    r[I["s_lcr"]] = -1
    Aub.append(r); bub.append(inp["hqla_ex"] - P["lcr_min"] * inp["nco"])
    c_min = P["c_min_dep"] * inp["dep"]
    for s in range(S):                                               # survival, every s
        v, margin = survival_coeffs(inp["scen_dy"][s])
        r = row(); r[:nb] = -v
        r[I["e"]:I["e"] + ns] = v[SEC] + margin[SEC]
        r[I["k"]] = -1
        r[I["s_surv"] + s] = -1
        Aub.append(r); bub.append(-(inp["scen_demand"][s] + c_min))
    r = row(); r[I["buy"]:I["buy"] + ns] = 1; r[I["s_trade"]] = -1     # turnover
    Aub.append(r); bub.append(P["max_trade"] * max(inp["x_prev"][SEC].sum(), 1.0))
    for lrow in price_loss(irrbb_scenarios()):                       # AOCI / CET1 hit
        r = row(); r[:nb] = (1 - P["tax"]) * lrow; r[I["s_cet1"]] = -1
        Aub.append(r); bub.append(P["cet1_hit_cap"] * inp["rwa"])

    res = linprog(c, A_ub=np.array(Aub), b_ub=np.array(bub), A_eq=np.array(Aeq),
                  b_eq=np.array(beq), bounds=[(0, None)] * nv, method="highs")
    if res.status != 0:
        return {"ok": False, "msg": res.message}
    z = res.x
    e = np.r_[0.0, z[I["e"]:I["e"] + ns]]
    buy, sell = z[I["buy"]:I["buy"] + ns], z[I["sell"]:I["sell"] + ns]
    sl = {"lcr": z[I["s_lcr"]], "survival": z[I["s_surv"]:].max() if S else 0.0,
          "trade": z[I["s_trade"]], "cet1": z[I["s_cet1"]]}
    hard = sl["lcr"] > 1e-6 or sl["survival"] > 1e-6
    soft = sl["trade"] > 1e-6 or sl["cet1"] > 1e-6
    status = "HARD_BREACH" if hard else ("soft_breach" if soft else "ok")
    return {"ok": True, "x": z[:nb], "e": e, "b": z[I["b"]], "k": z[I["k"]], "buy": buy,
            "sell": sell, "tc": float(P["tc"][SEC] @ (buy + sell)), "exp_ret": float(r_exp @ z[:nb]),
            "slack": sl, "status": status}


def check_identity(pool: float, htm: float, loans: float, oa: float, dep: float, borrow: float,
                   ol: float, equity: float, tol: float = 1e-6) -> float:
    """C1 stock-flow check: A - (L + E) must be ~0. Returns the gap; raises if broken."""
    gap = (pool + htm + loans + oa) - (dep + borrow + ol + equity)
    if abs(gap) > tol:
        raise AssertionError(f"balance sheet identity broken: gap {gap:.6f}bn")
    return gap


def ledger_step(x: np.ndarray, aoci: np.ndarray, b: float, k: float, sell_frac: np.ndarray,
                tc: float, y0: np.ndarray, dy: np.ndarray, res_rate: float, ff: float,
                d_nf: float, d_rest: float) -> dict:
    """C1: roll one strategy through a quarter with explicit flows.

    x are post-trade holdings (market value). sell_frac = share of each pre-trade position sold
    at the decision date (that share of its AOCI is realised into retained earnings).
    Every cash flow lands in the reserves account; securities change only by trades and price.
    """
    P = PARAMS
    cpn = carry(y0, res_rate) * x                    # interest received (cash)
    mv = -price_loss(dy)[0] * x                      # market value change (non-cash, AOCI)
    funding = (ff + P["borrow_spread"]) * 0.25 * b
    fee = P["commit_fee"] * 0.25 * k
    realised = float(sell_frac @ aoci)
    aoci_next = aoci * (1 - sell_frac) + mv
    pnl = float(cpn.sum() + mv.sum()) - funding - fee - tc     # economic (total) return
    nii = float(cpn.sum()) - funding - fee
    tax = P["tax"] * pnl
    flows = {"coupons_interest": float(cpn.sum()), "funding_cost": -funding, "fee": -fee,
             "trading_cost": -tc, "tax": -tax, "exogenous_net_funding": d_nf,
             "other_equity_cash": d_rest}
    x_next = x + mv
    x_next[0] = x[0] + sum(flows.values())
    return {"x": x_next, "aoci": aoci_next, "pnl": pnl, "nii": nii, "realised": realised,
            "d_aoci": float(mv.sum()), "flows": flows}


def lcr(x: np.ndarray, e: np.ndarray, hqla_ex: float, nco: float) -> float:
    return float((x - e) @ PARAMS["hqla_w"] + hqla_ex) / nco
