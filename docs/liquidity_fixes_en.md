# Liquidity fixes for the main model (VAR-XGB-MP-CF)

What this change covers, and how to check it reproduces on your side.

**Status (2026-12-13): merged into `main` and fully rerun** (`python src/rerun_all.py`). The
expected numbers below reproduce exactly (110% LCR: 4.00 / 22.53 / 2.64). Main results at the 100%
legal minimum: cumulative P&L 3.83 / 22.56 / 2.65, volatility 1.83 / 1.36 / 0.64, execution
needed in 1 / 0 / 0 quarters (was 6 / 4 / 1). Bootstrap, sensitivity runs, v5/v6 tables, ML-value
and energy-case results, docs and both decks are updated. The 2026Q3 forward decision is unchanged
(`docs/forward_test_preregistration.md`, Amendment 3).

## Why

1. **No reserves.** The main model held $0 of reserves in 9 of 46 quarters, and its plan
   overdrew the Fed account in 8 quarters (worst −$19.6bn, 2022Q2), patched afterwards by the
   execution step. `res_floor_dep` was 0.
2. **Borrowing line counted as same-day cash.** The day 1/7/30 cash nodes counted the undrawn,
   committed line `k` from day 1. Without it, day-1 cash on the common stress fell short by up
   to $13.8bn.
3. **Figure.** `usb_vs_model.figure()` no longer drew USB with its disclosed hedges (M0-H).

## What changed

| Change | Where |
|---|---|
| Operating cash floor on by default: reserves ≥ 3.6% of deposits (the v4 report §8 proposal, calibrated on 2005–2014) | `src/alm.py`: `res_floor_dep` 0 → 0.036 |
| The committed line counts as cash only from day 30; days 1 and 7 must be met by reserves and Treasuries | `src/alm.py`: new `k_day` = 30, used in the cash-node rows of `alm.solve`, `alm_mp.solve_mp` and in `cash_by_node` |
| Near-USB variant (supporting check): each bucket's pool share within ±10 points of M0's | `src/alm_mp.py` (`track_band`, rows when `w_ref` is given); `src/backtest.py`: strategy `VAR-XGB-MP-CF-TR`, and `cf_nodes` now on for any name containing `-CF` |
| M0-H lines restored in the comparison figure (hedge notional, duration, cumulative P&L) | `src/usb_vs_model.py`, `figure()` |
| Tests: floor in both solvers; days 1 and 7 met without the line; band at every plan stage | `tests/test_alm.py` (3 new) |

Unchanged: the LCR rows (Level 2 cap, Ginnie Mae), M0 and M0-H, all data, F1/F2, the periods
in `src/periods.py`. The LCR legal minimum stays `lcr_min` = 1.00; the 110% management
buffer is a run setting, as in the existing `lcr_min=1.1` runs.

## Checking it on your side

Same model and periods as `src/periods.py`: Test A (oos) 2015Q1–2022Q2, Validation (dev)
2022Q3–2025Q3, Test B (holdout) 2025Q4–2026Q2.

```
python -m pytest tests
python src/backtest.py oos lcr_min=1.1      # and dev, holdout
python src/backtest.py oos                  # and dev, holdout (100% LCR)
```

Expected for VAR-XGB-MP-CF with `lcr_min=1.1` (oos / dev / holdout, $bn):

| | oos | dev | holdout |
|---|---|---|---|
| Cumulative P&L | 4.00 | 22.53 | 2.64 |
| P&L volatility | 1.83 | 1.36 | 0.64 |
| Quarters with zero reserves (`x_res` < 0.05) | 0 | 0 | 0 |
| Lowest reserves (`x_res`) | 12.34 | 18.89 | 19.51 |
| Lowest LCR | 1.10 | 1.10 | 1.10 |

M0 and M0-H are unchanged (P&L and LCR identical to main).

## Not rerun in the PR itself (done on main since, see Status above)

`bt_robustness.py` (bootstrap), the sensitivity runs, `compare_usb.py`, `usb_vs_model.py`
outputs, `v5_experiments.py`, `v6_experiments.py`, the docs' numbers and the deck. The 2026Q3
forward-test record was made with the previous model; it needs an amendment note or a new
record.

## Known reporting gap (predates this change)

`att_cash_floor_bind` is taken from the one-period solver, so it reads 0 for the multi-period
main model even when the floor binds (11 of 46 quarters at 110%).
