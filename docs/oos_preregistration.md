# Pre-registration: strict out-of-sample test of the decision system

Written 2026-12-11 01:46, **before** any run of the decision layer on the test window.
No file `results/*oos*` existed at this time.

## 1. What is tested

The full decision system — F1 rate scenarios → F2 rate-conditional deposit stress → C2 LP with
hard LCR and 90-day survival constraints → C1 stock-flow ledger — run on USB for decision
dates **2015Q1 to 2022Q2** (realised 2015Q2 to 2022Q3, 30 quarters).

Until now the decision layer (C1/C2 backtest) has been run only on 2022Q3–2025Q3 (development)
and 2025Q4–2026Q2 (holdout, already seen in v3, so no longer clean). All design choices of
this round were made on the development window:

| Choice | Made on |
|---|---|
| Two-phase hard constraints | Design (no data) |
| F2 = quantile XGBoost | Pinball loss on targets 2012–2025 |
| Pay-fixed swap limit 50% of 5y notes + MBS | Development 2022Q3–2025Q3 |
| MBS spread stress 54bp | 95th percentile of quarterly changes 2002–2014 |
| CET1-hit cap = USB's own worst-IRRBB hit at the first decision date | Design rule, re-applied at 2015Q1 |

**Honest limits of independence.** The *forecast* layers are real-time: F1 is re-estimated
each year on data up to the origin, and F2 trains only on targets ≤ t−1. Their forecast
*scores* over 2015–2022 were part of the model comparison (F2 XGB was chosen on 2012–2025
pinball loss), so the forecasts themselves are not new information. What has never been
looked at is how the **decisions** perform in this window. Three inputs are proxies:

1. **LCR rows before 2022Q3.** USB's LCR rows are not in our data before 2022Q3. The
   2022Q3 rates (per $ of deposits) are held constant and flagged `lag_ok = False`. This uses
   a later disclosure, but only as fixed structural ratios, not as a signal about the window.
2. **Reserve rate.** Interest on excess reserves (FRED IOER) is used until 2021Q2, then IORB.
3. **HTM is zero 2019Q4–2021Q3.** USB reclassified its HTM securities, so HQLA outside the
   pool is 0 in those quarters. This is a conservative choice.

## 2. Frozen configuration

- Code: `src/alm.py` and `src/backtest.py` as hashed below.
- PARAMS are the defaults in `alm.py`:
  - `swap_max_share` = 0.5
  - `mbs_spread_shock` = 0.0054
  - `c_min_dep` = 0.01
  - `lcr_min` = 1
  - `loan_lendable` = 0.6
  - `max_trade` = 0.25
- Strategies: the M0 and M1 benchmarks, plus the six factorial strategies; **main = VAR-XGB**.
- Command: `python src/backtest.py oos`, then `python src/bt_robustness.py oos`.
- Sensitivities, also run once and reported whatever they show:
  - `swap_max_share=0`
  - `loan_lendable=0.1 c_min_dep=0.05`

SHA-256 of the frozen files:

```
401d157edfc0756ba3dca183d8898957741e7dd4c6843bf15bcd5f20d38c16b7  src/alm.py
722ab8a618bd28a967c7a8c536f9dba41214d5e835601e26c824a464d79b83e1  src/backtest.py
421aa9776ea96caedd533078068bae69e99be87bff011efecad5a95d8cb25c4a  src/bt_robustness.py
c180895c61ec260a779cd255b905f3003d7a41f61ea29a17c98c913de1bc129d  results/f1_forecasts_dev.csv
0b1d179e8c111415458a111307fb875f0749f914f95583c6b516293cfe816608  results/f2c_usb_grid_dev.csv
efc408902cfbf26ac3f6667f48094ac73dc68b5565398aca134ca914220ea8b8  data/raw/usb_lcr_rows.csv
```

## 3. Hypotheses and pass/fail rules (main strategy VAR-XGB vs M0 = USB actual)

| # | Hypothesis | Pass if |
|---|---|---|
| H1 | Feasibility: the hard constraints hold every quarter | 0 quarters with status `HARD_BREACH` and LCR ≥ 1.00 in every quarter |
| H2 | Realised liquidity: the model's buffer survives the realised quarter | Reserves at quarter end > 0 in every quarter (no realised cash shortfall) |
| H3 | Return | Cumulative pool P&L of VAR-XGB ≥ M0 (point estimate). "Significant" only if the 90% block-bootstrap interval excludes 0 |
| H4 | Risk | Quarterly P&L volatility of VAR-XGB ≤ M0 |
| H5 | Capital-risk budget | Maximum CET1 hit under the IRRBB shocks ≤ the cap (by construction; checked) |
| H6 | Survival under the common yardstick | Minimum common-stress survival margin ≥ 0 |

**Secondary, descriptive only (no pass/fail):**

- XGB-XGB vs VAR-XGB (does ML help in F1?)
- VAR-LIN vs VAR-XGB (does ML help in F2?)
- VAR-XGB-0 vs VAR-XGB (does the F1→F2 link matter?)
- FWD-XGB vs VAR-XGB
- M1 (static) vs VAR-XGB

**Commitment.** The results are reported as they come out. A failure is reported as a
failure. No parameter, strategy or code change is made after seeing them. Any later change
would make a new, different test that cannot reuse this window.

## 4. Post-run audit note

After the single OOS run, `src/alm.py` and `src/backtest.py` were edited once more. The edit
added the parameter `res_floor_dep` (default 0, so it is inactive in the frozen configuration).
The hashes above therefore describe the code **as run**. With the edited code,
`python src/backtest.py oos` was re-run, and `bt_log_oos.csv` and `bt_summary_oos.csv` came out
byte-identical to the original output (same md5). Results: docs/system_v4_report.md, section 6.
