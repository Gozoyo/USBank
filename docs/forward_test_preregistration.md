# Pre-registration: forward test of the v5 system (decision 2026Q3, outcome 2026Q4)

Written 2026-12-11. The decision was recorded on the same day, **before** any outcome existed.
USB's 2026Q4 Call Report will be published around the end of January 2027.

## Why a forward test

By v5, every historical window has been looked at:

| Window | Status |
|---|---|
| 2022Q3–2025Q3 | Development |
| 2025Q4–2026Q2 | Holdout, seen in v3 |
| 2015Q1–2022Q2 | v4 strict OOS. Its failure motivated the v5 changes, so a v5 evaluation on it is post-hoc |

The only clean evidence left for v5 is a decision whose outcome nobody, including us, can see
yet.

## Frozen inputs (nothing re-estimated)

- F1: frozen holdout models, fitted on data through 2025-12. Forecast origin 2026-09, horizon 3 months.
- F2: frozen holdout models, fitted on targets through 2025Q3. USB features as of 2026Q3; target 2026Q4.
- C1/C2: v5 defaults in `src/alm.py` and `src/backtest.py`:
  - Liquidity Execution Module on;
  - real-time shrinkage λ;
  - swap limit 50%;
  - MBS spread shock 54bp;
  - `cash_min` 0.
- Start point: USB's actual 2026Q3 sheet (M0 holdings). CET1-hit cap = USB's own hit at 2026Q3.

The recorded decision (`results/bt_log_forward.csv`, $bn):

| | Reserves | Bills | 2y | 5y | MBS | Secured borrowing | Pay-fixed swaps | LCR | 90-day survival margin | IRRBB CET1 hit |
|---|---|---|---|---|---|---|---|---|---|---|
| USB actual (M0) | 48.8 | 0 | 7.5 | 15.0 | 57.1 | 8.3 | 0 | 0.92* | 37.3 | 175bp |
| Model (VAR-XGB) | 34.5 | 0 | 7.5 | 15.0 | 77.0 | 13.9 | 37.8 | 1.00 | 45.9 | 175bp |

\* This is our LCR approximation of USB's actual sheet; it is not USB's disclosed LCR.

Also recorded:

- Shrinkage λ: (L, S, C) = (0.00, 0.55, 0.13).
- F2 XGB 5% quantile of USB's 2026Q4 deposit growth, worst case across scenarios: −2.94%.

SHA-256:

```
5e154972a0367b2030af26512e3ad317763f4e6e3c62a9ec75bdaf1e2f396879  src/alm.py
a7f6bc8d0459b014b4cfcc7ec3c5d2e820eea706e08d3a6656391057f0862e31  src/backtest.py
aa4c63551b1e88e5295aff42570004e514655e1ed25b84c90c3a67b8b3a8bcd8  src/forward_test.py
1c16d5932b87cec327c0040c4c871f2f718b144da6f772c05e9dcab69bffe827  results/bt_log_forward.csv
4ace8f395bb7e37db51da4b07110d1c7f6f640777c48f84aef5750cd4633e1e3  results/f1_forecasts_forward.csv
e9badf547a90a4ba9bed6c518c541521d7e2396fd88c8e58657c2d2be2d64f5f  results/f2c_usb_grid_forward.csv
```

## Evaluation (once 2026Q4 data are published)

1. `python src/collect_data.py`, then `python src/build_panel.py` and `python src/collect_data.py usb_extra`.
2. `python src/backtest.py forward`. With 2026Q4 in the data, the same decision is realised
   through the C1 ledger and the execution module.

**Pre-registered checks.** A single quarter cannot establish a return advantage, so the
checks focus on whether the liquidity logic holds:

| # | Check | Pass if |
|---|---|---|
| F-1 | Execution | Cash ≥ 0 after execution; unresolved shortfall = 0 |
| F-2 | Deposit stress | USB's realised 2026Q4 deposit growth ≥ the F2 XGB 5% quantile read at the realised (Δ3m, Δ10y) rate change. A failure is a 1-in-20 event if the model is calibrated |
| F-3 | Survival | Realised net outflow (deposits + other non-financing flows) ≤ the 90-day liquidity value C(x, s) of the recorded position under the closest scenario |
| F-4 | Descriptive only | Realised pool P&L of the model vs M0 |

**Extension protocol.** Code stays frozen at these hashes. Each new quarter follows the
same four checks:

1. Append the decision for t = 2026Q4, 2027Q1, …, using `forward_test.py` with the
   origin advanced by one quarter.
2. Record it before the quarter's outcome is published.
3. Evaluate the four checks once the outcome is out.

## Amendment 1 (2026-12-12): LCR rule correction, decision re-recorded

A review found that the LCR omitted two HQLA rules (12 CFR 249.20–21): the 40% cap on
Level 2 assets, and Ginnie Mae MBS as Level 1. Both are now in `src/alm.py`, `src/alm_mp.py`
and `src/backtest.py`. This is a correction of the regulatory constraint, not a change made
in the light of any outcome. The 2026Q4 data do not exist yet, so the decision was re-recorded
on 2026-12-12, still **before** any outcome. F1 and F2 inputs are unchanged (same hashes).

Re-recorded decision (`results/bt_log_forward.csv`, $bn):

| | Reserves | Bills | 2y | 5y | MBS | Secured borrowing | Pay-fixed swaps | LCR | 90-day survival margin | IRRBB CET1 hit |
|---|---|---|---|---|---|---|---|---|---|---|
| USB actual (M0) | 48.8 | 0 | 7.5 | 15.0 | 57.1 | 8.3 | 0 | 0.95* | 37.3 | 175bp |
| Model (VAR-XGB) | 29.3 | 0 | 7.5 | 15.0 | 77.0 | 8.7 | 37.8 | 1.00 | 40.7 | 175bp |
| Model, v7 main (VAR-XGB-MP-CF) | 27.7 | 0 | 27.4 | 15.0 | 57.1 | 7.1 | 8.5 | 1.00 | 42.2 | 175bp |

\* Our LCR approximation of USB's actual sheet, not USB's disclosed LCR.

The checks F-1 to F-4 are unchanged and apply to the v7 main as well as to VAR-XGB. New
hashes (the frozen code is now these versions):

```
fe13019936af221ca55b800252ec7bf1bcfa4a195afec2fb1ce3bf880363d0f9  src/alm.py
af24b397fdea2cd2c3a0c6beca18e7ba9f6883be7bd13bcd26cebccd716dc70c  src/alm_mp.py
a6449af943d023275c286b6f2d5d25bbcad6965fd826641bebc3d1b2d30a91c3  src/backtest.py
aa4c63551b1e88e5295aff42570004e514655e1ed25b84c90c3a67b8b3a8bcd8  src/forward_test.py
97324849da608f2a30c2d693501a82edbb305b7931b0b8f0a8faad05576a4d65  results/bt_log_forward.csv
4ace8f395bb7e37db51da4b07110d1c7f6f640777c48f84aef5750cd4633e1e3  results/f1_forecasts_forward.csv
e9badf547a90a4ba9bed6c518c541521d7e2396fd88c8e58657c2d2be2d64f5f  results/f2c_usb_grid_forward.csv
```

## Amendment 2 (2026-12-12): benchmark with USB's hedges; LCR disclosure gap

Two changes, still before any outcome exists. Neither changes a recorded decision: the
decisions in Amendment 1 are unchanged.

- A second benchmark, **M0-H** (USB's actual book plus its disclosed pay-fixed fair-value-hedge
  swaps, from its 10-K and 10-Q filings), is added as an extra row of `bt_log_forward.csv`.
- The missing 2023Q3 LCR disclosure is now carried forward from 2023Q2 instead of
  interpolated, and the 2023Q4 disclosure was added. This affects only the 2023Q4 and 2024Q1
  decisions of the backtest, not the 2026Q3 decision, which uses the 2026Q2 disclosure.

New hashes:

```
d6c9c3a53a9cb79e5bb42042ab7e069358536b7e7ab9d7dd7ff8b25c43061396  src/backtest.py
cf6b43f5fd53529f1d3566a8a87c9b20adf9264ac1f683d31c6408bf4d636ce1  results/bt_log_forward.csv
```

## Amendment 3 (2026-12-13): liquidity fixes (PR #3), decision unchanged

PR #3 added two liquidity rules to C2: reserves of at least 3.6% of deposits (`res_floor_dep`),
and the committed line counts as cash only from day 30 (`k_day`). The 2026Q3 decision was re-run
with both rules (`python src/forward_test.py`, F1/F2 still frozen). **The implemented decision
(stage 0) is identical** to Amendment 1, to every digit, for every strategy: reserves $27.7bn are
already above the floor (3.6% × $541.9bn = $19.5bn), and the decision used no committed line.
Only the unimplemented plan stages 1–3 of the multi-period strategies change: their planned
reserves now stay at the $19.5bn floor instead of falling to zero. The new near-USB variant
`VAR-XGB-MP-CF-TR` is a supporting check, not part of the pre-registered set. The record of
Amendment 1 is kept unchanged in `results/bt_log_forward_prereg_v7.csv`; `results/bt_log_forward.csv`
is the re-run. Checks F-1 to F-4 apply unchanged and are scored on stage 0.
