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
  LCR (30-day, regulatory): unencumbered HQLA >= LCR_min x NCO, with HQLA = L1 + min(L2, 2/3 L1)
           (Level 2 assets at most 40% of HQLA, 12 CFR 249.21; Ginnie Mae MBS are Level 1,
           Fannie/Freddie MBS Level 2A at 85%), i.e. two linear rows:
           L1 + L2 >= LCR_min x NCO  and  (5/3) L1 >= LCR_min x NCO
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
    "l2_cap": 0.40,              # Level 2 assets <= 40% of HQLA (12 CFR 249.21); >= 1 = no cap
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
    "swap_max_share": 0.5,       # pay-fixed 5y swap notional <= share x (5y notes + MBS); 0 = off
    "res_floor_dep": 0.036,      # operating cash floor: reserves >= share x deposits. Proposal after
                                 # the strict OOS (H2 failed): 0.036 = 95th pct of USB's quarterly
                                 # net funding outflow / deposits, 2005-2014 (no test-window data).
                                 # Off (0) in the frozen OOS test; on by default since the reserve
                                 # floor fix, so the optimiser can no longer plan zero reserves.
    "swap_spread": 0.0,          # 5y swap rate - 5y Treasury yield
    "mbs_spread_shock": 0.0054,  # MBS-Treasury spread widening added to every stress scenario:
                                 # 95th pct of quarterly changes 2002-2014 (before any test window)
    "cash_min": 0.0,             # execution module: reserves may never fall below this ($bn), C_t >= 0
    "exec_repo_avail": 1.0,      # share of secured-funding capacity usable in execution (0 = repo
                                 # and FHLB markets shut, e.g. March 2020 stress; robustness)
    "exec_sale_cost": 0.0,       # extra cost per $ of a FORCED sale, as a share of sale_haircut
                                 # (0 = only bid-ask; 1 = full fire-sale discount; robustness)
    "pen_hard": 1e3,             # penalty per $ of regulatory / survival shortfall
    "pen_soft": 1e1,             # penalty per $ of internal-limit breach
}

# Cash-flow layer (v7, bond-dedication time structure): payment nodes inside the 90-day stress.
# Each source of cash counts only from the day it can be turned into cash; the cumulative share
# of the stressed demand D(s) due by each node is front-loaded (authors' assumption: a run is
# fastest at the start). Day 90 is the existing survival constraint.
CF_NODES = [(1, 0.20), (7, 0.40), (30, 0.70)]          # (day, cumulative share of D(s))
PARAMS.setdefault("k_day", 30)                        # the committed, pre-positioned line k counts
                                                       # as cash only from this day: days 1 and 7 are
                                                       # met by reserves and Treasuries alone (a run's
                                                       # first week is when lines fail, SVB 2023)
CF_DAYS = np.array([0, 1, 1, 1, 30])                   # days to cash: reserves same day; bills and
                                                       # Treasuries T+1; agency MBS via TBA ~ 1 month
PARAMS.setdefault("cf_nodes", 0.0)                     # 1 = impose the payment nodes in C2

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


def swap_value(dy: np.ndarray) -> float:
    """Value change per $ notional of a pay-fixed 5y swap (= loss of a 5y note), dy 5-vector."""
    return float(price_loss(np.r_[0, 0, 0, dy[3], 0])[0, 3])


def stressed(dy: np.ndarray) -> np.ndarray:
    """A stress scenario's yield changes plus the MBS spread widening (basis risk): a pay-fixed
    swap hedges the Treasury rate, not the MBS-Treasury spread."""
    dy = np.array(dy, float, ndmin=2)
    dy[:, 4] += PARAMS["mbs_spread_shock"]
    return dy


def cet1_shock_loss(x: np.ndarray, h: float = 0.0) -> float:
    """After-tax value loss of holdings (net of a pay-fixed swap) under the worst IRRBB shock."""
    return float((1 - PARAMS["tax"]) * max(float(price_loss(stressed(dy))[0] @ x) - swap_value(dy) * h
                                           for dy in irrbb_scenarios()))


def survival_coeffs(dy_s: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-$ liquidity value of unencumbered holdings, and margin call per $ pledged, in s."""
    lp = np.maximum(price_loss(stressed(dy_s))[0], 0.0)
    v = 1.0 - lp - PARAMS["sale_haircut"]
    margin = (1 - PARAMS["repo_haircut"]) * lp
    return v, margin


def survival_value(x, e, k, dy_s, demand, h: float = 0.0) -> float:
    """C(x, s) - D(s): liquidity left after the 90-day stress s. e has 5 entries (e[0] = 0).
    A pay-fixed swap h adds variation-margin outflows when rates fall (gains are not counted)."""
    v, margin = survival_coeffs(dy_s)
    return float((x - e) @ v - e @ margin + k + min(swap_value(dy_s), 0.0) * h - demand)


def cash_by_node(x, e, k, dy_s, demand, h: float = 0.0) -> dict:
    """Cash margin at each payment node: sources available by day n minus the share of D(s) due,
    net of margin calls and swap variation margin (which are immediate). Day 90 = survival."""
    v, margin = survival_coeffs(dy_s)
    out = {}
    for n, phi in CF_NODES + [(90, 1.0)]:
        av = CF_DAYS <= n
        out[n] = float(((x - e) * v * av).sum() - e @ margin + k * (n >= PARAMS["k_day"])
                       + min(swap_value(dy_s), 0.0) * h
                       - phi * demand)
    return out


L1_MASK = np.array([1.0, 1.0, 1.0, 1.0, 0.0])      # Level 1 buckets (reserves, Treasuries)


def hqla_split(gnma: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """HQLA weight per $ of each bucket, split into Level 1 and Level 2A. A share `gnma` of
    agency MBS is Ginnie Mae (full faith and credit: Level 1, no haircut); the rest is
    Fannie/Freddie (Level 2A, 15% haircut, 12 CFR 249.20-21)."""
    w2a = PARAMS["hqla_w"][4]
    w1 = np.array([1.0, 1.0, 1.0, 1.0, gnma]) * PARAMS["hqla_w"] / np.r_[1, 1, 1, 1, w2a]
    w2 = np.array([0.0, 0.0, 0.0, 0.0, (1 - gnma) * w2a])
    return w1, w2


def lcr_rows_coef(inp: dict) -> list[tuple[np.ndarray, float]]:
    """LCR as linear rows  w @ (x - e) + ex >= LCR_min x NCO.
    Row 1: all HQLA (L1 + L2). Row 2 (Level 2 cap): (1 + c) x L1, c = cap / (1 - cap), so that
    L2 counts at most c x L1 = 40% of HQLA. HQLA outside the pool (hqla_ex) is split into
    Level 1 (hqla_ex_l1) and Level 2; without hqla_ex_l1 it is all Level 1."""
    w1, w2 = hqla_split(inp.get("gnma_share", 0.0))
    ex = inp["hqla_ex"]
    rows = [(w1 + w2, ex)]
    cap = PARAMS["l2_cap"]
    if cap < 1:
        c = 1 + cap / (1 - cap)
        rows.append((c * w1, c * inp.get("hqla_ex_l1", ex)))
    return rows


def solve(inp: dict) -> dict:
    """C2 LP. inp keys: pool_fixed, x_prev(5), y0(5), res_rate, ff, exp_dy(5), scen_dy (S,5),
    scen_demand (S,), nco, hqla_ex, lendable, rwa, dep."""
    P = PARAMS
    S = len(inp["scen_dy"])
    nb, ns = 5, 4
    I = {"x": 0, "buy": 5, "sell": 9, "e": 13, "b": 17, "k": 18, "h": 19, "s_lcr": 20,
         "s_trade": 21, "s_cet1": 22, "s_surv": 23}
    nv = 23 + S
    r_exp = bucket_returns(inp["y0"], inp["exp_dy"], inp["res_rate"])
    c = np.zeros(nv)
    c[:nb] = -r_exp
    c[I["buy"]:I["buy"] + ns] = P["tc"][SEC]
    c[I["sell"]:I["sell"] + ns] = P["tc"][SEC]
    c[I["b"]] = (inp["ff"] + P["borrow_spread"]) * 0.25
    c[I["k"]] = P["commit_fee"] * 0.25
    swap_rate = inp["y0"][3] + P["swap_spread"]
    c[I["h"]] = -((inp["ff"] - swap_rate) * 0.25 + swap_value(inp["exp_dy"]))   # payer return
    c[I["s_lcr"]] = P["pen_hard"]
    c[I["s_surv"]:] = P["pen_hard"]
    c[I["s_trade"]] = c[I["s_cet1"]] = P["pen_soft"]

    Aeq, beq, Aub, bub = [], [], [], []
    names = []                                       # constraint group of each A_ub row


    def row():
        return np.zeros(nv)
    r = row(); r[:nb] = 1; r[I["b"]] = -1
    Aeq.append(r); beq.append(inp["pool_fixed"])                     # sum x - b = NF + E
    for j in range(ns):                                              # x - buy + sell = x_prev
        r = row(); r[1 + j] = 1; r[I["buy"] + j] = -1; r[I["sell"] + j] = 1
        Aeq.append(r); beq.append(inp["x_prev"][1 + j])
    for j in range(ns):                                              # e <= x
        r = row(); r[I["e"] + j] = 1; r[1 + j] = -1
        Aub.append(r); bub.append(0.0); names.append("encumbrance")
    r = row(); r[I["b"]] = 1; r[I["k"]] = 1                         # collateral
    r[I["e"]:I["e"] + ns] = -(1 - P["repo_haircut"][SEC])
    Aub.append(r); bub.append(inp["lendable"]); names.append("collateral")
    for w, ex in lcr_rows_coef(inp):                                 # LCR (+ Level 2 cap)
        r = row(); r[:nb] = -w; r[I["e"]:I["e"] + ns] = w[SEC]
        r[I["s_lcr"]] = -1
        Aub.append(r); bub.append(ex - P["lcr_min"] * inp["nco"]); names.append("lcr")
    c_min = P["c_min_dep"] * inp["dep"]
    for s in range(S):                                               # survival, every s
        v, margin = survival_coeffs(inp["scen_dy"][s])
        r = row(); r[:nb] = -v
        r[I["e"]:I["e"] + ns] = v[SEC] + margin[SEC]
        r[I["k"]] = -1
        r[I["h"]] = -min(swap_value(inp["scen_dy"][s]), 0.0)                   # margin outflow
        r[I["s_surv"] + s] = -1
        Aub.append(r); bub.append(-(inp["scen_demand"][s] + c_min)); names.append("survival")
    if inp.get("cf_nodes", P["cf_nodes"]):                           # payment nodes, every s
        for n, phi in CF_NODES:
            av = (CF_DAYS <= n).astype(float)
            for s in range(S):
                v, margin = survival_coeffs(inp["scen_dy"][s])
                r = row(); r[:nb] = -v * av
                r[I["e"]:I["e"] + ns] = (v * av)[SEC] + margin[SEC]
                r[I["k"]] = -float(n >= P["k_day"])                    # line from day k_day
                r[I["h"]] = -min(swap_value(inp["scen_dy"][s]), 0.0)
                r[I["s_surv"] + s] = -1
                Aub.append(r); bub.append(-(phi * inp["scen_demand"][s] + c_min)); names.append("cashflow")
    r = row(); r[I["buy"]:I["buy"] + ns] = 1; r[I["s_trade"]] = -1     # turnover
    Aub.append(r); bub.append(P["max_trade"] * max(inp["x_prev"][SEC].sum(), 1.0)); names.append("turnover")
    for lrow, dyj in zip(price_loss(stressed(irrbb_scenarios())), irrbb_scenarios()):  # CET1 hit
        r = row(); r[:nb] = (1 - P["tax"]) * lrow; r[I["h"]] = -(1 - P["tax"]) * swap_value(dyj)
        r[I["s_cet1"]] = -1
        Aub.append(r); bub.append(P["cet1_hit_cap"] * inp["rwa"]); names.append("cet1")
    r = row(); r[I["h"]] = 1; r[3] = -P["swap_max_share"]; r[4] = -P["swap_max_share"]   # hedge
    Aub.append(r); bub.append(0.0); names.append("hedge")                # only designated items

    # Classical benchmarks (v6), off unless the input asks for them:
    # bond dedication: the stressed 90-day demand is pre-funded by cash that is in hand or matures
    #   inside the horizon (reserves + unencumbered T-bills), so no bond sale or new borrowing is
    #   needed: x_res + x_bill - e_bill >= max_s D(s) + C_min           (cash-flow matching)
    # immunization: the modelled book's net dollar duration is zero, so its value does not move
    #   under a parallel shift: sum_i dur_i x_i - dur_5y h - dur_b b = 0, dur_b = 0.25 (Redington,
    #   first order; liabilities outside the pool are exogenous and not immunised)
    if inp.get("dedicate"):
        r = row(); r[0] = -1; r[1] = -1; r[I["e"]] = 1
        Aub.append(r); bub.append(-(float(np.max(inp["scen_demand"])) + c_min)); names.append("dedication")
    if inp.get("immunize"):
        r = row(); r[:nb] = P["dur"]; r[I["h"]] = -P["dur"][3]; r[I["b"]] = -0.25
        Aeq.append(r); beq.append(0.0)

    # Lexicographic phases, so that regulatory and survival constraints are HARD in the
    # mathematical sense: phase 1 has every slack fixed at 0. Only if that LP is infeasible
    # may internal limits (turnover, CET1 hit) be exceeded (phase 2, flagged); only if that is
    # also infeasible is the minimum regulatory/survival shortfall computed (phase 3, flagged).
    A_ub, b_ub, A_eq, b_eq = np.array(Aub), np.array(bub), np.array(Aeq), np.array(beq)
    hard_ix = [I["s_lcr"]] + list(range(I["s_surv"], nv))
    soft_ix = [I["s_trade"], I["s_cet1"]]
    phase, res = 0, None
    for phase, free in [(1, []), (2, soft_ix), (3, soft_ix + hard_ix)]:
        bounds = [(0, None) if (i < 20 or i in free) else (0, 0) for i in range(nv)]
        bounds[0] = (P["res_floor_dep"] * inp["dep"], None)
        res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
        if res.status == 0:
            break
        if res.status != 2:          # 2 = infeasible; anything else is a solver failure
            return {"ok": False, "msg": res.message}
    if res.status != 0:
        return {"ok": False, "msg": res.message}
    z = res.x
    e = np.r_[0.0, z[I["e"]:I["e"] + ns]]
    buy, sell = z[I["buy"]:I["buy"] + ns], z[I["sell"]:I["sell"] + ns]
    sl = {"lcr": z[I["s_lcr"]], "survival": z[I["s_surv"]:].max() if S else 0.0,
          "trade": z[I["s_trade"]], "cet1": z[I["s_cet1"]]}
    status = {1: "ok", 2: "limit_exceeded", 3: "HARD_BREACH"}[phase]
    att = attribution(res, A_ub, b_ub, names, inp, z)
    return {"attrib": att, "ok": True, "x": z[:nb], "e": e, "b": z[I["b"]], "k": z[I["k"]], "h": z[I["h"]], "buy": buy,
            "sell": sell, "tc": float(P["tc"][SEC] @ (buy + sell)), "exp_ret": float(r_exp @ z[:nb]),
            "slack": sl, "status": status, "phase": phase}


def attribution(res, A_ub, b_ub, names, inp, z) -> dict:
    """Constraint attribution of one LP solution, in natural units.
    slack: distance to the limit; shadow: gain in expected quarterly return ($mn) from relaxing
    the constraint by one natural unit (= loss from tightening it); binding: slack ~ 0 and
    shadow > 0. Duals are HiGHS marginals d(objective)/d(rhs); objective = -return ($bn)."""
    P = PARAMS
    names = np.array(names)
    sl = b_ub - A_ub @ z
    gain = -np.asarray(res.ineqlin.marginals)           # >= 0: return gained per $bn relaxed
    g = lambda n: (sl[names == n], gain[names == n])   # noqa: E731
    out = {}
    s_, d_ = g("lcr")
    out["lcr"] = {"slack": s_.min() / inp["nco"], "unit": "LCR points",
                  "shadow": 1e3 * d_.sum() * inp["nco"] * 0.10, "shadow_unit": "$mn per +10pp LCR_min"}
    s_, d_ = g("survival")
    out["survival"] = {"slack": s_.min(), "unit": "$bn", "shadow": 1e3 * d_.sum() * 0.01 * inp["dep"],
                       "shadow_unit": "$mn per +1pp deposit outflow in every scenario"}
    s_, d_ = g("cet1")
    out["cet1"] = {"slack": 1e4 * s_.min() / inp["rwa"], "unit": "bp of RWA",
                   "shadow": 1e3 * d_.sum() * inp["rwa"] * 0.001, "shadow_unit": "$mn per +10bp cap"}
    for n in ["collateral", "turnover", "hedge"]:
        s_, d_ = g(n)
        out[n] = {"slack": s_.min(), "unit": "$bn", "shadow": 1e3 * d_.sum(), "shadow_unit": "$mn per $1bn"}
    floor = P["res_floor_dep"] * inp["dep"]
    out["cash_floor"] = {"slack": z[0] - floor, "unit": "$bn",
                         "shadow": 1e3 * float(res.lower.marginals[0]), "shadow_unit": "$mn per $1bn floor"}
    for v in out.values():
        v["binding"] = bool(v["slack"] < 1e-6 and v["shadow"] > 1e-6)
    return out


def execute_liquidity(x: np.ndarray, aoci: np.ndarray, b: float, k: float, flows: dict,
                      res_start: float, lendable: float, ff: float) -> dict:
    """Liquidity Execution Module (inside C1).

        C(t+1) = C(t) + cash inflows + settled security sales + settled borrowing - cash outflows,
        and C >= cash_min at every point of the quarter.

    Path assumption (conservative): within the quarter every cash OUTFLOW arrives before any
    inflow, so the intra-quarter trough is  C_trough = C(t) + sum of negative flows.
    If C_trough < cash_min the treasury raises the gap by a fixed funding ladder:
      1. draw the pre-positioned committed line k        (same day)
      2. sell T-bills                                    (T+1)
      3. secured borrowing (repo / FHLB) against unencumbered securities and lendable loans,
         within  b + new <= lendable + sum (1 - repo haircut) x_sec      (same day)
      4. sell 2y, then 5y notes                          (T+1)
      5. sell agency MBS                                 (TBA, up to a month: used last)
    Anything still missing is an UNRESOLVED shortfall (would need the discount window) and is
    reported, never netted away. Raised cash stays in reserves; the balance sheet is updated
    (securities down, borrowing up, AOCI of the sold share realised), and costs (bid-ask,
    optional forced-sale discount, half a quarter of interest on new borrowing) reduce P&L."""
    P = PARAMS
    x = x.copy()
    trough = res_start + sum(v for v in flows.values() if v < 0)
    need = max(0.0, P["cash_min"] - trough)
    acts = {"draw_line": 0.0, "sell_bill": 0.0, "borrow": 0.0, "sell_n2y": 0.0, "sell_n5y": 0.0,
            "sell_mbs": 0.0}
    cost, realised, d_b = 0.0, 0.0, 0.0
    sell_frac = np.zeros(5)

    def sell(i: int, amt: float) -> float:
        nonlocal cost, realised
        a = min(amt, max(x[i], 0.0))
        if a <= 0:
            return 0.0
        unit = P["tc"][i] + P["exec_sale_cost"] * P["sale_haircut"][i]
        f = a / x[i]
        realised += f * aoci[i]
        sell_frac[i] = 1 - (1 - sell_frac[i]) * (1 - f)
        aoci[i] *= (1 - f)
        x[i] -= a
        x[0] += a
        cost += unit * a
        return a

    aoci = aoci.copy()
    if need > 0:
        a = min(need, k); acts["draw_line"] = a; d_b += a; x[0] += a; need -= a
        if need > 0:
            acts["sell_bill"] = sell(1, need); need -= acts["sell_bill"]
        cap = P["exec_repo_avail"] * (lendable + float((1 - P["repo_haircut"][SEC]) @ x[SEC])) - (b + d_b)
        a = min(max(need, 0.0), max(cap, 0.0)); acts["borrow"] = a; d_b += a; x[0] += a; need -= a
        for i, nm in [(2, "sell_n2y"), (3, "sell_n5y"), (4, "sell_mbs")]:
            if need > 0:
                acts[nm] = sell(i, need); need -= acts[nm]
    # interest on all new borrowing for (on average) half a quarter, paid in cash
    cost += d_b * (ff + P["borrow_spread"]) * 0.125
    x[0] -= (1 - P["tax"]) * cost                 # after-tax cash cost
    return {"x": x, "aoci": aoci, "b": b + d_b, "cost": cost, "realised": realised,
            "trough": trough, "shortfall": max(need, 0.0), "acts": acts, "raised": sum(acts.values())}


def check_identity(pool: float, htm: float, loans: float, oa: float, dep: float, borrow: float,
                   ol: float, equity: float, tol: float = 1e-6) -> float:
    """C1 stock-flow check: A - (L + E) must be ~0. Returns the gap; raises if broken."""
    gap = (pool + htm + loans + oa) - (dep + borrow + ol + equity)
    if abs(gap) > tol:
        raise AssertionError(f"balance sheet identity broken: gap {gap:.6f}bn")
    return gap


def ledger_step(x: np.ndarray, aoci: np.ndarray, b: float, k: float, sell_frac: np.ndarray,
                tc: float, y0: np.ndarray, dy: np.ndarray, res_rate: float, ff: float,
                d_nf: float, d_rest: float, h: float = 0.0) -> dict:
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
    swap_cpn = (ff - (y0[3] + P["swap_spread"])) * 0.25 * h     # net swap interest (cash)
    swap_mv = swap_value(dy) * h                                  # cleared: variation margin in cash
    realised = float(sell_frac @ aoci)
    aoci_next = aoci * (1 - sell_frac) + mv
    aoci_next[0] = aoci_next[0] + swap_mv      # hedge gain/loss offsets AFS AOCI (slot 0 = hedge)
    pnl = float(cpn.sum() + mv.sum()) + swap_cpn + swap_mv - funding - fee - tc
    nii = float(cpn.sum()) + swap_cpn - funding - fee
    tax = P["tax"] * pnl
    flows = {"coupons_interest": float(cpn.sum()), "funding_cost": -funding, "fee": -fee,
             "trading_cost": -tc, "tax": -tax, "swap_interest": swap_cpn, "swap_margin": swap_mv,
             "exogenous_net_funding": d_nf,
             "other_equity_cash": d_rest}
    x_next = x + mv
    x_next[0] = x[0] + sum(flows.values())
    return {"x": x_next, "aoci": aoci_next, "pnl": pnl, "nii": nii, "realised": realised,
            "d_aoci": float(mv.sum()) + swap_mv, "flows": flows}


def lcr_levels(x: np.ndarray, e: np.ndarray, hqla_ex: float, hqla_ex_l1: float | None = None,
               gnma: float = 0.0) -> tuple[float, float]:
    """Level 1 and Level 2 HQLA (after haircuts, before the Level 2 cap), $bn."""
    ex1 = hqla_ex if hqla_ex_l1 is None else hqla_ex_l1
    w1, w2 = hqla_split(gnma)
    return float((x - e) @ w1) + ex1, float((x - e) @ w2) + hqla_ex - ex1


def lcr(x: np.ndarray, e: np.ndarray, hqla_ex: float, nco: float, hqla_ex_l1: float | None = None,
        gnma: float = 0.0) -> float:
    """HQLA / NCO with the Level 2 cap: HQLA = L1 + min(L2, cap / (1 - cap) x L1)."""
    l1, l2 = lcr_levels(x, e, hqla_ex, hqla_ex_l1, gnma)
    cap = PARAMS["l2_cap"]
    if cap < 1:
        l2 = min(l2, cap / (1 - cap) * l1)
    return (l1 + l2) / nco
