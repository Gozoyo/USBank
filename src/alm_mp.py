"""C2-MP: multi-period (rolling-horizon) version of the C2 optimiser.

The single-period C2 (alm.solve) chooses the balance sheet for quarter t only. C2-MP plans
H quarters, tau = 0..H-1 (calendar quarters t, t+1, ..., t+H-1), in one LP and implements only
the first quarter's decision (model predictive control). At t+1 the plan is thrown away and
re-solved with new data, so every quarter the bank acts on a full H-quarter plan.

Notation (all $bn, one period = one quarter; tau = planning stage, t = calendar quarter)
  x[tau]      holdings after trading at the start of stage tau (5 buckets, incl. reserves)
  buy, sell   securities trades at stage tau (4)       e[tau]  pledged securities (4)
  b[tau]      secured borrowing                        k[tau]  committed, undrawn capacity
  h[tau]      pay-fixed 5y swap notional               E[tau]  book equity at stage tau
  R[tau]      expected quarterly total return per $ (carry + price on the expected path)
Expected path: stage 0 uses the F1 (shrunk) 3-month forecast; stages >= 1 assume no further
expected change (F1 has no skill beyond one quarter, see docs; the martingale assumption).
Net funding NF (deposits + other liabilities - HTM - loans - other assets) is held at its
current value in expectation; deposit stress D(s) is the F2 one-quarter quantile, applied at
every stage.

Dynamics (equalities)
  pool:      sum_i x[tau]_i - b[tau] - E[tau] = NF
  trades:    x[0]_i = x_prev_i + buy[0]_i - sell[0]_i
             x[tau]_i = (1 + R[tau-1]_i) x[tau-1]_i + buy[tau]_i - sell[tau]_i      (securities)
  equity:    E[0] = E_t,   E[tau] = E[tau-1] + (1 - tax) pnl[tau-1]
  pnl[tau] = R[tau] . x[tau] + swap return . h[tau] - funding . b[tau] - fee . k[tau] - tc[tau]
Constraints at EVERY stage tau (inequalities)
  encumbrance, collateral, LCR >= 1, 90-day survival for every scenario s (and, with cf_nodes,
  the payment nodes day 1/7/30 of the cash-flow layer), turnover, CET1-hit
  cap (internal), hedge designation   - all as in alm.solve -  plus the
  post-stress capital floor (regulatory, new):
     CET1_t + (E[tau] - E_t) - after-tax loss(x[tau], h[tau]; IRRBB shock j)
        >= cet1_floor x RWA[tau]       for each of the six shocks j,
     RWA[tau] = RWA_t + 0.20 (x[tau]_mbs - x_mbs^USB)     (GSE MBS risk weight)
Objective: max sum_tau pnl[tau]  (no discounting inside one year)
Optional inp["fix0"] = {x, e, b, k, h}: fix the first stage (e.g. to the single-period C2
decision) and plan only the later stages; the objective gap to the free solution is the
expected value of multi-period planning over H quarters.
Lexicographic phases as in alm.solve: 1 all slacks 0; 2 internal limits may be exceeded;
3 minimum regulatory / survival / capital shortfall, flagged.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog

from alm import (CF_DAYS, CF_NODES, PARAMS, SEC, bucket_returns, lcr_rows_coef, irrbb_scenarios, price_loss,
                 stressed, survival_coeffs, swap_value)

PARAMS.setdefault("mp_horizon", 4)       # planning horizon H, quarters
PARAMS.setdefault("track_band", 0.10)   # -TR: each bucket's pool share within +/- this of the
                                         # reference (USB's actual) share, every stage (internal
                                         # policy limit, authors' choice; swaps not tracked)
PARAMS.setdefault("cet1_floor", 0.045)   # post-stress CET1 minimum (4.5%, the regulatory
                                         # minimum the stress capital buffer may be used down to)


def solve_mp(inp: dict) -> dict:
    """inp: as alm.solve, plus eq (book equity), cet1, mbs_ref (USB's actual MBS, $bn)."""
    P = PARAMS
    H = int(P["mp_horizon"])
    S = len(inp["scen_dy"])
    ns = 4
    # per-stage block
    o = {"x": 0, "buy": 5, "sell": 9, "e": 13, "b": 17, "k": 18, "h": 19, "s_lcr": 20,
         "s_trade": 21, "s_cet1": 22, "s_cap": 23, "s_surv": 24}
    blk = 24 + S
    iE = H * blk                                          # E[tau] at iE + tau
    nv = H * blk + H

    def at(tau, name, j=0):
        return tau * blk + o[name] + j

    R = [bucket_returns(inp["y0"], inp["exp_dy"], inp["res_rate"])]
    R += [bucket_returns(inp["y0"], np.zeros(5), inp["res_rate"])] * (H - 1)
    swap_rate = inp["y0"][3] + P["swap_spread"]
    sr = [(inp["ff"] - swap_rate) * 0.25 + swap_value(inp["exp_dy"])]
    sr += [(inp["ff"] - swap_rate) * 0.25] * (H - 1)
    fund, fee = (inp["ff"] + P["borrow_spread"]) * 0.25, P["commit_fee"] * 0.25

    def pnl_row(tau):                                    # coefficients of pnl[tau]
        r = np.zeros(nv)
        r[at(tau, "x"):at(tau, "x") + 5] = R[tau]
        r[at(tau, "h")] = sr[tau]
        r[at(tau, "b")] = -fund
        r[at(tau, "k")] = -fee
        r[at(tau, "buy"):at(tau, "buy") + ns] = -P["tc"][SEC]
        r[at(tau, "sell"):at(tau, "sell") + ns] = -P["tc"][SEC]
        return r

    c = np.zeros(nv)
    for tau in range(H):
        c -= pnl_row(tau)
        c[at(tau, "s_lcr")] = c[at(tau, "s_cap")] = P["pen_hard"]
        c[at(tau, "s_surv"):at(tau, "s_surv") + S] = P["pen_hard"]
        c[at(tau, "s_trade")] = c[at(tau, "s_cet1")] = P["pen_soft"]

    Aeq, beq, Aub, bub = [], [], [], []
    tags = []                                     # constraint name of each A_ub row

    def add(r, rhs, name):
        Aub.append(r); bub.append(rhs); tags.append(name)
    nf = inp["pool_fixed"] - inp["eq"]
    shocks = irrbb_scenarios()
    lrows = price_loss(stressed(shocks))
    for tau in range(H):
        r = np.zeros(nv); r[at(tau, "x"):at(tau, "x") + 5] = 1; r[at(tau, "b")] = -1; r[iE + tau] = -1
        Aeq.append(r); beq.append(nf)                                            # pool
        for j in range(ns):                                                      # trades
            r = np.zeros(nv); r[at(tau, "x", 1 + j)] = 1
            r[at(tau, "buy", j)] = -1; r[at(tau, "sell", j)] = 1
            if tau == 0:
                Aeq.append(r); beq.append(inp["x_prev"][1 + j])
            else:
                r[at(tau - 1, "x", 1 + j)] = -(1 + R[tau - 1][1 + j])
                Aeq.append(r); beq.append(0.0)
        if tau >= 1:                                                             # equity
            r = -(1 - P["tax"]) * pnl_row(tau - 1); r[iE + tau] += 1; r[iE + tau - 1] -= 1
            Aeq.append(r); beq.append(0.0)

        for j in range(ns):                                                      # e <= x
            r = np.zeros(nv); r[at(tau, "e", j)] = 1; r[at(tau, "x", 1 + j)] = -1
            add(r, 0.0, "encumbrance")
        r = np.zeros(nv); r[at(tau, "b")] = 1; r[at(tau, "k")] = 1               # collateral
        r[at(tau, "e"):at(tau, "e") + ns] = -(1 - P["repo_haircut"][SEC])
        add(r, inp["lendable"], "collateral")
        for w, ex in lcr_rows_coef(inp):                                         # LCR + L2 cap
            r = np.zeros(nv); r[at(tau, "x"):at(tau, "x") + 5] = -w
            r[at(tau, "e"):at(tau, "e") + ns] = w[SEC]; r[at(tau, "s_lcr")] = -1
            add(r, ex - P["lcr_min"] * inp["nco"], "lcr")
        if "w_ref" in inp:                                                       # tracking band
            for j in range(5):
                for sgn in (1.0, -1.0):      # sgn (x_j - w_j sum x) <= band sum x
                    r = np.zeros(nv)
                    r[at(tau, "x"):at(tau, "x") + 5] = -sgn * inp["w_ref"][j] - P["track_band"]
                    r[at(tau, "x", j)] += sgn
                    add(r, 0.0, "track")
        c_min = P["c_min_dep"] * inp["dep"]
        for s in range(S):                                                       # survival
            v, margin = survival_coeffs(inp["scen_dy"][s])
            r = np.zeros(nv); r[at(tau, "x"):at(tau, "x") + 5] = -v
            r[at(tau, "e"):at(tau, "e") + ns] = v[SEC] + margin[SEC]
            r[at(tau, "k")] = -1; r[at(tau, "h")] = -min(swap_value(inp["scen_dy"][s]), 0.0)
            r[at(tau, "s_surv", s)] = -1
            add(r, -(inp["scen_demand"][s] + c_min), "survival")
        if inp.get("cf_nodes", P["cf_nodes"]):                                   # payment nodes
            for n, phi in CF_NODES:
                av = (CF_DAYS <= n).astype(float)
                for s in range(S):
                    v, margin = survival_coeffs(inp["scen_dy"][s])
                    r = np.zeros(nv); r[at(tau, "x"):at(tau, "x") + 5] = -v * av
                    r[at(tau, "e"):at(tau, "e") + ns] = (v * av)[SEC] + margin[SEC]
                    r[at(tau, "k")] = -float(n >= P["k_day"])                     # line from day k_day
                    r[at(tau, "h")] = -min(swap_value(inp["scen_dy"][s]), 0.0)
                    r[at(tau, "s_surv", s)] = -1
                    add(r, -(phi * inp["scen_demand"][s] + c_min), "survival")
        r = np.zeros(nv); r[at(tau, "buy"):at(tau, "buy") + ns] = 1; r[at(tau, "s_trade")] = -1
        if tau == 0:                                                             # turnover
            add(r, P["max_trade"] * max(inp["x_prev"][SEC].sum(), 1.0), "turnover")
        else:
            r[at(tau - 1, "x", 1):at(tau - 1, "x", 1) + ns] = -P["max_trade"] * (1 + R[tau - 1][SEC])
            add(r, 0.0, "turnover")
        for lrow, dyj in zip(lrows, shocks):
            sv = swap_value(dyj)
            r = np.zeros(nv)                                                     # CET1-hit cap
            r[at(tau, "x"):at(tau, "x") + 5] = (1 - P["tax"]) * lrow
            r[at(tau, "h")] = -(1 - P["tax"]) * sv; r[at(tau, "s_cet1")] = -1
            add(r, P["cet1_hit_cap"] * inp["rwa"], "cet1")
            r = np.zeros(nv)                                                     # capital floor
            r[at(tau, "x"):at(tau, "x") + 5] = (1 - P["tax"]) * lrow
            r[at(tau, "x", 4)] += P["cet1_floor"] * P["rw"][4]
            r[at(tau, "h")] = -(1 - P["tax"]) * sv
            r[iE + tau] = -1; r[at(tau, "s_cap")] = -1
            add(r, inp["cet1"] - inp["eq"]
                                      - P["cet1_floor"] * (inp["rwa"] - P["rw"][4] * inp["mbs_ref"]), "capital")
        r = np.zeros(nv); r[at(tau, "h")] = 1                                      # hedge
        r[at(tau, "x", 3)] = r[at(tau, "x", 4)] = -P["swap_max_share"]
        add(r, 0.0, "hedge")

    A_ub, b_ub, A_eq, b_eq = map(np.array, (Aub, bub, Aeq, beq))
    soft = [at(tau, n) for tau in range(H) for n in ("s_trade", "s_cet1")]
    hard = [at(tau, n) for tau in range(H) for n in ("s_lcr", "s_cap")]
    hard += [at(tau, "s_surv", s) for tau in range(H) for s in range(S)]
    slack_ix = set(soft) | set(hard)
    res, phase = None, 0
    for phase, free in [(1, set()), (2, set(soft)), (3, slack_ix)]:
        bounds = [(0, 0) if (i in slack_ix and i not in free) else (0, None) for i in range(nv)]
        bounds[iE] = (inp["eq"], inp["eq"])
        for tau in range(H):
            bounds[at(tau, "x")] = (P["res_floor_dep"] * inp["dep"], None)
        for tau in range(1, H):
            bounds[iE + tau] = (None, None)
        if "fix0" in inp:                  # diagnostic: impose a given first-stage decision
            f0 = inp["fix0"]
            for j in range(5):
                bounds[at(0, "x", j)] = (f0["x"][j], f0["x"][j])
            for j in range(ns):
                bounds[at(0, "e", j)] = (f0["e"][1 + j], f0["e"][1 + j])
            for n in ("b", "k", "h"):
                bounds[at(0, n)] = (f0[n], f0[n])
        res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
        if res.status == 0:
            break
        if res.status != 2:
            return {"ok": False, "msg": res.message}
    if res.status != 0:
        return {"ok": False, "msg": res.message}
    z = res.x
    g = lambda n, tau=0, w=1: z[at(tau, n):at(tau, n) + w]   # noqa: E731
    buy, sell = g("buy", 0, ns), g("sell", 0, ns)
    plan = [{"x": g("x", tau, 5).copy(), "b": float(g("b", tau)[0]), "h": float(g("h", tau)[0]),
             "E": float(z[iE + tau]), "pnl": float(pnl_row(tau) @ z)} for tau in range(H)]
    status = {1: "ok", 2: "limit_exceeded", 3: "HARD_BREACH"}[phase]
    return {"ok": True, "x": g("x", 0, 5).copy(), "e": np.r_[0.0, g("e", 0, ns)],
            "b": float(g("b")[0]), "k": float(g("k")[0]), "h": float(g("h")[0]),
            "buy": buy, "sell": sell, "tc": float(P["tc"][SEC] @ (buy + sell)),
            "exp_ret": float(R[0] @ g("x", 0, 5)), "plan_value": float(-c @ z), "plan": plan, "status": status, "phase": phase,
            "slack": {"lcr": float(g("s_lcr")[0]), "survival": float(g("s_surv", 0, S).max()),
                      "trade": float(g("s_trade")[0]), "cet1": float(g("s_cet1")[0]),
                      "capital": float(g("s_cap")[0])},
            "attrib": mp_attribution(res, A_ub, b_ub, tags, inp, z, at(0, "x"))}


def mp_attribution(res, A_ub, b_ub, tags, inp, z, i_res0) -> dict:
    """Shadow prices of the multi-period LP, in the units of alm.attribution.
    slack: distance to the limit in the first (implemented) quarter; shadow: gain in the H-quarter
    planned return ($mn) from relaxing the limit by one natural unit at every stage (the dual of
    the parameter, summed over stages); binding: slack ~ 0 and shadow > 0."""
    P = PARAMS
    tags = np.array(tags)
    sl = b_ub - A_ub @ z
    gain = -np.asarray(res.ineqlin.marginals)           # >= 0: return gained per $bn relaxed
    H = int(P["mp_horizon"])

    def g(n):                                           # (first-stage slacks, all-stage duals)
        rows = np.flatnonzero(tags == n)
        per = len(rows) // H
        return sl[rows[:per]], gain[rows]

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
    s_, d_ = g("capital")
    out["capital"] = {"slack": s_.min(), "unit": "$bn", "shadow": 1e3 * d_.sum(),
                      "shadow_unit": "$mn per $1bn of post-stress CET1"}
    for n in ["collateral", "turnover", "hedge"]:
        s_, d_ = g(n)
        out[n] = {"slack": s_.min(), "unit": "$bn", "shadow": 1e3 * d_.sum(), "shadow_unit": "$mn per $1bn"}
    floor = P["res_floor_dep"] * inp["dep"]
    lo = np.asarray(res.lower.marginals)
    out["cash_floor"] = {"slack": z[i_res0] - floor, "unit": "$bn",
                         "shadow": 1e3 * float(lo[i_res0]), "shadow_unit": "$mn per $1bn floor, first quarter"}
    for v in out.values():
        v["binding"] = bool(v["slack"] < 1e-6 and v["shadow"] > 1e-6)
    return out
