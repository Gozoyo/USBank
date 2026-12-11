# Design document (revision v2): a forecast-driven dynamic ALM system for USB

Date: 2026-12-10 · Paper due: 2026-12-21 · Status: awaiting team confirmation

> **v7 update (2026-12-11):** the three constraint layers (cash flow, regulatory liquidity,
> capital defence), definitions, time structure and model-choice rationale are in
> [definitions_and_framework_en.md](definitions_and_framework_en.md).

This version replaces v1 of the same day. Following the team's plan, the structure is now
"two forecasting models + two computational models". Section 4 lists the logical gaps in
the plan and the fixes for them.

---

## 1. In one sentence

We build an ALM system for U.S. Bancorp (USB). A **yield-curve forecast (F1)** and a
**liquidity-demand forecast (F2)** generate future scenarios. A **balance-sheet engine (C1)**
projects the bank forward under them. An **optimisation engine (C2)**, rolled every quarter,
decides the size of the buffer, its composition and the funding arrangements. Data from other
banks are used in training. **2026 is out-of-sample**; all other years are in-sample.

Three upgrades over the original paper's single-period LP:

- **Predictive:** rates and deposits are forecast by models instead of being set by hand.
- **Balance-sheet-aware:** funding sources, funding needs, assets and liabilities are modelled
  together, not a single securities pool.
- **Dynamic:** the problem is re-optimised every quarter with new information.

## 2. System structure

```
Historical data (USB + peer-bank filings, market and macro data)
        |
   +----+--------------------+
   F1 yield-curve forecast       F2 liquidity-demand forecast
   (RW / VAR / XGBoost)          (peer panel -> USB)
   +----+--------------------+
        |  scenarios s = 1..S (rate path x demand path)
   C1 balance-sheet engine (stock-flow consistent)
        |
   C2 optimisation engine (size + composition + funding; rolling quarterly)
        |
   Evaluation: forecast backtests + strategy backtests (M0-M3); 2026 is the holdout
```

## 3. The four modules (consolidated version)

### F1 yield-curve forecast

- **Target:** a **central forecast** and a **distribution** of the Treasury curve ŷ_{t+h}
  h periods ahead.
- **Dimension reduction (fix):** we do not forecast each maturity separately. The curve is
  first fitted to the three Nelson–Siegel factors (level, slope, curvature). Only these factors
  are forecast, the standard approach of Diebold–Li (2006), and the full curve is then rebuilt.
  This keeps VAR and XGBoost comparable and the dimension low.
- **Models:** random walk RW (**mandatory baseline**), forward-curve-implied forecast, VAR,
  XGBoost.
- **Features X_t:**
  - lags of the curve factors;
  - fed funds rate, inflation, growth, oil price and VIX.

  Macro variables are always used as they were **available at release**.
- **Frequency:** monthly. Quarterly decisions take the forecast at the required horizon.
- **Output:** the central forecast, plus S rate paths from a residual bootstrap.

### F2 liquidity-demand forecast

- **Target:** USB's deposit growth next quarter, ĝ_{t+1}, and its **lower-tail quantiles**
  (e.g. 5% and 1%).
- **Training data:** a peer panel from the FDIC BankFind API (Call Report data).
  - **Universe:** every bank whose assets exceeded $10bn at any time since 2005 (318 banks).
  - **Modelling sample:** banks with assets ≥ $1bn and deposits/assets ≥ 30%.
  - **Failures stay in:** banks that failed in 2023 are kept. First Republic's −52% in
    2023Q1 is in the sample. SVB and Signature failed before quarter end, so they have no
    observation (censored).
- **How data are borrowed (team choice, 2026-12-10).**
  - Main model **D**: a global quantile XGBoost plus a shrunk USB residual correction.
  - Comparison model **B**: a global linear quantile regression plus a shrunk USB offset.
  - Three other ways of borrowing serve as benchmarks: A (full pooling), C (similarity-weighted
    banks), and USB-only models (U1/U2).

  First-round results are in [f2_experiment_report.md](f2_experiment_report.md).
- **Specification (fix; see gap 4.2):**
  ```
  g_{i,t+1} = α_i + β₁ Δr_t + β₂ (X_{i,t} × Δr_t) + δ' Z_{i,t} + θ' M_t + ε_{i,t+1}
  ```
  - X_{i,t}: uninsured-deposit share, securities/assets, duration gap, Tier 1 ratio, size.
  - M_t: macro variables, used **in place of time fixed effects γ_t**.
  - Models compared: panel OLS, quantile regression, quantile XGBoost.
- **Demand scenarios (fix; see gap 4.3):**
  ```
  D^{(s)}_{t+h} = normal-time deposit drift (F2 forecast)
                  + stress outflow (regulatory LCR outflow rate × stress multiplier m^{(s)})
  ```
  The deposit forecast is **not** the regulatory 30-day net outflow. The two are modelled
  separately and then added.

### C1 balance-sheet engine

- **Line items:**
  - Assets: cash and reserves, AFS, HTM, loans, other assets.
  - Liabilities and equity: deposits, borrowing, other liabilities, equity.
  - Treatment:
    - cash and AFS are decision variables;
    - deposits and borrowing are modelled in detail;
    - the other items are exogenous.
- **Full stock-flow equations (fix; see gap 4.6):**
  ```
  Dep_{t+1}  = Dep_t + ΔDep_t                                 (exogenous, from F2 scenarios)
  Q_{i,t+1}  = Q_{i,t} + Buy_{i,t} − Sell_{i,t} − Mat_{i,t}      (at par)
  F_{t+1}    = F_t + NewBorrow_t − Repay_t
  C_{t+1}    = C_t + ΔDep_t + NewBorrow_t − Repay_t
               + Σ_i (P_i·Sell_i − P_i·Buy_i + Mat_i) + Coupon_t
               + OtherNII_t − FundingCost_t − Tax_t − Div_t − ΔLoans_t
  E_{t+1}    = E_t + NetIncome_t − Div_t + ΔAOCI_t
  ```
  Cash is the balancing item. Every period we **assert** A_t = L_t + E_t (error below 1e-6),
  and this check is part of the tests.
- **Accounting basis:** AFS at market value, with changes going to AOCI; HTM at amortised
  cost; gains and losses realised on sale.
- **Output per period:**
  - NII and total economic return;
  - LCR and the stress coverage ratio C_t;
  - CET1, both with and without AOCI.

### C2 optimisation engine

- **Decision variables x:**
  - Buffer composition (reserves, T-bills, T-notes, MBS), as in the original paper's LP.
  - Secured / wholesale **borrowing**.
  - **Pre-positioned, undrawn** funding capacity (FHLB, collateral pre-pledged at the discount
    window). It does not count as HQLA but does count towards survival days.
- **Buffer size is not a separate variable (fix; see gap 4.5).** With loans and deposits
  exogenous, buffer size = deposits + borrowing + equity − loans − other assets. Buffer size
  is therefore controlled through how much the bank borrows.
- **Objective (fix; see gap 4.7):**
  ```
  max_x  E_s[ total economic return ]
       = E_s[ interest income + market-value change of securities − funding cost − trading cost ]
  ```
  A sale counts only through market value. **No separate realised loss is added**, which
  would double count. Accounting NII and CET1 enter as constraints, not the objective.
- **Constraints:**
  - LCR_t ≥ LCR_min.
  - A **CVaR_95%** or chance constraint on the stress coverage ratio ≥ C_min. This **replaces**
    "for all s" (see gap 4.8).
  - Basel shock-loss cap (the original paper's constraint).
  - CET1 (including AOCI) ≥ a floor.
  - Limits on borrowing, collateral and per-period trade size.
- With the Rockafellar–Uryasev formulation the problem stays an LP, so the existing solver
  extends directly.
- **Rolling:** at each quarter end, re-solve with the data available then, execute the first
  period's decision, and solve again next quarter (a simplified MPC).

## 4. Logical gaps and fixes (ordered by severity)

### 4.1 [Severe] Once F1's central forecast enters the objective, the optimiser bets on rates

E[return] uses F1's central forecast, so the optimiser bets on the forecast direction of
rates. This contradicts the original paper's own finding that the extra return was a
term-premium bet. It is also not how bank ALM works: treasuries use the forward curve as
the baseline and use scenarios only to measure risk. Moreover, it is well established in
the literature that yield-curve forecasts rarely beat the random walk.

**Fix:**

- F1 must report comparisons against the RW and the forward curve.
- In the main design, the objective uses the forward curve (or RW). F1 supplies only the
  **distribution**, for the CVaR constraint and stress scenarios.
- "Use F1's central forecast" is compared as strategy M3. If XGBoost cannot beat the RW, that
  is itself a reportable result, not a failure.

### 4.2 [Severe] The panel regression in the screenshot cannot forecast USB's 2026 deposit level

With time fixed effects γ_t, β identifies only the **difference** in how banks with different
exposures react to the same shock. The main effect of Δr_t is absorbed by γ_t. The model
therefore cannot answer "if rates follow this path, how much will USB's deposits change?".
The screenshot's specification suits causal identification, not forecasting.

**Fix:**

- Drop γ_t and use the macro variables M_t and the main effect of Δr_t instead.
- Keep the original specification as an auxiliary analysis that shows where USB's exposures
  sit among its peers.

### 4.3 [Severe] The forecasts might not affect decisions at all

If a constraint must hold in every scenario, the worst stress scenario decides everything.
F2's central forecast then has no effect on the allocation, and the forecasting module
becomes decoration. Normal quarterly deposit fluctuations are also usually far smaller than
LCR stress outflows.

**Fix:**

- F2 forecasts **quantiles**, not the mean.
- Constraints become CVaR or chance constraints (see 4.8).
- The paper includes a figure showing through which channel F2 changes which decision. If it
  really has no effect, report that honestly.

### 4.4 [Severe] Sample size and "cleanliness" of the 2026 out-of-sample period

- **Sample size.** As of today, only the 2026 Q1–Q3 Call Reports exist; 4Q26 will not be
  published until the end of January 2027. The strategy backtest therefore has only
  **3 quarterly decision points** out of sample, too few to claim that any strategy is
  "significantly better". F1 can use monthly data, about 11 points in 2026: better, but still
  limited.
- **Cleanliness.** The original paper already replayed 2026 data, and the team saw the
  results. Decisions D1, D2 and others were made after seeing them (the original project also
  has `holdout_check.md`). 2026 is therefore **not a blind test in the strict sense**.
- **Fix:**
  - State "pseudo-out-of-sample" explicitly in the paper.
  - Fix models, hyperparameters and strategy rules using only data up to end-2025, and record
    the freeze point in a file (commit or hash) as a commitment.
  - 2022–23 is the development period and may be used for tuning.

### 4.5 [Medium] "Buffer size" and "contingent funding" are really the same lever

With loans and deposits exogenous, borrowing is the only source of buffer size. The return
on borrowing to hold reserves is IORB minus the borrowing cost, which is usually negative.
The optimiser will therefore always choose to "just meet the constraint", so the result is
known in advance.

**Fix:**

- Separate drawn borrowing from pre-positioned undrawn capacity. The latter costs only a
  commitment fee plus the opportunity cost of collateral. It affects survival days but not
  the LCR, and that is where the real industry trade-off lies.
- State in the paper the condition "marginal borrowing cost > marginal liquidity benefit".

### 4.6 [Medium] The cash equation C_{t+1} = C_t + S_t − D_t is incomplete

The equation omits borrowing, purchases, maturities, interest, taxes and dividends; written
this way, A = L + E would not balance. The corrected full equations are in C1. The
balance-sheet identity is **asserted in code** rather than assumed.

### 4.7 [Medium] The objective mixes economic and accounting measures

"Interest income + market-value change" is an economic measure. But HTM is not marked to
market and AFS changes go to AOCI; what banks actually watch is accounting NII and CET1.

**Fix:** the objective uses total economic return only, and all accounting metrics are
constraints. Losses are not double counted on sale.

### 4.8 [Medium] "For all t, s" was already infeasible in the original paper

The original paper found that with a 100% stress-coverage threshold, every option that keeps
the existing bonds is infeasible (D1). The more scenarios there are, the more likely "for all
s" has no solution, or is dominated by a few extreme paths.

**Fix:** use CVaR_95% or a 95% chance constraint. When infeasible, report the minimum
violation instead of failing.

### 4.9 [Medium] Look-ahead and mismatched frequencies

- Call Reports are published about 30 days after quarter end, so a decision in quarter t can
  only use the filings of quarter t−1.
- Macro data have release lags and revisions and must be used in their vintage at the time.
- Rates are daily/monthly and filings quarterly. The **decision frequency is quarterly**;
  F1 runs monthly internally.

### 4.10 [Medium] Transferring peer data to USB

- The peer sample needs **pre-specified selection rules** to avoid cherry-picking.
- USB's own α_i is estimated from USB history. Transfer is validated separately: in 2022–23,
  forecast USB with a model trained without USB and compare with USB's actuals.
- The sample has structural breaks (the 2010–21 zero-rate era and the post-2022 hiking cycle).
  Add period dummies or use only post-2015 data.

### 4.11 [Low] Strategies M2 and M3 may look the same

If the constraints are driven mainly by stress scenarios, differences in F1 forecasts will
barely reach the allocation. Write this down in advance as a hypothesis: "better forecasts do
not necessarily mean better decisions". Either outcome is a result.

### 4.12 [Low] Unmodelled parts go into the limitations

Interest-rate swap hedges (not fully disclosed by USB), MBS prepayment, loan credit losses,
and deposit-rate betas (if not modelled separately).

## 5. Evaluation design

**Layer 1: forecast backtests (rolling, expanding window)**

| Module | Models compared | Metrics | Development | Holdout |
|---|---|---|---|---|
| F1 | RW, forward curve, VAR, XGBoost | MAE and RMSE by maturity, interval coverage, Diebold–Mariano test | 2015–2025 monthly | 2026 monthly |
| F2 | Historical mean, panel OLS, quantile regression, quantile XGBoost | MAE, pinball (quantile) loss, lower-tail coverage | 2015–2025 quarterly | 1Q–3Q26 |

**Layer 2: strategy backtests (2022–23 development, 2026 holdout)**

| Strategy | Rate input | Allocation method |
|---|---|---|
| M0 bank benchmark | None | USB's reported allocation |
| M1 static optimisation | Fixed curve + stress scenarios | Original paper's LP, frozen at 2025-12-31 |
| M2 classical forecast | VAR (distribution) + forward (centre) | Rolling optimisation |
| M3 ML forecast | XGBoost (distribution and centre) | Rolling optimisation |

All strategies face the same realised market path and the same demand scenarios. They are
compared on:

- returns: total return, NII, trading cost;
- liquidity: minimum coverage ratio, liquidity gap, maximum survivable outflow m*;
- capital: minimum CET1.

**Note:** returns under the realised market path are a genuine backtest. Liquidity
performance, however, is obtained **under assumed withdrawal scenarios**, which makes it a
conditional stress test. The paper must state the two separately.

## 6. Schedule (working back from December 21)

| Date | Work |
|---|---|
| 12/10–11 | Finalise this design; write the implementation plan; download data (FFIEC Call Report bulk data, Treasury curve, FRED); **freeze the end-2025** split point |
| 12/12–13 | F1: Nelson–Siegel factors, RW / VAR / XGBoost, rolling backtest |
| 12/13–14 | F2: peer panel, quantile models, transfer validation |
| 12/15–16 | C1: stock-flow engine + identity tests; connect the original paper's modules |
| 12/16–17 | C2: CVaR-LP + rolling; strategy backtests M0–M3 |
| 12/18 | 2026 holdout evaluation (run once) |
| 12/19–21 | Rewrite the paper, figures, submission |

**What to cut first** if time runs short (cut from the top down):

1. Quantile XGBoost (F2 keeps only quantile regression).
2. The pre-positioned funding capacity variable.
3. Shrink the peer panel to about 20 large banks.
4. XGBoost in F1 (keep only RW vs VAR).

## 7. Author's decisions (the team may change them)

- F1 forecasts Nelson–Siegel factors; the main design's objective uses the forward curve (4.1).
- F2 has no time fixed effects; the screenshot's original specification is an auxiliary
  analysis (4.2).
- Constraints use CVaR_95% (4.8).
- 2026 is described as "pseudo-out-of-sample", with the freeze point at 2025-12-31 (4.4).
- The decision frequency is quarterly (4.9).

## 8. Left to the implementer

- The exact asset threshold for the peer sample.
- The bootstrap block length.
- The XGBoost hyperparameter grid (tuned on the development period only).
- Code organisation. Suggested new files: `forecast_rates.py`, `forecast_deposits.py`,
  `bs_engine.py`, `optimizer_dynamic.py`, `backtest.py`.
- Figure style.
