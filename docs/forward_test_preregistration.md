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
