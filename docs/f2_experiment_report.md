# F2 liquidity-demand forecasting: first-round experiment report

> **Update 2026-12-13.** The numbers below predate the unified information clock
> ([timeline_en.md](timeline_en.md)): the F2 comparison then trained on targets through t and
> used full-quarter CPI and unemployment. Rerun with targets ≤ t−1 and lagged releases, pinball
> losses move by at most 0.04 and the model ranking is unchanged. Current values:
> `results/f2_summary_dev.csv`, `results/f2_summary_holdout.csv`.

Date: 2026-12-10 · Code: `src/` · Results: `results/` · Status: first round, untuned

## 1. Research question

USB has only about 80 usable quarters of its own data. Its deposit changes in normal times
are small, and it has never been through a run.

**Can borrowing data from other banks forecast the quantiles of USB's next-quarter deposit
growth better?**

The focus is the lower tail, the 5% and 10% quantiles, because these feed the
liquidity-demand scenarios.

## 2. Data

| Content | Source | Size |
|---|---|---|
| Bank panel | FDIC BankFind API (Call Report data, downloaded automatically by `src/collect_data.py`) | 2005Q1–2026Q3, 318 banks, 20,636 bank-quarters |
| Macro | FRED: FEDFUNDS, DGS3MO, DGS2, DGS10, VIX, Brent, CPI, UNRATE | Quarterly averages |
| Modelling sample | Assets ≥ $1bn, deposits/assets ≥ 30%, merger quarters and liquidations removed | 17,356 rows, 306 banks, of which USB 84 rows |

**Target.** Log deposit growth (%) from quarter t to t+1.

**Features.**

- *Bank characteristics (quarter t):*
  - deposit mix: uninsured, non-interest-bearing, brokered, time and core deposit shares;
  - asset mix: cash/assets, securities/assets, AFS share, Treasuries/assets, MBS/assets;
  - balance-sheet ratios: loan-to-deposit ratio, equity/assets, Tier 1 ratio,
    borrowing/assets, FHLB/assets, unused commitments/assets;
  - deposit cost and its change;
  - the last two quarters' growth.
- *Macro:* fed funds level and its change over the last quarter and year; the 10-year rate
  and its change; the term spread; VIX; the oil-price change; CPI year-on-year; unemployment.
- *Interactions:* e.g. uninsured share × rate change.

**Mergers.** A quarter with single-quarter deposit growth above 15% is treated as a merger
and removed. The 2020Q1–Q2 pandemic deposit surge is the exception. In total 1,251 quarters
are flagged. For USB, the flagged quarters are:

- 2008Q4 (Downey/PFF acquisitions);
- **2023Q2 (MUFG Union Bank merged into USBNA, +16.4%)**.

## 3. Models

| Code | How data are borrowed | Model |
|---|---|---|
| U1 | No borrowing | Empirical quantiles of USB's own history (expanding window) |
| U2 | No borrowing | USB-only linear quantile regression (last growth, rate change, one-year cumulative hikes, term spread) |
| GL | Borrowing only; USB excluded from training | Global linear quantile regression (306 banks) |
| GX | Borrowing only; USB excluded from training | Global quantile XGBoost (**option A**) |
| GX+ | Borrowing; USB included in training | Global quantile XGBoost |
| **B** | Borrowing + partial pooling for USB | GL + a shrunk USB offset |
| **D** | Borrowing + USB correction | GX + a shrunk USB offset (**main option**) |

- **USB offset:** the τ-quantile of USB's **past** rolling forecast errors only, multiplied
  by the shrinkage weight n/(n+8).
- **Hyperparameters fixed in advance** and never tuned: XGBoost with 300 trees, depth 3,
  learning rate 0.05; shrinkage strength K = 8.

## 4. Validation design

- **Rolling, expanding window.** Models are retrained at the start of each year on targets
  already realised. No random splits, so that a macro shock in one quarter cannot leak into
  training.
- **Development period:** target quarters 2015Q1–2025Q4. Years 2010–2014 are used only to
  build up USB's history of errors.
- **2026 holdout:** models frozen at 2025Q4 and **run once**, for target quarters
  2026Q1–Q3. Note that the team had already seen 2026 data in the original paper, so this is
  only "pseudo-out-of-sample" (see design document 4.4).
- **Metrics:**
  - Pinball (quantile) loss; lower is better.
  - Coverage: the share of actual values below the forecast quantile. Ideally it equals τ.
  - Difference tests: average the loss per quarter first, then compute a Newey–West t-value
    (Diebold–Mariano style).

## 5. Results

### 5.1 All banks: does borrowing data help? (`results/f2_summary_*.csv`, `results/f2_tests.csv`)

Development period 2015–2025, 8,713 bank-quarters:

| Model | 5% loss | 5% coverage | 10% loss | 10% coverage | Median loss |
|---|---|---|---|---|---|
| LOCAL (each bank uses only its own history) | 0.559 | 6.7% | 0.853 | 11.2% | 1.748 |
| GL global linear | 0.622 | 4.1% | 0.909 | 8.7% | 1.711 |
| **GX global XGBoost** | **0.555** | **3.9%** | **0.838** | 8.6% | **1.691** |

- **Median.** GX is significantly better than LOCAL: the per-quarter loss difference is
  −0.062, NW t = −4.4.
- **Lower tail.** The loss differences are not significant (t = −0.3 at the 5% quantile,
  −1.0 at the 10%). GX's coverage is closer to nominal, however. LOCAL's 5% quantile is
  breached 6.7% of the time, so it understates tail risk.
- **2026 holdout** (497 bank-quarters). GX has the lowest loss at all three quantiles (5%:
  0.342, vs 0.395 for LOCAL and 0.444 for GL). With only 3 quarters, the t-values carry no
  weight.
- **2023Q1 stress quarter** (182 banks, `results/f2_stress_2023Q1.csv`).
  - *Ranking:* the rank correlation between the forecast 5% quantile and actual growth is
    **0.37** for GL, 0.26 for GX and only 0.12 for LOCAL. **Models that borrow data are
    better at identifying which banks will lose deposits.**
  - *Coverage:* all three models under-cover in the stress quarter. The 5% quantile is
    breached for 15.9% of banks under GX, 24.2% under LOCAL and 4.9% under GL.
  - *Implication:* stress periods need a separate scenario overlay. This matches the
    "demand scenario = normal drift + stress outflow" structure of F2 in the design document.

### 5.2 USB: does borrowing data help for USB itself?

Development period, 43 quarters:

| Model | 5% loss | 5% coverage | 10% loss | Median loss |
|---|---|---|---|---|
| U1 | 0.215 | 4.7% | 0.324 | 0.903 |
| **U2** | **0.191** | 2.3% | **0.310** | 0.923 |
| GL | 0.350 | 0.0% | 0.452 | **0.833** |
| GX | 0.269 | 2.3% | 0.406 | 0.877 |
| GX+ | 0.265 | 2.3% | 0.406 | 0.872 |
| B | 0.297 | 2.3% | 0.414 | 0.870 |
| **D** | 0.231 | **4.7%** | 0.367 | 0.885 |

The 2026 holdout has only 3 quarters, so it is for reference only. D's median loss of 0.197
is the lowest of all models (U2: 0.386). Its 5% loss of 0.097 is level with U2's 0.095.

- **D vs U2.** The lower-tail difference is not significant (t = 1.3 at the 5% quantile).
  D is slightly better at the median, also not significantly.
- **B and GX vs U2.** Significantly worse in the lower tail (t between 2.4 and 4.6). Peer
  tails are much wider than USB's, so carrying them over unchanged is too conservative for
  USB.

### 5.3 A counterexample: 2022Q4 (`results/f2_usb_2023.csv`)

USB's actual deposit growth in 2022Q4 was **−4.08%**, the worst quarter in the sample. The
5% quantiles from each model:

| Model | U1 | U2 | D | B | GX | GL |
|---|---|---|---|---|---|---|
| 5% quantile | −1.51 | −2.54 | −1.42 | −2.94 | −3.80 | −4.90 |

Only GL, which relies entirely on peer data, covers this outflow; GX comes close. **The
USB-only models, and D (shrunk towards USB's history), are all breached.**

## 6. Conclusions (first round)

1. **Borrowing data works at the level of the banking system.** Median forecasts improve
   significantly, tail calibration is better, and fragile banks are identified better in
   stress.
2. **For USB's normal-time tail, USB's own history is enough.** Borrowed peer tails are too
   wide. D narrows the gap to insignificance through the USB residual correction, making it
   the best pooled model for USB.
3. **Normal-time scores hide the real risk.** In USB's worst quarter (2022Q4), only the
   peer models that are not shrunk towards USB's history covered the outflow. This is the
   point of borrowing data: tails USB has never seen must be learned from peers.
4. **F2 should therefore output two lines:**
   - normal-time drift from **D**;
   - stress-scenario tails from **GL/GX peer quantiles** (unshrunk), plus regulatory outflow
     rates.

   This fits the data and matches banks' actual "baseline + stress scenario" practice.

## 7. Limitations

- The quarter-t Call Report becomes public about 30 days after quarter end, so the model can
  issue a forecast only about one month into quarter t+1.
- The merger rule (growth above 15%) is crude. It may wrongly delete genuine deposit inflows
  and miss small mergers.
- SVB and Signature failed before quarter end and have no observation (censored), so the tail
  is still understated.
- USB's development sample has only 43 quarters and the holdout only 3, so any "significantly
  better" claim should be treated with caution.
- Hyperparameters are untuned; option C (similarity-weighted banks) is not done yet.
- Bank-level (USBNA) deposits differ from the holding company's 10-K figures.

## 8. Next steps

1. Add option C, weighting peers by characteristic distance to USB, with a sensitivity
   analysis on K (tuned on the development period only).
2. Forecast by deposit type (uninsured and non-interest-bearing) and link to LCR outflow
   rates to form D^{(s)}.
3. Connect F2's two outputs to C1/C2.
4. Replace the actual rates used as features with F1 yield-curve scenarios, for conditional
   forecasts.
