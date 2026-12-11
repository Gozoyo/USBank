# System v2: F1 moves towards industry practice, F2 reduced to one equation, robustness checks

Date: 2026-12-11. Builds on [system_v1_report.md](system_v1_report.md). Parameters are
still set in advance and were not tuned on any test quarter.

> **Holdout note.** The 2026 holdout was re-run once to evaluate the new models (AR, TPF, CB,
> M5). Model choices were made after seeing v1's 2026 results, so v2's 2026 numbers are even
> less of a strict out-of-sample test. The paper should say so plainly.
>
> The frozen settings of the existing forecast models are unchanged, and re-running them
> reproduces v1. The backtest numbers change because the deposit scenarios switched from GL
> to CB.

## 0. What changed in this version

| Part | v1 | v2 |
|---|---|---|
| F1 rates | Four models, RW / FWD / VAR / XGB, compared on point forecasts | Two models common in the literature and industry added: Diebold–Li AR(1), and **term-premium-adjusted forwards (TPF, based on the New York Fed ACM model)**. F1 is repositioned from a point-forecast contest to "**baseline curve + scenarios**" |
| C2 loss cap | Only the +200bp parallel shift | **All six Basel IRRBB standard scenarios** (parallel up/down, steepener, flattener, short up/down) must hold, with convexity |
| F2 deposits | 7 models (U1, U2, GL, GX, GX+, B, D), 35 variables | The main text uses **a single 8-variable quantile-regression equation**, estimated three ways depending on whose data are borrowed. The original 7 models move to the appendix |
| Backtest | M0–M4, single random seed | M5 added (TPF centre); **20 random seeds + quarterly block bootstrap** |

## 1. F1: how industry handles rates, and what we adopted

### 1.1 Findings of the review

1. **A bank's ALM baseline curve is the forward curve.** Industry ALM systems and the NII
   sensitivity analyses in banks' 10-Ks use today's market-implied forward curve as the
   baseline, with shocks or gradual moves layered on top. USB's 10-K Exhibit 13 Table 20
   uses this format. Banks do not bet that their forecasts beat the market. v1's M4
   (forward centre) already did this, and v2 makes it the main design.
2. **Regulatory scenarios: the six BCBS IRRBB shocks** (BCBS d368, 2016, Annex 2).
   - USD shock sizes: parallel 200bp, short 300bp, long 150bp.
   - Shapes: the short shock is S·e^(−t/4) and the long shock L·(1−e^(−t/4)).
     Steepener = −0.65·short + 0.9·long; flattener = 0.8·short − 0.6·long.
   - EVE and NII are both computed under these six scenarios.

   The 2023/2024 revision moved to local calibration per currency. **Check the original and
   the latest version before quoting the numbers.**
3. **Term premium: forwards ≠ expectations.** The forward rate equals the market's expected
   future short rate plus a term premium. The decomposition commonly used by the Fed and the
   New York Fed is **ACM** (Adrian, Crump & Moench 2013, *JFE* 110(1)). The New York Fed
   publishes monthly 1–10-year risk-neutral yields and term premia. With the term premium
   removed, the "forward" comes closer to a true expectation.
4. **Academic benchmarks.**
   - Diebold & Li (2006) originally fit an AR(1) to each NS factor, not a VAR.
   - The arbitrage-free AFNS (Christensen, Diebold & Rudebusch 2011, *J. Econometrics*
     164(1)) is theoretically more complete, but needs Kalman-filter estimation. It is not
     implemented here and is listed as an optional extension.
5. **The Fed SEP dot plot is not used** (FRED `FEDTARMD`). It gives only year-end values, is
   updated only four times a year, and FRED holds the latest vintage; avoiding look-ahead
   would require ALFRED's historical vintages.

### 1.2 Results (RMSE in bp; DM t > 0 means worse than RW)

| h | Model | Development 2010–2025 | DM t | 2026 holdout |
|---|---|---|---|---|
| 3 months | RW | 42.2 | — | 35.3 |
| 3 months | FWD | 41.6 | −0.4 | **34.0** |
| 3 months | **TPF (new)** | **41.5** | −0.6 | 36.1 |
| 3 months | AR (new) | 46.2 | **3.2** | 45.7 |
| 3 months | VAR | 42.7 | 0.4 | 42.3 |
| 3 months | XGB | 50.2 | **3.9** | 43.4 |
| 1 month | RW / FWD / TPF | 23.0 / 23.1 / 23.0 | — / 0.2 / 0.0 | 24.7 / 24.8 / 24.9 |

**How to read this:**

- **Market-based** methods (RW, FWD, TPF) clearly beat **statistical/ML** ones (AR, VAR,
  XGB). AR and XGB are significantly worse. They mean-revert to the historical average, so
  through the long low-rate 2010s they kept predicting that rates would go back up.
- TPF is best in development, but not significantly; in 2026 FWD does better.
  **Caveat:** the ACM model is estimated by the New York Fed on the full sample and carries
  parameter look-ahead, so TPF's result is an upper bound on what is achievable in real time.
- The conclusion matches v1 and is more complete: **F1's value lies not in beating the
  market, but in providing a consistent baseline curve and scenarios.**

### 1.3 The new F1 structure (as it can be drawn in the paper)

```
Baseline curve: forward curve (M4) or term-premium-adjusted forwards (M5)
Scenarios:      (1) historical error draws (RW errors, 400)  -> CVaR constraint
                (2) six BCBS standard shocks                 -> value-loss cap (EVE-style)
Statistical/ML models (AR, VAR, XGB): comparisons showing that betting on forecasts is unwise
```

## 2. F2: from 7 models down to one equation

### 2.1 Why simplify

v1's 7 models mixed answers to two different questions: "use ML or not?" and "whose data to
borrow?". That made the story hard to tell. v1's results had already shown that ML has no
stable advantage for USB. The main text therefore keeps **one linear quantile-regression
equation** and varies only one dimension: whose data are borrowed.

### 2.2 The core equation (`X_CORE`, 8 drivers, each with an economic meaning)

Q_τ(deposit growth_{t+1}) = α_τ + Σ β_τ,k · x_k,t , τ ∈ {5%, 10%, 50%}

| Driver | Economic meaning | Literature |
|---|---|---|
| g_lag1 | Inertia of deposit growth | — |
| unins_sh | Uninsured-deposit share (run-prone) | Cipriani et al.; Drechsler et al. |
| unins_x_dff | Uninsured share × rate hikes (the 2022–23 mechanism) | Drechsler, Savov, Schnabl & Wang |
| nib_x_cum | Non-interest-bearing share × cumulative hikes (disintermediation) | Drechsler, Savov & Schnabl |
| log_assets | Size (large banks absorb deposits in stress) | Cookson et al. |
| eq_ta | Capital adequacy | Cipriani et al. |
| ff_cum4 | Cumulative hikes over the past year | — |
| vix | Market stress | — |

**Three ways of estimating it (only the training data differ):**

| Name | Training data | Question answered |
|---|---|---|
| U1 (benchmark) | USB's own historical quantiles, no model | What if we borrow nothing? |
| **CB (main)** | Large banks with assets ≥ $100bn (49 banks, USB excluded) | Borrow from similar banks |
| CB+ | CB plus a shrunk USB correction (K = 8) | Correct with USB's own history |

(CL, the same equation on USB's data only, and CP, the same equation on all peers, are
comparisons; results are in the appendix table.)

### 2.3 Coefficients

CB, trained on data through 2025Q4, 1,870 bank-quarters. Units: change in quarterly deposit
growth, in percentage points, per one-standard-deviation change in the driver. t-values in
parentheses.

| Driver | 5% quantile | 10% quantile | 50% quantile |
|---|---|---|---|
| Uninsured share | **−1.72** (−8.0) | −1.25 (−7.4) | −0.12 (−1.4) |
| VIX | **−1.62** (−6.8) | −1.26 (−6.7) | −0.53 (−5.5) |
| Size | **+1.66** (9.6) | +0.95 (6.5) | 0.00 |
| Capital ratio | +0.89 (3.7) | +0.69 (3.7) | +0.04 |
| Non-interest-bearing share × cumulative hikes | −0.47 (−1.1) | −0.08 | **−0.59** (−3.6) |
| Uninsured × hikes | −0.38 (−1.4) | −0.31 (−1.5) | −0.03 |
| Growth inertia | +0.44 (1.8) | +0.08 | +0.22 (2.6) |
| Cumulative hikes | +0.49 (1.0) | 0.01 | +0.22 (1.3) |

**In one sentence:**

- With more uninsured deposits and in market panics, the **left tail gets fatter**.
- With larger size and more capital, the **left tail gets thinner**.
- Rate hikes **lower the median mainly through outflows of non-interest-bearing deposits**.

Every coefficient has the sign the literature predicts. That is an explanation XGBoost cannot
give. (Source: `results/f2_core_coefs.csv`.)

### 2.4 Forecast performance (USB, development 2015–2025, 43 quarters)

| Model | 5% pinball loss | 5% coverage | Median pinball loss | 2022Q4 5% quantile (actual −4.08) |
|---|---|---|---|---|
| U1 USB history | **0.215** | 4.7% | 0.903 | −1.51 ✗ |
| CL equation + USB only | 0.318 | 18.6% | 0.936 | −2.03 ✗ |
| CP equation + all peers | 0.416 | 0% | 0.844 | −8.14 ✓ (too wide) |
| **CB equation + large banks** | 0.306 | 0% | **0.840** | **−5.03 ✓** |
| CB+ with USB correction | 0.250 | 9.3% | 0.848 | −2.27 ✗ |

- **No USB-level difference is significant.** CB vs U1: t = 1.5 at the 5% quantile, −1.2 at
  the median. Only one of the 43 quarters is a genuine stress quarter, so the average loss is
  driven by calm quarters.
- **The trade-off is clear.**
  - Using only USB's data gives narrow intervals in normal times, but 2022Q4 is not covered.
  - Borrowing from large banks gives intervals that are a little wide in normal times, **but
    covers the stress when it comes**.
  - Shrinking towards USB's own history (CB+) removes that tail, which defeats the purpose of
    borrowing data.
- **Whose data you borrow matters.**
  - Borrowing only from large banks (CB) beats borrowing from all peers (CP): 5% pinball
    loss 0.306 vs 0.416, and a better median too.
  - CB also beats v1's 35-variable GL (5% pinball 0.350).
- **Decision:** the backtest's deposit-stress scenarios switch from GL to **CB**. Figure:
  `results/fig_f2_usb_fan.png`.

## 3. Backtest (v2 defaults: CB deposit scenarios + six-scenario loss cap)

### 3.1 Development period (2022Q3–2025Q3, 13 quarters)

| Strategy | Cum P&L ($bn) | Quarterly vol | Worst quarter | Min LCR | Avg duration |
|---|---|---|---|---|---|
| M0 bank actual | 14.14 | 1.41 | −1.25 | 1.07 | 2.07 |
| M1 static | 14.46 | 0.70 | +0.08 | **0.80** | 1.02 |
| M2 VAR | 14.31 | 0.57 | −0.15 | 1.00 | 0.88 |
| M3 XGB | **15.21** | 0.69 | +0.01 | 1.00 | 0.92 |
| M4 forward | 15.01 | 0.67 | −0.12 | 1.00 | 0.69 |
| **M5 TPF (new)** | 14.79 | **0.50** | **+0.15** | 1.00 | 0.54 |

2026 holdout (3 quarters), cumulative P&L:

| M0 | M1 | M2 | M3 | M4 | M5 |
|---|---|---|---|---|---|
| −1.91 | 0.54 (min LCR 0.86) | 0.67 | 0.52 | **2.33** | 0.85 |

### 3.2 Robustness (`src/bt_robustness.py`)

**(a) 20 random seeds.** Each strategy's cumulative P&L differs by less than $0.002bn across
seeds, and the ranking is identical in all 20 runs. **Scenario-sampling noise is negligible**;
the uncertainty comes from having only 13 quarters.

**(b) Quarterly block bootstrap** (blocks of 2 quarters, 5,000 draws):

| Strategy | Cum P&L − M0 | 90% interval | Vol − M0 | 90% interval |
|---|---|---|---|---|
| M1 | +0.32 | [−2.90, 4.05] | −0.71 | **[−0.96, −0.47]** |
| M2 | +0.17 | [−3.67, 4.26] | −0.84 | **[−1.26, −0.47]** |
| M3 | +1.07 | [−2.43, 5.00] | −0.72 | **[−0.99, −0.47]** |
| M4 | +0.87 | [−3.28, 5.31] | −0.74 | **[−1.10, −0.46]** |
| M5 | +0.64 | [−3.87, 5.43] | −0.91 | **[−1.35, −0.55]** |

→ **v1's conclusion 1 is confirmed**: the reduction in volatility is significant (no interval
contains 0), while the gain in return is not. **Conclusion 3 is confirmed too**: the return
intervals of the different rate models overlap heavily.

**(c) Parameter sensitivity** (development cum P&L / quarterly vol):

| Setting | M2 | M3 | M4 | M5 |
|---|---|---|---|---|
| Base | 14.31 / 0.57 | **15.21** / 0.69 | 15.01 / 0.67 | 14.79 / **0.50** |
| Stress overlay 100% | 14.81 / 0.59 | **15.22** / 0.68 | 14.91 / 0.67 | 15.11 / **0.41** |
| Loss cap 8% | **15.52** / 0.78 | 15.09 / 1.22 | 14.90 / 1.22 | 15.35 / **0.56** |
| Both changed | 14.47 / 0.96 | 14.95 / 1.33 | 14.51 / 1.23 | **15.16** / **0.70** |
| +200bp only (v1 loss cap) | 14.31 | 15.21 | 15.05 | 14.79 |

- **M5 has the lowest volatility in all four settings**, and its cumulative P&L stays near
  the top two. The strategy with the highest cumulative P&L changes with the setting, while
  the volatility ranking is stable.
- The six-scenario loss cap gives almost the same results as v1. The constraint that actually
  binds is still the parallel up shift, because the pool holds nothing longer than 5 years.
  The steepener only becomes important once long-duration assets such as MBS are added.

## 4. Updated conclusions (replacing v1 Section 6)

1. The value of rolling optimisation lies in **significantly lower risk** (confirmed by the
   bootstrap), not in return.
2. A frozen static LP violates the LCR (unchanged).
3. **Choose the rate model the way industry does.**
   - Use the forward curve, or term-premium-adjusted forwards, as the baseline, plus standard
     scenarios and historical errors.
   - Statistical/ML forecasts neither beat the market nor stably improved decisions.
   - The term-premium-adjusted M5 has the lowest volatility in every setting. That is worth
     reporting, but the ACM look-ahead must be stated.
4. **The right way to borrow data:** one economically meaningful equation, borrowing from
   **similar large banks**, **used only for the tail**. Do not shrink the tail towards USB's
   own history.
5. Defining stress is a governance decision (unchanged).

## 5. Remaining items from Section 8

| v1 Section 8 item | Status |
|---|---|
| 1. Multiple random seeds / bootstrap | **Done** (Section 3.2) |
| 2. Use the original paper's Table 8 maturity split for M0; add MBS as a fifth bucket | To do. The steepener only matters once MBS is added |
| 3. Accounting measures (NII; CET1 with and without AOCI) | To do |
| 4. Split outflows by deposit type and link them to the LCR lines | To do (the uninsured share in the CB equation serves as a bridge) |
| 5. Write into the paper | To do |

## 6. Reproduction

```bash
python src/f1_rates.py dev && python src/f1_rates.py holdout     # needs data/raw/acm_term_premium.xls
python src/f2_experiment.py dev && python src/f2_experiment.py holdout
python src/f2_analysis.py && python src/f2_core_table.py
python src/backtest.py dev && python src/backtest.py holdout
python src/bt_robustness.py && python src/bt_figure.py && python tests/test_alm.py
```

ACM data source: New York Fed `ACMTermPremium.xls` (downloaded 2026-12-11, data through
2026-11). Reading .xls requires `xlrd`.
