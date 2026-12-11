"""Checks for the C1 engine and C2 LP.   Run:  python tests/test_alm.py  (or pytest)"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from alm import PARAMS, bucket_returns, check_identity, solve  # noqa: E402


def test_identity_raises_on_gap():
    check_identity(100, 50, 300, 50, 400, 30, 20, 50)          # 500 = 500
    try:
        check_identity(101, 50, 300, 50, 400, 30, 20, 50)
    except AssertionError:
        return
    raise AssertionError("identity gap not detected")


def test_bucket_returns_signs():
    r = bucket_returns(np.array([0.04, 0.04, 0.04, 0.04]), np.array([0, 0.01, 0.01, 0.01]), 0.04)
    assert r[0] == 0.01 and r[3] < r[2] < r[1]                   # longer bucket loses more when rates rise


def test_lp_respects_constraints():
    S = 50
    rng = np.random.default_rng(0)
    scen_dy = np.column_stack([np.zeros(S), rng.normal(0, 0.005, (S, 3))])
    sol = solve(pool_fixed=100, x_prev=np.array([40, 10, 30, 20.0]), equity=80, assets=600, dep=500,
                hqla_ex=0.0, y0=np.array([0.04, 0.042, 0.04, 0.041]), res_rate=0.04, ff=0.04,
                exp_dy=np.zeros(4), scen_dy=scen_dy, scen_g=rng.normal(0, 2, S))
    assert sol["ok"], sol
    x, b = sol["x"], sol["b"]
    assert abs(x.sum() - b - 100) < 1e-6                         # pool identity
    nco = PARAMS["nco_to_dep"] * 500
    assert x.sum() >= PARAMS["lcr_min"] * nco - 1e-6             # LCR
    assert PARAMS["dur"] @ x * PARAMS["basel_shock"] <= PARAMS["loss_cap_eq"] * 80 + 1e-6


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("passed", name)
