# USBank: a forecast-driven dynamic ALM system for U.S. Bancorp

This extends a MATH 583 final project on U.S. Bancorp (USB). The original project was a
single-period LP that allocated the liquidity buffer. Here it becomes an asset–liability
management system built from two forecasting models and two computational models. Data
from other banks may be borrowed for training. **2026 is out-of-sample**; all other years
are in-sample.

| Module | Content | Version |
|---|---|---|
| Model 1 · F1 yield curve | Nelson–Siegel factors; **VAR vs XGBoost**, with random walk (RW) and forward-curve baselines; outputs a central forecast and an error fan | v3 |
| Model 2 · F2 liquidity demand | **Rate-scenario-conditional** deposit quantiles: XGB is the main model, the linear equation is used for interpretation. Trained on data from large peer banks, with publication lags respected. The deposit channel is tested on H.8 data for 1985–2025 | v4 |
| Model 3 · C1 balance sheet | Explicit cash-flow ledger with A = L + E asserted every quarter. Tracks NII, AOCI and CET1 (with and without AOCI), plus swap interest and margin cash flows. **Liquidity Execution Module**: cash stays ≥ 0 within each quarter by drawing, in order, on the committed line, then T-bills, then repo/FHLB, then Treasury notes, then MBS | v5 |
| Model 4 · C2 optimisation | **Rolling 4-quarter (multi-period) LP**, only the first quarter implemented. Maximise economic return subject to three hard layers at every stage: ① Cash Flow (payment nodes day 1/7/30/90 and 90-day survival for every scenario s; reserves ≥ 3.6% of deposits; the committed line counts only from day 30), ② LCR (Level 2 ≤ 40% of HQLA, Ginnie Mae MBS as Level 1), ③ Capital Defence (CET1-shock cap, post-stress CET1 ≥ 4.5%); plus collateral and trade size. Three-phase lexicographic LP. Five asset buckets plus pay-fixed swaps, with an MBS basis shock | v7, liquidity fixes v8.1 (v4 single-period kept as H = 1) |

## Reports

- **Final report (v8.1): `docs/final_report_en.md`** — full method (F1/F2 math, liquidity supply and demand, C1 state equations, C2, execution), model vs USB, dedication vs immunization, ML decision value, 2026 energy-shock case study.
- Team deck (v8 edit of the team slides): `deck/USB_ALM_team_deck_v8.pptx`, built by `python deck/build_team_deck.py "<team deck .pptx>"`
- **Liquidity fixes (v8.1, PR #3):** [docs/liquidity_fixes_en.md](docs/liquidity_fixes_en.md). Reserve floor 3.6% of deposits and the committed line counted only from day 30. P&L and risk results essentially unchanged (Test A cum. P&L 3.79 → 3.83); the plan never holds zero reserves and execution is needed in 1 quarter instead of 11. The 2026Q3 forward decision is unchanged (pre-registration Amendment 3). Rerun everything with `python src/rerun_all.py`.

- **System v5 report (latest):** [docs/system_v5_report_en.md](docs/system_v5_report_en.md). Covers the Liquidity Execution Module, constraint attribution (slack, shadow price, binding frequency), forecast shrinkage, the robustness grid, the validation chain, and a pre-registered forward test ([docs/forward_test_preregistration.md](docs/forward_test_preregistration.md)).
- **Framework, definitions and time structure (v7):** [docs/definitions_and_framework_en.md](docs/definitions_and_framework_en.md). Maximise return subject to three layers: Cash Flow (payment nodes day 1/7/30/90, the bond-dedication time structure), Regulatory Liquidity (30-day LCR) and Capital Defence (rate-shock loss vs capital, swaps). Covers which resource covers which risk (liquidity buffer vs capital), what the F2 quantile is (and why it is not a VaR), one data-frequency rule, the dedication / immunization benchmarks, the multi-period C2, and why each model was chosen. v7 main configuration: VAR-XGB-MP-CF, a rolling 4-quarter (multi-period) LP with all three layers.
- **Our system vs USB's existing practice:** [docs/usb_vs_model_en.md](docs/usb_vs_model_en.md). Compares model performance (F1 vs the bank's forward-curve baseline, F2 vs the regulatory run-off assumption) and strategy (balance sheet, risk, regulatory metrics, P&L by rate regime) with what USB actually does; the strategy side uses the v7 main, VAR-XGB-MP-CF.
- **System v4 report:** [docs/system_v4_report.md](docs/system_v4_report.md). Covers hard constraints, the long-history rate→deposit study, swaps, the **pre-registered strict out-of-sample test** ([docs/oos_preregistration.md](docs/oos_preregistration.md)), and a comparison with USB's actual balance sheet.
- **System v3 report:** [docs/system_v3_report.md](docs/system_v3_report.md)
- **System v2 report** (F1 literature review, simpler F2): [docs/system_v2_report.md](docs/system_v2_report.md)
- **System v1 report:** [docs/system_v1_report.md](docs/system_v1_report.md)
- **Supporting documents:** [design document](docs/design.md) · [F2 experiment report](docs/f2_experiment_report.md) · [literature notes](docs/literature.md)

## Reproduction

```bash
pip install -r requirements.txt
python src/collect_data.py          # FDIC BankFind (318 banks, 2005Q1-2026Q3) + FRED
python src/build_panel.py           # data/processed/panel.csv
python src/f2_experiment.py dev     # rolling backtest, target quarters 2015Q1-2025Q4 (~4 min)
python src/f2_experiment.py holdout # frozen at the end of 2025Q4 (targets <= 2025Q3), targets 2026Q1-Q3
python src/f2_analysis.py           # significance tests, figures
python src/f2_core_table.py         # core-equation coefficient table
python src/f1_rates.py dev          # F1 rolling backtest (~1 min)
python src/f1_rates.py holdout      # F1 2026 holdout; run once
python src/collect_data.py usb_extra # USBNA collateral, RWA, CET1, securities mix (incl. Ginnie Mae share)
python src/f2_conditional.py dev    # F2 conditional forecasts (F1->F2 transmission)
python src/f2_conditional.py holdout
python src/backtest.py dev          # C1+C2 strategy backtest, 2022Q3-2025Q3
python src/backtest.py holdout      # 2025Q4-2026Q2; run once
python src/backtest.py dev loan_lendable=0.1 c_min_dep=0.05   # scarce collateral (sensitivity)
python src/backtest.py holdout loan_lendable=0.1 c_min_dep=0.05
python src/bt_robustness.py dev     # quarterly block bootstrap (base, no swaps, scarce collateral)
python src/bt_figure.py
python src/rq2_macro.py             # v4: rate -> deposits, 1985-2025 (H.8)
python src/f2_variants.py           # v4: F2 model selection (development sample only)
python src/backtest.py oos          # v4: pre-registered strict OOS, 2015Q1-2022Q2 (run once)
python src/bt_robustness.py oos
python src/compare_usb.py           # v4: USB actual balance sheet vs model
python src/usb_vs_model.py          # model performance and strategy vs USB's existing practice
python src/v5_experiments.py        # v5: constraint attribution, when F2 matters, robustness grid
python src/backtest.py dev c_min_dep=0.02   # also 0.03/0.05/0.08, dev swap_max_share=1.0, holdout scarce collateral
python src/forward_test.py          # v5: records the 2026Q3 forward decision (outcome pending 2026Q4 data)
python src/backtest.py oos mp_horizon=1   # v6: multi-period C2 consistency check (and dev mp_horizon=8,
python src/backtest.py dev max_trade=0.1  #     dev/oos max_trade=0.1 for the sensitivity table)
python src/v6_experiments.py        # v6: multi-period C2, risk measures, dedication/immunization
python src/backtest.py dev lcr_min=1.1    # LCR management buffer (also 1.2, and oos/holdout): docs/data_audit_en.md
python src/rerun_all.py            # after any C1/C2 change: every backtest, sensitivity run and analysis above
python tests/test_alm.py
python tests/test_timeline.py      # periods and information cutoffs (no look-ahead)
python src/timeline_figure.py      # results/fig_timeline.png
python src/scope_figure.py         # results/fig_balance_sheet_scope.png
python src/ml_value.py             # ML decision value: results/ml_value*.csv
python src/energy_case.py          # 2026 energy shock: results/energy_case_*.csv, fig_energy_case.png
python deck/deck_data.py && python deck/build_deck.py   # slide deck deck/USB_ALM_deck.pptx (native charts)
```

The data audit (coverage, identities, look-ahead; 12 findings and their outcomes) is in
`docs/data_audit_en.md`.

**Timeline.** One clock for the whole project: the system decides at the end of each quarter.
Evaluation periods, in decision quarters (`src/periods.py`, [docs/timeline_en.md](docs/timeline_en.md)):

| Period | Code key | Decision quarters | Role |
|---|---|---|---|
| Test A (back-test) | `oos` | 2015Q1–2022Q2 | test (pre-registered in v4; post-hoc since v5) |
| Validation | `dev` | 2022Q3–2025Q3 | design choices of v5–v7 |
| Test B (holdout) | `holdout` | 2025Q4–2026Q2 | models frozen at the end of 2025Q4 |
| Forward test | `forward` | 2026Q3 | outcome pending; the only clean test |

`python tests/test_timeline.py` checks the information cutoffs (no look-ahead).

Sensitivity runs tagged with `key=value` overrides are written to `results/runs/`.

## Layout

```
src/        data collection, F1, F2, C1/C2 (alm.py), backtest (backtest.py)
tests/      tests of the engine and the LP
data/raw/   raw FDIC and FRED data (re-downloadable with collect_data.py)
results/    forecasts, summary tables, tests, figures (results/runs/: sensitivity runs)
docs/       design, experiment reports, literature
```

All allocations and forecasts are model outputs. They do not represent USB's actual policy.
