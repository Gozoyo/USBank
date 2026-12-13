"""Checks for the C1 engine and C2 LP (v3).   Run:  python tests/test_alm.py  (or pytest)"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from alm import (cet1_shock_loss, execute_liquidity, swap_value, PARAMS, bucket_returns, check_identity, irrbb_scenarios, ledger_step,  # noqa: E402
                 price_loss, solve, survival_value)

Y0 = np.array([0.04, 0.042, 0.04, 0.041, 0.055])


def toy(**kw):
    S = 6
    inp = dict(pool_fixed=100.0, x_prev=np.array([30, 10, 20, 20, 20.0]), y0=Y0, res_rate=0.04,
               ff=0.039, exp_dy=np.zeros(5), scen_dy=irrbb_scenarios(), scen_demand=np.full(S, 30.0),
               nco=40.0, hqla_ex=0.0, lendable=20.0, rwa=500.0, dep=400.0)
    inp.update(kw)
    return inp


def test_identity_raises_on_gap():
    check_identity(100, 50, 300, 50, 400, 30, 20, 50)          # 500 = 500
    try:
        check_identity(101, 50, 300, 50, 400, 30, 20, 50)
    except AssertionError:
        return
    raise AssertionError("identity gap not detected")


def test_bucket_returns_signs():
    r = bucket_returns(Y0, np.array([0, 0.01, 0.01, 0.01, 0.01]), 0.04)
    assert r[0] == 0.01 and r[3] < r[2] < r[1]                   # longer bucket loses more


def test_mbs_negative_convexity():
    up = price_loss(np.array([0, 0, 0, 0, 0.02]))[0, 4]
    dn = price_loss(np.array([0, 0, 0, 0, -0.02]))[0, 4]
    dur_only = PARAMS["dur"][4] * 0.02
    assert up > dur_only and -dn < dur_only                    # extension risk / capped upside


def test_irrbb_shapes():
    sc = irrbb_scenarios(np.array([0.25, 5.0, 20.0]))
    assert np.allclose(sc[0], 0.02) and np.allclose(sc[1], -0.02)
    assert sc[2][0] < 0 < sc[2][2] and sc[3][0] > 0 > sc[3][2]
    assert sc[4][0] > sc[4][1] > sc[4][2] > 0


def test_lp_respects_all_constraints():
    inp = toy()
    sol = solve(inp)
    assert sol["ok"] and sol["status"] == "ok", sol
    x, e, b, k, h = sol["x"], sol["e"], sol["b"], sol["k"], sol["h"]
    assert abs(x.sum() - b - 100) < 1e-6                                       # identity
    assert np.all(e <= x + 1e-9)                                               # encumbrance
    assert b + k <= 20 + (1 - PARAMS["repo_haircut"]) @ e + 1e-6               # collateral
    assert (x - e) @ PARAMS["hqla_w"] >= 40 - 1e-6                             # LCR
    for s in range(6):                                                         # survival, all s
        assert survival_value(x, e, k, inp["scen_dy"][s], 30.0, h) >= PARAMS["c_min_dep"] * 400 - 1e-6
    assert cet1_shock_loss(x, h) <= PARAMS["cet1_hit_cap"] * 500 + 1e-6        # CET1 hit (net of hedge)
    assert h <= PARAMS["swap_max_share"] * (x[3] + x[4]) + 1e-6                # hedge designation


def test_swap_hedge_offsets_rate_not_spread():
    dy = np.array([0, 0.02, 0.02, 0.02, 0.02])
    assert swap_value(dy) > 0                                                  # payer gains when rates rise
    x = np.array([0, 0, 0, 10.0, 10.0])
    assert cet1_shock_loss(x, 10.0) < cet1_shock_loss(x, 0.0)                  # hedge lowers the hit
    assert cet1_shock_loss(np.array([0, 0, 0, 0, 10.0]), 10.0) > 0             # spread shock stays


def test_infeasible_is_reported_not_hidden():
    sol = solve(toy(scen_demand=np.full(6, 500.0)))                            # impossible stress
    assert sol["ok"] and sol["status"] == "HARD_BREACH" and sol["slack"]["survival"] > 1


def test_ledger_stock_flow():
    x, aoci = np.array([30, 10, 20, 20, 20.0]), np.zeros(5)
    led = ledger_step(x, aoci, b=15, k=5, sell_frac=np.zeros(5), tc=0.01, y0=Y0,
                      dy=np.array([0, 0.005, 0.01, 0.01, 0.012]), res_rate=0.04, ff=0.039,
                      d_nf=-7.0, d_rest=0.3)
    # pool_{t+1} = pool_t + (1 - tax) pnl + dNF + d_rest   (borrowing unchanged)
    assert abs(led["x"].sum() - (100 + (1 - PARAMS["tax"]) * led["pnl"] - 7.0 + 0.3)) < 1e-9
    assert led["x"][0] < x[0]                                   # deposit outflow hits cash first
    assert np.allclose(led["x"][1:] - x[1:], led["aoci"][1:])   # securities move only by price


def test_m0_reproduces_actual_equity():
    log = ROOT / "results" / "bt_log_dev.csv"
    if not log.exists():
        return
    d = pd.read_csv(log)
    m0 = d[d.strategy == "M0"].set_index("qtr")["equity"]
    p = pd.read_csv(ROOT / "data" / "raw" / "fdic_panel.csv")
    p = p[p.CERT == 6548]
    p["qtr"] = pd.to_datetime(p["REPDTE"].astype(str)).dt.to_period("Q").astype(str)
    actual = p.set_index("qtr")["EQTOT"] / 1e6
    assert np.allclose(m0.values, actual.reindex(m0.index).values, atol=1e-6)


def test_execution_covers_trough_and_keeps_identity():
    """C(t+1) = C(t) + inflows + settled sales + settled borrowing - outflows, with C >= 0:
    a 25bn outflow against 5bn of reserves is met by bills first, then secured borrowing,
    and the pool identity (sum x - b moves only by the after-tax execution cost) holds."""
    x = np.array([5.0, 8.0, 10.0, 10.0, 30.0])
    flows = {"coupons_interest": 1.0, "exogenous_net_funding": -25.0}
    x_end = x.copy(); x_end[0] += sum(flows.values())                    # -19: negative cash
    ex = execute_liquidity(x_end, np.zeros(5), b=2.0, k=0.0, flows=flows, res_start=5.0,
                           lendable=10.0, ff=0.04)
    assert abs(ex["trough"] - (-20.0)) < 1e-9 and ex["shortfall"] == 0
    assert ex["acts"]["sell_bill"] == 8.0 and abs(ex["acts"]["borrow"] - 12.0) < 1e-9
    assert ex["x"][0] >= 0
    lhs = ex["x"].sum() - ex["b"]
    assert abs(lhs - (x_end.sum() - 2.0 - (1 - PARAMS["tax"]) * ex["cost"])) < 1e-9


def test_execution_reports_unresolved_shortfall():
    x = np.array([0.0, 0.0, 0.0, 0.0, 1.0])
    flows = {"exogenous_net_funding": -50.0}
    x_end = x.copy(); x_end[0] -= 50
    ex = execute_liquidity(x_end, np.zeros(5), b=0.0, k=0.0, flows=flows, res_start=0.0,
                           lendable=0.0, ff=0.04)
    assert ex["shortfall"] > 45                                                  # never netted away


def test_attribution_flags_binding_constraints():
    sol = solve(toy(exp_dy=np.array([0, -0.01, -0.01, -0.01, -0.01])))        # rally: wants duration
    att = sol["attrib"]
    assert set(att) >= {"lcr", "survival", "cet1", "collateral", "turnover", "hedge", "cash_floor"}
    assert any(a["binding"] for a in att.values())
    for a in att.values():
        assert a["slack"] > -1e-6 and a["shadow"] > -1e-6                        # signs




# ------------------------------------------------------------------ v6
from alm_mp import solve_mp  # noqa: E402


def mp_toy(**kw):
    return dict(toy(**kw), eq=10.0, cet1=40.0, mbs_ref=20.0)


def test_mp_horizon1_equals_single_period():
    old = PARAMS["mp_horizon"]
    PARAMS["mp_horizon"] = 1
    try:
        a, b = solve(toy()), solve_mp(mp_toy())
    finally:
        PARAMS["mp_horizon"] = old
    assert abs(a["exp_ret"] - a["tc"] - (b["exp_ret"] - b["tc"])) < 1e-8


def test_mp_plan_is_stock_flow_consistent():
    sol = solve_mp(mp_toy())
    assert sol["ok"] and sol["status"] == "ok"
    for tau, p in enumerate(sol["plan"]):
        assert abs(p["x"].sum() - p["b"] - p["E"] - 90.0) < 1e-6              # pool identity
        if tau:                                                                 # equity roll
            prev = sol["plan"][tau - 1]
            assert abs(p["E"] - prev["E"] - (1 - PARAMS["tax"]) * prev["pnl"]) < 1e-6


def test_mp_value_of_planning_nonnegative():
    sp = solve(toy())
    free, fixed = solve_mp(mp_toy()), solve_mp(dict(mp_toy(), fix0=sp))
    assert fixed["ok"] and free["plan_value"] >= fixed["plan_value"] - 1e-8


def test_dedication_and_immunization():
    d = solve(dict(toy(), dedicate=True))
    assert d["x"][0] + d["x"][1] - d["e"][1] >= 30.0 + PARAMS["c_min_dep"] * 400 - 1e-6
    m = solve(dict(toy(), immunize=True))
    assert abs(PARAMS["dur"] @ m["x"] - PARAMS["dur"][3] * m["h"] - 0.25 * m["b"]) < 1e-6


def test_cash_flow_nodes_hold_in_time():
    from alm import CF_NODES, cash_by_node
    inp = toy(x_prev=np.array([5, 0, 0, 0, 95.0]))
    sol = solve(dict(inp, cf_nodes=1.0))
    assert sol["ok"] and sol["status"] == "ok"
    for s in range(6):
        m = cash_by_node(sol["x"], sol["e"], sol["k"], inp["scen_dy"][s], 30.0, sol["h"])
        for n, _ in CF_NODES:
            assert m[n] >= PARAMS["c_min_dep"] * 400 - 1e-6        # every payment node, every s


def test_mp_with_cash_flow_layer_h1_equals_single_period():
    old = PARAMS["mp_horizon"]
    PARAMS["mp_horizon"] = 1
    try:
        inp = toy(x_prev=np.array([5, 0, 0, 0, 95.0]))
        a = solve(dict(inp, cf_nodes=1.0))
        b = solve_mp(dict(inp, eq=10.0, cet1=40.0, mbs_ref=20.0, cf_nodes=1.0))
    finally:
        PARAMS["mp_horizon"] = old
    assert a["status"] == b["status"] == "ok"
    assert abs(a["exp_ret"] - a["tc"] - (b["exp_ret"] - b["tc"])) < 1e-8



def test_lcr_level2_cap():
    """Level 2 counts at most 2/3 of Level 1 (40% of HQLA); GNMA MBS are Level 1."""
    from alm import lcr
    x, e = np.array([10.0, 0, 0, 0, 100.0]), np.zeros(5)
    assert abs(lcr(x, e, 0.0, 10.0) - (10 + 10 * 2 / 3) / 10) < 1e-12      # capped
    assert abs(lcr(x, e, 0.0, 10.0, gnma=1.0) - 11.0) < 1e-12              # all Level 1
    old = PARAMS["l2_cap"]
    PARAMS["l2_cap"] = 1.0
    try:
        assert abs(lcr(x, e, 0.0, 10.0) - (10 + 85) / 10) < 1e-12          # no cap
    finally:
        PARAMS["l2_cap"] = old


def test_lp_respects_level2_cap():
    """Rich MBS carry, no capital limit: without the cap the LP counts MBS for the whole LCR;
    with it, Level 1 must cover at least 60% of the requirement (5/3 L1 >= LCR_min x NCO)."""
    from alm import lcr, lcr_levels
    inp = toy(x_prev=np.array([10, 0, 0, 0, 90.0]), y0=np.array([0.01, 0.012, 0.015, 0.02, 0.07]),
              nco=60.0, scen_demand=np.full(6, 1.0), lendable=100.0, rwa=1e5)
    sol = solve(inp)
    assert sol["status"] == "ok"
    l1, l2 = lcr_levels(sol["x"], sol["e"], 0.0)
    assert 5 / 3 * l1 >= PARAMS["lcr_min"] * inp["nco"] - 1e-6
    assert lcr(sol["x"], sol["e"], 0.0, inp["nco"]) >= PARAMS["lcr_min"] - 1e-6
    old = PARAMS["l2_cap"]
    PARAMS["l2_cap"] = 1.0
    try:
        free = solve(inp)
    finally:
        PARAMS["l2_cap"] = old
    l1f, _ = lcr_levels(free["x"], free["e"], 0.0)
    assert 5 / 3 * l1f < PARAMS["lcr_min"] * inp["nco"] - 1.0              # the cap binds here
    assert lcr(free["x"], free["e"], 0.0, inp["nco"]) < PARAMS["lcr_min"]   # uncapped LP breaks it


def test_reserve_floor_holds_in_single_and_multi_period():
    """Operating cash floor: reserves >= res_floor_dep x deposits, on by default."""
    assert PARAMS["res_floor_dep"] > 0
    inp = dict(x_prev=np.array([5, 5, 5, 5, 80.0]))
    for sol in (solve(toy(**inp)), solve_mp(mp_toy(**inp))):
        assert sol["ok"] and sol["status"] == "ok", sol
        assert sol["x"][0] >= PARAMS["res_floor_dep"] * 400 - 1e-9


def test_mp_tracking_band_keeps_shares_near_reference():
    """-TR: every bucket's pool share stays within track_band of the reference (USB) share."""
    w = np.array([0.30, 0.10, 0.20, 0.20, 0.20])
    free, sol = solve_mp(mp_toy()), solve_mp(dict(mp_toy(), w_ref=w))
    assert sol["ok"] and sol["status"] == "ok", sol
    assert np.abs(free["x"] / free["x"].sum() - w).max() > PARAMS["track_band"] + 1e-6   # binds
    for p in sol["plan"]:
        assert np.all(np.abs(p["x"] / p["x"].sum() - w) <= PARAMS["track_band"] + 1e-7)


def test_committed_line_counts_only_from_day_30():
    """Days 1 and 7 must be met by reserves and Treasuries alone; the undrawn line k counts
    only from day k_day (30). Margins recomputed by hand, without k."""
    from alm import CF_DAYS, CF_NODES, survival_coeffs
    assert PARAMS["k_day"] == 30
    # MBS-heavy book, heavy run (D = 60), loose capital limits: with the old rule (k from day 1)
    # this toy relies on a $14.9bn line and its own cash falls $14.9bn short on days 1-7
    inp = dict(x_prev=np.array([5, 0, 0, 0, 95.0]), lendable=40.0, scen_demand=np.full(6, 60.0),
               nco=15.0, rwa=5000.0)
    ti, mi = toy(**inp), dict(mp_toy(**inp), cet1=400.0)
    for sol, i in [(solve(dict(ti, cf_nodes=1.0)), ti), (solve_mp(dict(mi, cf_nodes=1.0)), mi)]:
        assert sol["ok"] and sol["status"] == "ok", sol
        x, e, h = sol["x"], sol["e"], sol["h"]
        for s in range(6):
            v, margin = survival_coeffs(i["scen_dy"][s])
            for n, phi in CF_NODES:
                if n >= PARAMS["k_day"]:
                    continue
                own = ((x - e) * v * (CF_DAYS <= n)).sum() - e @ margin \
                    + min(swap_value(i["scen_dy"][s]), 0.0) * h - phi * i["scen_demand"][s]
                assert own >= PARAMS["c_min_dep"] * i["dep"] - 1e-6, (n, s, own)


def test_mp_shadow_prices_match_finite_differences():
    """Review item 7: the multi-period engine reports shadow prices. A shadow is the gain in the
    H-quarter planned return ($mn) from relaxing one limit by one natural unit at every stage."""
    inp = mp_toy(exp_dy=np.array([0, -0.01, -0.01, -0.01, -0.01]))             # rally: wants duration
    sol = solve_mp(inp)
    att = sol["attrib"]
    assert set(att) >= {"lcr", "survival", "cet1", "capital", "collateral", "turnover", "hedge", "cash_floor"}
    for a in att.values():
        assert a["slack"] > -1e-6 and a["shadow"] > -1e-6
    lcr_inp = mp_toy(nco=105.0)                                                  # LCR binds here
    assert solve_mp(lcr_inp)["attrib"]["lcr"]["binding"] and att["cet1"]["binding"]
    # small steps: a dual is a local derivative, so a large step can cross an LP breakpoint
    for key, param, step, case in [("cet1", "cet1_hit_cap", 0.00001, inp), ("lcr", "lcr_min", -0.001, lcr_inp)]:
        sol = solve_mp(case)
        old = PARAMS[param]
        PARAMS[param] = old + step                                               # relax by one unit
        try:
            relaxed = solve_mp(case)
        finally:
            PARAMS[param] = old
        unit = 0.001 if key == "cet1" else 0.10                                 # 10bp cap, 10pp LCR
        fd = 1e3 * (relaxed["plan_value"] - sol["plan_value"]) * unit / abs(step)
        shadow = sol["attrib"][key]["shadow"]
        assert shadow > 1.0 and abs(fd - shadow) < 1e-3 * abs(fd), (key, fd, shadow)


# ---------------------------------------------------------------- review items 6 and 14
import review_checks as rc  # noqa: E402


def test_reg_cet1_rebuild_matches_ledger():
    """Item 6: CET1 rebuilt from logged earnings equals the ledger's own CET1 at the next decision."""
    d = rc.log("oos")
    P = rc.reg_cet1_paths(d, rc.usb_cet1())
    for m in [rc.MAIN, "M0-H", "DED"]:
        g = P[P["strategy"] == m].reset_index(drop=True)
        nxt = d[d["strategy"] == m]["cet1_dec_bn"].values[1:]
        assert np.allclose(g["cet1_bn"].values[:-1], nxt, atol=1e-9), m
        assert np.allclose(g["pct_designated"], d[d["strategy"] == m]["cet1_ex_aoci_pct"], atol=1e-12)


def test_reg_cet1_undesignated_adds_after_tax_swap_marks():
    """Item 6: undesignated swaps put their after-tax mark-to-market into CET1; designated ones,
    if fully effective, do not. Ineffectiveness within 80-125% moves CET1 by -25%..+20% of the mark."""
    d = pd.DataFrame({"qtr": ["2015Q1", "2015Q2"] * 2, "strategy": ["M0"] * 2 + ["X"] * 2,
                      "nii": [1.0, 1.0, 1.2, 0.8], "realised_gain": 0.0, "tc": 0.0, "exec_cost": 0.0,
                      "flow_swap_margin": [0.0, 0.0, 2.0, -1.0], "cet1_ex_aoci_pct": [10.0, 10.0, 0, 0]})
    cet1 = pd.Series({"2015Q2": 50.0, "2015Q3": 51.0})
    d.loc[d["strategy"] == "X", "cet1_ex_aoci_pct"] = 100 * (np.array([50.0, 51.0]) + .79 * np.array([.2, 0.0])) / 500
    P = rc.reg_cet1_paths(d, cet1, tax=0.21).set_index(["strategy", "qtr"])
    x = P.loc["X"]
    assert np.allclose(x["rwa"], 500.0)
    assert np.allclose(x["pct_undesignated"] - x["pct_designated"], 100 * .79 * np.array([2.0, 1.0]) / 500)
    assert np.allclose(x["pct_ineff_lo"] - x["pct_designated"], -0.25 * (x["pct_undesignated"] - x["pct_designated"]))
    assert np.allclose(x["pct_ineff_hi"] - x["pct_designated"], 0.20 * (x["pct_undesignated"] - x["pct_designated"]))
    m0 = P.loc["M0"]
    assert np.allclose(m0["pct_undesignated"], m0["pct_designated"])


def test_reg_cet1_table_usb_book_is_its_reported_ratio():
    """Item 6: in the summary, USB's book (M0) has no swaps, so every treatment gives its own path
    and a zero gap; the model rows carry the gap to M0."""
    T = rc.reg_cet1_table()
    m0 = T[T["strategy"] == "M0"]
    assert np.allclose(m0[["gap_min_pp", "gap_max_pp", "gap_sd_change_pp"]], 0.0)
    assert set(T["treatment"]) == {"designated", "undesignated", "designated, 80% effective", "designated, 125% effective"}
    assert len(T) == 3 * 3 * 4
    # bound on the designated approximation: after-tax realised gains, summed in absolute value
    assert (T["realised_abs_pp"] >= 0).all() and T["realised_abs_pp"].notna().all()


def test_mp_robustness_base_row_matches_main_results():
    """Item 14: the robustness table reads the multi-period main model from every tagged run."""
    R = rc.mp_robustness()
    assert len(R) == 3 * len(rc.ROBUST_CHECKS)
    base = R[(R["check"] == "base") & (R["window"] == "Test A")].iloc[0]
    s = pd.read_csv(rc.RES / "bt_summary_oos.csv").set_index("strategy")
    assert np.isclose(base["main_cum_pnl"], s.loc[rc.MAIN, "cum_pnl_bn"])
    assert np.isclose(base["main_vol"], s.loc[rc.MAIN, "pnl_vol_bn"])
    assert np.isclose(base["vol_vs_M0H"], s.loc[rc.MAIN, "pnl_vol_bn"] - s.loc["M0-H", "pnl_vol_bn"])
    assert base["cet1_binding_q"] == 30                       # at the limit in every Test A quarter
    val = R[(R["check"] == "base") & (R["window"] == "Validation")].iloc[0]
    assert val["cet1_binding_q"] == 12                        # one Validation quarter sits below it


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("passed", name)
