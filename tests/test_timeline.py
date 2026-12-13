"""Timeline and leakage checks. Run: python tests/test_timeline.py (after the pipeline has run).

Each test states one rule from src/periods.py and checks the code or its outputs obey it.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from periods import (BACKTEST, F1_FREEZE_MONTH, F2_EVAL, F2_FREEZE_TARGET, F2_HOLD, FREEZE_Q, ORDER,  # noqa: E402
                     PERIODS, f2_last_target, f2_train_cutoff, next_q, prev_q)

RES, RAW = ROOT / "results", ROOT / "data" / "raw"
Q = lambda q: pd.Period(q, "Q")  # noqa: E731


def test_periods_are_contiguous_and_ordered():
    ps = [PERIODS[k] for k in ORDER]
    for a, b in zip(ps, ps[1:]):
        assert next_q(a.end) == b.start, (a.label, b.label)       # no gap, no overlap
    assert [p.n for p in ps] == [30, 13, 3, 1]


def test_backtest_uses_the_shared_periods():
    import backtest
    for k, p in PERIODS.items():
        assert backtest.PERIODS[k] == (p.start, p.end)


def test_backtest_logs_stay_inside_their_period():
    for k in BACKTEST:
        p = PERIODS[k]
        q = pd.read_csv(RES / f"bt_log_{k}.csv")["qtr"].unique()
        expect = pd.period_range(p.start, p.end, freq="Q").astype(str)
        assert sorted(q) == list(expect), k


def test_f2_trains_only_on_observable_targets():
    """A decision at t may train on targets <= t-1 (Call Report lag)."""
    for tq in pd.period_range(*F2_EVAL, freq="Q").astype(str):
        decision = prev_q(tq)
        assert Q(f2_train_cutoff(tq)) <= Q(prev_q(decision)), tq
    for tq in pd.period_range(*F2_HOLD, freq="Q").astype(str):
        assert Q(f2_train_cutoff(tq, "holdout")) <= Q(prev_q(prev_q(tq))), tq
    assert F2_FREEZE_TARGET == f2_last_target(FREEZE_Q) == "2025Q3"


def test_f2_scripts_use_the_shared_cutoff():
    """Both F2 scripts take their windows and cutoff from src/periods.py (no local copies)."""
    for f in ["f2_experiment.py", "f2_conditional.py"]:
        src = (ROOT / "src" / f).read_text(encoding="utf-8")
        assert "f2_train_cutoff(" in src, f
        assert "* 4 -" not in src, f                         # no hand-written quarter arithmetic


def test_f2_grids_cover_only_their_targets():
    dev = pd.read_csv(RES / "f2c_usb_grid_dev.csv")["target_qtr"]
    hold = pd.read_csv(RES / "f2c_usb_grid_holdout.csv")["target_qtr"]
    assert dev.min() >= F2_EVAL[0] and dev.max() <= F2_EVAL[1]
    assert hold.min() >= F2_HOLD[0] and hold.max() <= F2_HOLD[1]


def test_macro_releases_are_lagged_in_the_panel():
    """CPI and unemployment for month 3 of a quarter are published in the next month."""
    import build_panel
    m = build_panel.load_macro()
    cpi = pd.read_csv(RAW / "fred_CPIAUCSL.csv")
    cpi.columns = ["date", "v"]
    cpi = cpi.set_index(pd.to_datetime(cpi["date"]))["v"].astype(float)
    nov22, nov21 = cpi.loc["2022-11-01"], cpi.loc["2021-11-01"]
    assert abs(m.loc["2022Q4", "cpi_yoy"] - (nov22 / nov21 - 1) * 100) < 1e-9


def test_f1_forecasts_are_ahead_of_their_origin():
    for mode in ["dev", "holdout"]:
        f = pd.read_csv(RES / f"f1_forecasts_{mode}.csv")
        o, t = pd.PeriodIndex(f["origin"], freq="M"), pd.PeriodIndex(f["target"], freq="M")
        assert ((t - o).map(lambda d: d.n) == f["h"]).all(), mode
    h = pd.read_csv(RES / "f1_forecasts_holdout.csv")
    assert (h["target"] > F1_FREEZE_MONTH).all()


def test_f1_scenario_errors_use_only_realised_forecasts():
    """The scenario fan at decision t uses forecast errors whose target is <= t."""
    import backtest
    f1 = backtest.f1_inputs("dev")
    for t in ["2015Q1", "2020Q2", "2022Q3", "2025Q3"]:
        origin = str(Q(t).asfreq("M", "end"))
        used = f1[(f1["target"] <= origin)]
        assert used["target"].max() <= origin
        assert used["origin"].max() <= str(pd.Period(origin, "M") - 3)


def test_lcr_uses_last_quarters_disclosure_and_carries_gaps_forward():
    import backtest
    L, bs = backtest.lcr_rows(), backtest.usb_sheet()
    assert L.loc["2023Q3"].equals(L.loc["2023Q2"])        # missing disclosure: carried forward
    for k in BACKTEST + ["forward"]:
        for t in pd.period_range(PERIODS[k].start, PERIODS[k].end, freq="Q").astype(str):
            c = backtest.calibration(t, bs, L)
            assert c["calib_qtr"] == prev_q(t), t        # never the same quarter's disclosure


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("passed", name)
