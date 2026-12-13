# Timeline, information set and missing data

This document is the single reference for **when** things happen in the project. Every date
range in the code comes from `src/periods.py`; `tests/test_timeline.py` checks that the code
and its outputs obey the rules below.

![timeline](../results/fig_timeline.png)

## 1. One clock: the decision quarter

The system decides at the **end of decision quarter t** and holds the balance sheet through
quarter t+1. All periods are stated in decision quarters.

| What | Known at the end of t | Why |
|---|---|---|
| Treasury yields, fed funds, VIX, oil (daily) | through the last day of t | market data, real time |
| CPI, unemployment (monthly) | through the **second** month of t | released in the following month |
| USB's own balance sheet | at t | USB's treasury is the decision maker |
| Peer-bank Call Reports | through t−1 | filed about 30 days after quarter end |
| USB's LCR disclosure | through t−1 | published with the 10-Q, after quarter end |
| Deposit-growth targets for F2 training | through t−1 | target q needs the quarter-q Call Report |
| F1 forecast errors for the scenario fan | targets ≤ t | the realised curve is market data |

F2 forecasts the **target quarter t+1**. A forecast with target q therefore belongs to the
decision at q−1.

## 2. Evaluation periods

Models are always refitted with only the information available at each decision (rolling
origin). Every period is out-of-sample for its own forecasts. Data before 2015 are used for
training only.

| Period | Code key | Decision quarters | Quarters | F2 targets | Role | How much it influenced design |
|---|---|---|---|---|---|---|
| **Test A (back-test)** | `oos` | 2015Q1–2022Q2 | 30 | 2015Q2–2022Q3 | test | Pre-registered in v4. Its result motivated v5, so later versions evaluated on it are post-hoc |
| **Validation** | `dev` | 2022Q3–2025Q3 | 13 | 2022Q4–2025Q4 | validation | v5–v7 design choices (execution, payment nodes, multi-period LP, LCR rules) were made with these results in view |
| **Test B (holdout)** | `holdout` | 2025Q4–2026Q2 | 3 | 2026Q1–2026Q3 | test | F1 and F2 frozen at the end of 2025Q4; first evaluated in v3, so later designs had seen it |
| **Forward test** | `forward` | 2026Q3 | 1 | 2026Q4 | live test | Decision recorded before its outcome exists. **The only clean test** |

The code keys (`oos`, `dev`, `holdout`) remain in file names such as `results/bt_log_oos.csv`.
Documents and slides use the labels.

**Forecast-model evaluation (model selection) windows.** F1 and F2 were also compared as
forecasters:

| Module | Window | Unit | Frozen for Test B at |
|---|---|---|---|
| F1 | targets 2010-01 to 2025-12; holdout targets 2026-01 to 2026-11 | month | data through 2025-12 |
| F2 | targets 2015Q1–2025Q4 (decisions 2014Q4–2025Q3); holdout targets 2026Q1–Q3 | quarter | targets through 2025Q3 |

These windows span Test A and Validation. The choice of F1 (VAR with shrinkage) and F2
(rate-conditional quantile XGBoost) was made with their forecast errors in view, which is a
further reason Test A is not a clean test of the whole system.

## 3. Missing data and how each gap is handled

| Data | Missing | Handling | Effect |
|---|---|---|---|
| USB LCR disclosure | before 2022Q3 (no public table in our data) | 2022Q3 rates (per $ of deposits) held fixed for 2005–2022Q2 | parameter look-ahead in Test A; ×0.8 / ×1.2 / average tested, risk result unchanged |
| USB LCR disclosure | 2023Q3 | last disclosure (2023Q2) carried forward | no look-ahead; P&L unchanged |
| USB CET1 capital | before 2014Q1 | not needed: all periods start 2015 | none |
| USB pay-fixed swaps (M0-H benchmark) | quarters between year-end 10-K figures before 2025 | linear interpolation between disclosures | benchmark only, not a decision input |
| Peer Call Reports | rows with zero deposits, negative equity or securities (< 1.5%) | targets ≤ −80% dropped; only large peers used to fit | none on USB |
| Merger quarters | deposit jumps > 15% (USB 2008Q4, 2023Q2) | growth set to missing in F2 training | not deposit behaviour |
| FRED daily series | weekends and holidays | quarterly averages / quarter-end values | none |
| Realised outcomes | 2026Q4 onwards | forward test pending | outcome due about end of January 2027 |

Failed banks (Silicon Valley Bank, Signature, First Republic) are in the peer panel until their
last Call Report, so the F2 training data have no survivorship bias.

## 4. Leakage controls

| Rule | Where | Test |
|---|---|---|
| Periods contiguous, no overlap; backtest uses them | `src/periods.py`, `backtest.PERIODS` | `test_periods_are_contiguous_and_ordered`, `test_backtest_uses_the_shared_periods`, `test_backtest_logs_stay_inside_their_period` |
| F2 trains on targets ≤ t−1; holdout frozen at 2025Q3 | `periods.f2_train_cutoff`, used by both F2 scripts | `test_f2_trains_only_on_observable_targets`, `test_f2_scripts_use_the_shared_cutoff`, `test_f2_grids_cover_only_their_targets` |
| CPI and unemployment lagged one month | `build_panel.PUB_LAG_1M`; F1 lags them too | `test_macro_releases_are_lagged_in_the_panel` |
| F1 forecasts ahead of origin; holdout targets after the freeze | `f1_rates.py` | `test_f1_forecasts_are_ahead_of_their_origin` |
| Scenario fan from realised errors only | `backtest.scenario_set`, `shrink_weights` | `test_f1_scenario_errors_use_only_realised_forecasts` |
| LCR from the t−1 disclosure; gaps carried forward | `backtest.calibration`, `lcr_rows` | `test_lcr_uses_last_quarters_disclosure_and_carries_gaps_forward` |
| Realised rates, deposit flows and equity enter only the ledger | `backtest.py` (after the LP solve) | code review (docs/data_audit_en.md) |

**Fixed on 2026-12-13.** The F2 model-comparison script (`f2_experiment.py`) used a different
clock from the rest of the system: it assumed the forecast is issued a month into quarter t+1.
So it trained on targets through t, and the panel used CPI and unemployment for the full
quarter t. Under the system's end-of-quarter clock both are one period ahead. Both now follow
`src/periods.py`. The rate-conditional F2 that feeds C2 (`f2_conditional.py`) already used the
correct cutoff and does not use CPI or unemployment, so **no C2 result changes**.
Effect of the fix on the F2 model comparison (`results/f2_summary_*.csv`): pinball losses
change by at most 0.04 (USB, 5% quantile) and coverage by at most one quarter; the ranking of
the F2 candidates is unchanged. The F1 forecasts and the F2 conditional grids used by C2 are
byte-identical before and after.

**Residual look-ahead (disclosed, not removable).**
- Pre-2022Q3 LCR rates come from the 2022Q3 disclosure.
- Data are today's revised vintages, not as first published (Treasury yields are not revised).
- Design choices were made after Test A, Validation and Test B had been seen (section 2).
- The common payment-node yardstick uses USB's worst quarter (2022Q4); it scores strategies and
  is not a decision input.
