# System v1: F1 + F2 → C1 → C2 → two-layer backtest

Date: 2026-12-11 · Status: first version, end-to-end pipeline running. Parameters were set
by the authors in advance; nothing is tuned.

```
F1 yield-curve forecast ----+
                            +-> scenarios (rates x deposits) -> C2 CVaR-LP (rolling quarterly) -> C1 balance-sheet engine -> backtest
F2 liquidity-demand forecast+
```

## 1. F1 yield-curve forecast (`src/f1_rates.py`)

- **Data:** FRED constant-maturity Treasury yields, 11 maturities from 1 month to 30 years,
  month-end values, from 2002.
- **Method:** each month the yield curve is fitted with the three Nelson–Siegel factors
  (level, slope, curvature), λ = 0.0609 (Diebold–Li setting). The factors are forecast 1 and
  3 months ahead with four methods:
  - random walk (RW);
  - the forward curve implied by today's curve (FWD);
  - VAR(1);
  - XGBoost, which predicts factor changes from factor changes and macro variables. The macro
    variables are the fed funds rate, VIX, CPI and unemployment (both lagged one month for
    release), and the oil price.
- **Validation:** monthly rolling.
  - Development: target months 2010-01 to 2025-12.
  - Holdout: models frozen at 2025-12, target months January–November 2026, run once.

**Results** (RMSE in bp; a DM t-value above 0 means worse than RW):

| h | Model | Development avg RMSE | DM t (vs RW) | 2026 avg RMSE |
|---|---|---|---|---|
| 3 months | RW | 42.2 | — | 35.3 |
| 3 months | FWD | **41.6** | −0.4 | **34.0** |
| 3 months | VAR | 42.7 | 0.4 | 42.3 |
| 3 months | XGB | 50.2 | **3.9** | 43.4 |
| 1 month | RW | **23.0** | — | **24.7** |
| 1 month | XGB | 29.1 | **6.4** | 25.6 |

**Conclusion.**

- No model significantly beats the random walk, and XGBoost is significantly worse.
- This matches the general finding of the rate-forecasting literature (e.g. Diebold & Li
  2006; Duffee 2013, *Handbook of Economic Forecasting*). **Check the originals before
  citing.**
- It also supports design-document point 4.1: the central rate forecast should not be
  something the optimiser bets on.

## 2. F2 liquidity-demand forecast

See [f2_experiment_report.md](f2_experiment_report.md). The backtest uses the unshrunk 5%,
10% and 50% quantiles of USB deposit growth from the global peer linear quantile model (GL).
Deposit-outflow scenarios are sampled from these quantiles.

## 3. C1 balance-sheet engine (`src/alm.py`, `src/backtest.py`)

Data: USBNA Call Report, in $bn.

```
Assets      = liquidity pool (cash + AFS, decided) + HTM + loans + other assets (exogenous, actual)
Liabilities = deposits (exogenous, actual) + borrowing (decided) + other liabilities (exogenous)
NF          = deposits + other liabilities − HTM − loans − other assets   (exogenous net funding)
Pool        = NF + borrowing + equity                                  (identity A = L + E)
Equity_{t+1} = Equity_t + [actual equity change − (1−tax)·benchmark pool P&L] + (1−tax)·this strategy's pool P&L
```

- **The liquidity pool has four buckets:** reserves, 3-month T-bills, 2-year and 5-year
  notes, all held as constant-maturity rolling positions.
  - Quarterly return = coupon − duration × Δy + ½ convexity × Δy².
  - Reserve rate: IORB from July 2021, the fed funds rate before that.
- **LCR proxy:** calibrated each quarter to USB's actual disclosed HQLA and NCO, so that M0's
  proxy LCR equals the disclosed value exactly. Calibration starts in 2022Q3; 2023Q3 and
  2023Q4 are missing and linearly interpolated.
- **Tests** (`tests/test_alm.py`, all 4 pass):
  - an identity gap raises an error;
  - returns have the correct signs;
  - the LP solution satisfies the pool identity, the LCR and the loss cap;
  - **M0's equity equals USB's actual equity quarter by quarter**, a check of stock-flow
    consistency.

## 4. C2 optimiser (`src/alm.py::solve`)

A linear program (HiGHS) is solved each quarter.

**Decision variables:**

- the four bucket holdings;
- secured borrowing b (≤ 10% of assets);
- pre-positioned undrawn funding capacity k (≤ 10% of assets);
- trade volumes;
- auxiliary CVaR variables.

**Objective** (quarterly total economic return):

max E[pool return] − (FF + 30bp)·b − 10bp·k − trading cost

**Constraints:**

- pool identity;
- LCR ≥ 100%;
- pool loss under a +200bp shock ≤ 4% of equity;
- trades per quarter ≤ 25% of the pool;
- **CVaR₉₅(stressed demand − liquidation value) ≤ 0**, where:
  - stressed demand = deposit outflow from the F2 scenarios + 50% × regulatory NCO;
  - liquidation value = market value after the scenario's rate rise, minus a sale discount,
    plus 70% of k.

**Relaxation order** (softest first):

1. the trade limit is lifted;
2. the loss cap is allowed to stay at its current level for now;
3. the CVaR constraint is dropped;
4. only last is the LCR dropped.

No relaxation occurred in the development period. In 2026Q1 only the trade limit was lifted,
because at the start USB's 5-year holdings already exceeded the loss cap.

## 5. Strategy backtest (layer 2)

| Strategy | Rate input | Method |
|---|---|---|
| M0 bank benchmark | None | Actual cash, AFS and borrowing (AFS split 1/3 two-year, 2/3 five-year) |
| M1 static | Fixed ±200bp | Solved once at the first decision quarter, then weights held |
| M2 | VAR centre + VAR historical-error scenarios | Rolling optimisation |
| M3 | XGBoost centre + XGBoost historical-error scenarios | Rolling optimisation |
| M4 (authors' recommendation) | Forward-curve centre + random-walk error scenarios | Rolling optimisation |

### 5.1 Development period (decision quarters 2022Q3–2025Q3, 13 quarters)

| Strategy | Cum pool P&L ($bn) | Quarterly P&L vol | Worst quarter | Min LCR | Min m* | Avg borrowing | Avg pre-positioned capacity | Avg duration |
|---|---|---|---|---|---|---|---|---|
| M0 | 14.14 | 1.41 | −1.25 | 1.07 | **0.88** | 43.1 | 0 | 2.07 |
| M1 | 14.46 | 0.68 | +0.10 | **0.80** | 0.56 | 18.1 | 2.7 | 0.99 |
| M2 | 14.27 | **0.57** | −0.15 | 1.00 | 0.73 | 32.0 | 5.2 | 0.86 |
| M3 | **15.02** | 0.69 | −0.04 | 1.00 | 0.73 | 33.0 | 5.9 | 0.90 |
| M4 | 14.99 | 0.67 | −0.12 | 1.00 | 0.73 | 36.0 | 5.6 | 0.67 |

(m* = how many times the liquidity pool, after +200bp and sale discounts, covers the 30-day
regulatory net outflow.)

### 5.2 2026 holdout (decision quarters 2025Q4–2026Q2, 3 quarters, run once after freezing)

| Strategy | Cum pool P&L | Worst quarter | Min LCR | Avg duration |
|---|---|---|---|---|
| M0 | −1.91 | −1.91 | 1.07 | 2.34 |
| M1 | 0.64 | −0.37 | **0.86** | 1.06 |
| M2 | 0.74 | −0.05 | 1.00 | 1.02 |
| M3 | 0.62 | −0.41 | 1.00 | 1.02 |
| M4 | **2.33** | +0.75 | 1.00 | 0.24 |

### 5.3 Sensitivity analysis (development period, `results/bt_summary_dev_*.csv`)

| Setting | M2 | M3 | M4 | Optimised strategies' avg pre-positioned capacity |
|---|---|---|---|---|
| Base (stress overlay 50%, loss cap 4%) | 14.27 | **15.02** | 14.99 | 5–6 |
| Stress overlay 100% | 14.25 | 14.65 | **14.94** | **26–34** |
| Loss cap 8% | **15.49** | 15.13 | 14.87 | 3–5 |
| Both changed | 14.31 | **14.62** | 14.45 | 25–28 |

## 6. What we can and cannot say

1. **Rolling optimisation adds value over the bank benchmark through risk, not return.**
   Cumulative returns are similar (14.3–15.0 vs 14.1). Quarterly P&L volatility, however, is
   cut by more than half (0.57–0.69 vs 1.41), and the worst quarter improves from −1.25 to
   between −0.15 and −0.04.
2. **A static LP violates the LCR once frozen.** Its minimum LCR is 0.80 in development and
   0.86 in 2026, because the balance sheet changes while the weights do not. **This is
   direct evidence that the dynamic version is needed.** It also shows the limitation of the
   original paper's allocation frozen at end-2025.
3. **The choice of rate-forecast model does not robustly affect decisions.**
   - M2, M3 and M4 are within $0.8bn of one another, and their ranking changes with the
     settings.
   - No F1 model beats the random walk.
   - We therefore cannot claim that "ML forecasts improve decisions". This matches
     design-document point 4.11's prediction, and is a result in itself.
4. **The optimiser trades stressed liquidity for return.**
   - The optimised strategies have m* of 0.73, below the benchmark's 0.88, because they
     borrow less.
   - When the stress definition is tightened (100% overlay), the optimiser turns to
     **pre-positioned undrawn funding capacity** ($26–34bn) rather than holding more assets.
   - This is the design's trade-off between drawn borrowing and pre-positioned capacity. It
     also shows that **defining the stress scenario is a governance decision**.
5. **M4's lead in 2026 comes mainly from short duration coinciding with rising rates**
   (average duration 0.24). With only 3 quarters, it is not evidence of skill.

## 7. Limitations

- Returns are total economic return (AFS marked to market), not accounting NII; CET1 is not
  computed separately.
- Other simplifications:
  - the maturity split of AFS in M0 is an assumption;
  - all assets are treated as Level 1;
  - NCO is the same for all strategies, because deposits are exogenous.
- A quarter's LCR disclosure becomes public about 45 days after quarter end, but the backtest
  treats it as known at quarter end.
- Scenarios use a single random seed (583); multi-seed checks are not done yet.
- Rate shocks use parallel shifts with bucket durations; MBS convexity and prepayment are not
  modelled.
- 2026 has only 3 quarters, and the team had seen these data beforehand
  (pseudo-out-of-sample).

## 8. Next steps (suggested)

1. Multiple random seeds and bootstrap intervals, to test the robustness of points 1 and 3
   in Section 6.
2. Replace M0's AFS maturity split with Table 8 of the original paper, and add MBS as a
   fifth bucket.
3. Add accounting measures (NII; CET1 with and without AOCI) as constraints and reported
   metrics.
4. Split stressed demand by deposit type and link it to the outflow rates of each LCR line.
5. Paper: write the five conclusions of Section 6 into the results and policy
   recommendations.
