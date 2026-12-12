# System v4 report: hard constraints, long-history evidence on rates → deposits, hedging, and a strict independent out-of-sample test

> **LCR rule update (2026-12-12):** the LCR now applies the Level 2 cap (Level 2 ≤ 40% of HQLA)
> and counts Ginnie Mae MBS as Level 1. All result files were rerun with it. The numbers in
> this report predate the update and are kept as a historical record; current results are in
> `definitions_and_framework_en.md` and `usb_vs_model_en.md`.

Date: 2026-12-11. The setup is the same as v3:

- RQ1–RQ4 correspond to F1/F2/C1/C2;
- the problem is max E[R_net] s.t. liquidity supply ≥ demand, a consistent balance sheet,
  and regulatory and risk constraints.

Every improvement in this round was **chosen on the development sample only**. A single strict
out-of-sample test was then run under pre-registered rules.

## 0. Summary of conclusions

| Question | Answer |
|---|---|
| Are the constraints now hard? | Yes. C2 is now a three-phase lexicographic LP. Phase 1 has the LCR and the 90-day survival constraint with no slack. Only if it is infeasible does the next phase run, and the breach is flagged (Section 1) |
| How are rates related to deposit demand? | Clearly, after 2008. A 1pp rise in short rates lowers large banks' deposit growth (relative to GDP) in the same quarter by 1.5pp at the median and 2.3pp at the 10% quantile. For 1985–2007 the relationship is not significant, so only the post-2008 regime is used (Section 3) |
| Does changing the F2 model help? | Quantile XGBoost's 5% pinball loss is significantly better than the linear model's (NW t = −3.5). In the base case, however, the survival constraint is slack, so the choice of F2 model **does not change decisions** (Sections 4 and 7) |
| Can return be improved? | With pay-fixed interest-rate swaps, more MBS can be held for the same CET1 risk budget. Development cumulative P&L: 23.15, vs 21.92 without swaps and 21.34 for USB's actual policy. Volatility: 1.35 vs 1.80 (Section 5) |
| Strict out-of-sample test (2015Q1–2022Q2, 30 quarters, never run before) | 6 hypotheses: **5 pass, 1 fails**. H2 fails: quarter-end reserves are negative in 4 quarters (minimum −4.8bn). Return: +8.57 vs USB's −2.00, but not significant (90% CI [−15.8, 37.0]). Volatility is significantly lower (Section 6) |
| Comparison with USB's real statements | The correlation between AOCI changes rebuilt by the price model and USB's reported values is 0.84 in the OOS period and 0.38 in development; the gap comes from the 2022 AFS→HTM transfer, securities sales and the merger. The model's edge comes mainly from avoiding duration in 2019–2021 (Section 7) |

## 1. What "the regulatory and survival constraints are not mathematically hard" means, and how it is fixed

**v3: an exact penalty.**

- A non-negative slack variable s is added to the LCR and survival constraints, and 1000·s
  is subtracted from the objective.
- If the original problem is feasible and the penalty exceeds the dual price, then s = 0 at
  the optimum. In that case the formulation is equivalent to a hard constraint.
- If the penalty is not large enough, or in extreme scenarios, the LP may "pay for a breach".
- Mathematically, this is still a soft constraint.

v4 (`alm.solve`) uses three lexicographic phases:

1. **Phase 1.** All slack variables are fixed at 0, i.e. a genuinely hard-constrained LP. If
   it is feasible, it is used, with status `ok`.
2. **Phase 2.** Entered only if Phase 1 is infeasible. Internal limits may be exceeded (trade
   size per quarter, the CET1-shock cap), while the LCR and survival constraints stay hard.
   Status `limit_exceeded`.
3. **Phase 3.** Entered only if Phase 2 is still infeasible. At this point no decision can
   satisfy the regulatory constraints, so the shortfall is minimised, the status is set to
   `HARD_BREACH`, and the shortfall is reported separately.

So whenever a decision exists that satisfies the regulatory constraints, the model always
chooses one; it never trades a breach for return. The unit test
`test_infeasible_is_reported_not_hidden` checks that in an impossible scenario the breach is
reported, not hidden.

## 2. Additional literature (see literature.md, Section F)

- **Drechsler, Savov & Schnabl (2017, QJE): the deposits channel.** Higher policy rates
  widen deposit spreads, and deposits (especially checking and savings) leave the banking
  system.
  → Supports conditioning F2 on rate scenarios.
- **Jiang, Matvos, Piskorski & Seru (2023/2024 JFE).** The 2022–23 hikes cut the market value
  of bank assets by about $2.2tn, mostly unhedged with derivatives. The share of uninsured
  deposits in liabilities is key to run risk.
  → F2's `unins_x_d3m` interaction; C2's AOCI/CET1-shock constraint.
- **McPhail, Schnabl & Tuckman (NBER w31166).** Banks rarely hedge asset-side rate risk with
  swaps; they rely mainly on the deposit franchise.
  → Swaps in this paper are a case of "possible, but not fully used by USB", so they are capped
  and basis risk is included.
- **12 CFR 252.35 (Reg YY).** Liquidity stress tests must cover four horizons: overnight,
  30 days, 90 days and 1 year. The buffer is sized on the 30-day net stressed cash-flow need.
  → This paper uses a 90-day survival constraint (one of those horizons), with the LCR
  covering 30 days.
- **Kusy & Ziemba (1986, Operations Research).** A multi-period stochastic linear program for
  bank ALM, with simple recourse.
  → C2 is a single-period, rolling version of it.
- **FDIC Supervisory Insights.** The two key assumptions for non-maturity deposits are beta
  (repricing) and decay (runoff).
  → F2 forecasts runoff quantiles; beta is left as an extension.

## 3. RQ2: long-history evidence on rates and deposit demand (`src/rq2_macro.py`)

**Data.** H.8 deposits of large domestic commercial banks (FRED `DPSLCBW027SBOG`, from 1985;
weekly data, quarter-end values).

**Target.** Deposit growth minus nominal GDP growth, which removes the size of the economy.

**Method.** Quantile regression, controlling for:

- the fed funds level;
- last quarter's target value;
- the Baa credit spread;
- monetary-base growth.

| Sample | τ | d3m coefficient (t) | d10 coefficient (t) |
|---|---|---|---|
| 2008–2025 (n = 72) | 0.50 | **−1.51 (−4.1)** | −0.68 (−2.0) |
| 2008–2025 | 0.10 | **−2.29 (−3.6)** | 0.30 (0.5) |
| 2008–2025 | 0.05 | −2.93 (standard error not estimable) | 0.13 |
| 1985–2007 (n = 87) | 0.50 | −0.31 (−0.9) | −0.43 (−1.3) |
| 1985–2007 | 0.10 | 0.56 (1.1) | −0.79 (−1.7) |

Interpretation:

- **After 2008** (ample-reserves regime, IORB), higher short rates significantly depress
  deposits, more strongly in the left tail. This is exactly the "rates → liquidity demand"
  transmission we need.
- **For 1985–2007** the effect is not significant. The relationship depends on the
  monetary-policy framework, so one coefficient cannot be forced onto 40 years of data. F2
  therefore uses only the post-2012 peer panel, consistent with the post-2008 regime.
- **Local projections** (DSS-style, h = 1..8 quarters) show cumulative median growth about
  0.5pp lower over 5–8 quarters. The 10%-quantile interval is too wide to conclude anything.

Figure: `results/fig_rq2_macro.png`.

## 4. F2 model selection (`src/f2_variants.py`, development sample 2012–2025 only)

The selection rule was fixed before looking at results:

- **Main metric:** the average pinball loss over τ = 5/10/50% for all large banks, evaluated
  at realised rate changes.
- **Tie-break:** when two models differ by less than 1%, the simpler one is chosen.

| Model | Large banks avg pinball | 5% pinball | USB avg pinball | 2022Q4–2023Q2 stress avg pinball |
|---|---|---|---|---|
| V1 CORE (no rate path) | 0.974 | 0.583 | 0.529 | 1.550 |
| V0 LIN (v3 main model) | 0.980 | 0.601 | 0.551 | 1.573 |
| V2 HIER (aggregate from macro equation × bank exposure) | 0.974 | 0.592 | 0.551 | 1.551 |
| V3 location-scale | 0.986 | 0.614 | 0.544 | 1.797 |
| **V4 XGB** | **0.948** | **0.541** | **0.519** | **1.539** |

Newey–West tests (on quarterly average loss differences, n = 56):

- XGB − LIN: t = −3.48 at the 5% quantile, −2.64 on average.
- XGB − CORE: t = −2.47 / −2.78.
- HIER − LIN and LIN − CORE are both not significant.

Conclusions:

- In the linear model, the rate-path variables **do not significantly improve forecasts**
  (LIN vs CORE is not significant).
- XGB captures non-linearities (e.g. a high uninsured share × rising rates) and is
  significantly better. F2's main model therefore becomes XGB, and C2's main strategy is
  renamed **VAR-XGB**.
- **Interpretability:** the linear core equation (`f2_core_coefs.csv`) stays as the
  explanatory tool and XGB as the forecasting tool. They agree in direction: more uninsured
  deposits and a higher VIX mean a fatter left tail.

## 5. C2: two changes that raise return (development 2022Q3–2025Q3)

1. **Pay-fixed 5-year swaps.** Notional h ≤ 50% × (5-year Treasuries + MBS), the hedge
   designation cap.
   - Net carry is (ff − 5y)·h/4. Market-value changes are cash-settled each quarter
     (cleared margin).
   - Under IRRBB shocks, the swaps offset part of the CET1/AOCI loss.
   - In the survival constraint, margin calls when rates fall **count as outflows**; gains
     when rates rise **are not counted**.
2. **MBS–Treasury spread shock of 54bp.**
   - It is added to every stress scenario.
   - It is the 95th percentile of quarterly spread changes in 2002–2014, so no test-window
     data are used.
   - Swaps hedge only the Treasury rate, not this basis risk. CET1 risk remains after
     hedging, so swaps are not a free lunch.

Development results ($bn):

| Strategy | Cum P&L | Cum NII | Quarterly vol | Worst quarter | Avg MBS | Avg swaps |
|---|---|---|---|---|---|---|
| M0 USB actual | 21.34 | 19.43 | 1.80 | −1.58 | 52.7 | 0 |
| VAR-XGB, no swaps | 21.92 | 20.08 | 1.52 | −0.59 | 55.8 | 0 |
| **VAR-XGB, swap cap 50% (main setting)** | **23.15** | 21.40 | **1.35** | −0.14 | 73.8 | 35.0 |
| VAR-XGB, swap cap 100% (sensitivity) | 25.80 | 24.58 | 1.32 | +0.14 | 111.0 | 105.0 |

- **Mechanism:** swaps "convert" the CET1/AOCI constraint into a basis-risk constraint, so
  more MBS can be held for spread under the same risk budget.
- **Source of return:** the swaps' own cumulative P&L is small (interest +0.79, margin
  −0.25). The return comes mainly from the carry on the extra MBS.
- **Choice of cap:** the 100% cap returns more, but concentrates holdings in one asset (MBS
  $111bn). 50% is the conservative main setting fixed in advance, not picked by return.

Block bootstrap (development, relative to M0):

- Cumulative difference +1.82, 90% CI [−1.27, 4.68], not significant.
- Volatility difference −0.45, 90% CI [−0.77, −0.09], significantly lower.

## 6. Strict independent out-of-sample test (pre-registered: docs/oos_preregistration.md)

- **Window.** Decision dates 2015Q1–2022Q2, realisation 2015Q2–2022Q3, 30 quarters. The
  decision layer had never been run on this window before.
- **Freeze.** The SHA-256 hashes of code and input files were recorded before the run and all
  verified at run time. A second run produced byte-identical output (matching md5).
- **Honest statement on independence.**
  - F1 and F2 run in real time (data up to t−1 only), but their forecast scores in this
    window were used in model comparisons.
  - Before 2022Q3 the LCR rows are replaced by the earliest disclosed ratios, frozen.
  - Before 2015, IOER is used as the reserve rate.

| # | Hypothesis | Result | Verdict |
|---|---|---|---|
| H1 | No `HARD_BREACH`, LCR ≥ 1 every quarter | 0 breach quarters; min LCR 1.17 | **Pass** |
| H2 | Quarter-end reserves > 0 (no cash shortfall in realisation) | Negative in 2016Q3, 2017Q3, 2018Q1, 2018Q2; min −4.83bn | **Fail** |
| H3 | Cum P&L ≥ M0 | 8.57 vs −2.00 (difference +10.57, 90% CI [−15.8, 37.0]) | **Pass** (not significant) |
| H4 | Volatility ≤ M0 | 0.70 vs 2.70 (difference −2.00, CI [−3.07, −0.51]) | **Pass** (significant) |
| H5 | CET1 shock ≤ cap | Max 212.7bp, equal to the 212.7bp cap | **Pass** |
| H6 | Survival margin under common stress ≥ 0 | Min 11.7bn | **Pass** |

Secondary comparisons (descriptive only, no verdict):

- XGB-XGB earns 5.48, 3.09 less than VAR-XGB (CI [−9.5, 2.2]). It holds almost no duration.
- FWD-XGB earns 4.34.
- M1 (static hold) earns −3.91.
- VAR-LIN and VAR-XGB-0 are **identical** to VAR-XGB, because in the base case the survival
  constraint is slack and the F2 forecast does not enter the optimum.

**Scarce collateral.** Survival margins are measured on a common scale: every quarter is hit
with USB's historically worst deposit outflow.

| Strategy | Minimum survival margin |
|---|---|
| VAR-XGB | −0.53 |
| VAR-LIN | +3.87 |

In other words, once F2 matters, the linear model is the more conservative one.

**Why H2 fails.**

- In 2016–2018 the model put almost the whole pool into MBS (about $80bn), leaving reserves
  near 0. The LCR was met through MBS (counted at 85%) and HQLA outside the pool.
- When an exogenous net funding outflow occurred during realisation (up to −7.4bn), the
  ledger booked it against reserves, which then turned negative.
- In practice a bank would repo or sell MBS to cover it (none of the $81bn of MBS was
  pledged at the time), so this is not a solvency problem.
- By the pre-registered standard, however, it is a failure: the model lacks an **operating
  cash floor**.
- The same problem appears in development (min −4.30) and the holdout (−2.98), so it is a
  structural defect, not an accident.

**Where the return comes from (interpretability).**

- In 2018Q4–2022Q2 the model held almost no fixed-rate securities (see
  `fig_compare_usb.png`).
- The reason is that the LP objective is linear in expected return (risk-neutral).
  - With a flat yield curve, the carry of securities over reserves is only a few basis
    points.
  - VAR's 3-month drift forecast for the level factor (+0.1 to +0.2pp above RW) is enough to
    make the expected return negative.
  - So the whole pool switched into reserves.
- The consequences:
  - The model avoided USB's 2022 market-value loss of about −19.6bn, the main source of the
    return difference.
  - But it also missed about 10bn of market-value gains from the 2019–2020 rate cuts.
- In essence this is a duration call on a **single event**, which is why the CI spans 0. We
  do not claim that "the model can time the market reliably".

## 7. Comparison with USB's real statements (`src/compare_usb.py`)

**A. Validating the accounting model.** We apply our bucket price model to USB's actual AFS
holdings (M0). We then compare the resulting after-tax AOCI change with the AOCI change
reported in the Call Report (`EQCCOMPI`):

| Window | Correlation | Model cumulative | Actual cumulative |
|---|---|---|---|
| OOS 2015–2022Q2 | **0.84** | −15.8 | −10.6 |
| dev 2022Q3–2025Q3 | 0.38 | +1.5 | +13.2 |
| holdout | 0.45 | −3.5 | −5.2 |

The development gap is larger because our model does not cover:

- USB's 2022 transfer of about $50bn of AFS to HTM; the AOCI frozen at transfer is then
  amortised back period by period;
- the 2023 securities sales for balance-sheet repositioning;
- the holding changes from the Union Bank acquisition.

**B. Average balance sheet ($bn):**

| | OOS USB | OOS model | dev USB | dev model |
|---|---|---|---|---|
| Reserves | 27.6 | 71.5 | 60.1 | 13.3 |
| T-bills | 0 | 0 | 0 | 69.3 |
| 2y + 5y Treasuries | 20.0 | 0 | 23.0 | 0.9 |
| MBS | 69.5 | 35.7 | 52.7 | 73.8 |
| Secured borrowing | 10.1 | 1.3 | 19.2 | 40.0 |
| Pay-fixed swaps | 0 | 12.9 | 0 | 35.0 |
| Pool duration (years) | 3.9 | 2.6 | 2.8 | 3.2 |
| LCR | 1.38 | 1.42 | 1.25 | 1.36 |
| IRRBB CET1 shock (bp) | 271 | 108 | 183 | 169 |
| CET1 (incl. AOCI, %) | 10.26 | 10.20 | 12.82 | 12.86 |
| Minimum quarter-end reserves | 12.1 | **−4.8** | 30.2 | **−4.3** |

**C. P&L attribution (cumulative, pre-tax, $bn):**

| | OOS USB | OOS model | dev USB | dev model |
|---|---|---|---|---|
| Coupon / interest | 18.88 | 12.17 | 22.51 | 27.63 |
| Funding cost | −0.85 | −0.16 | −3.08 | −7.03 |
| Swap net interest | 0 | −0.84 | 0 | 0.79 |
| Market-value change (incl. swap margin) | −19.97 | −2.54 | 1.92 | 1.81 |
| Total | −2.00 | 8.57 | 21.34 | 23.15 |

- In development, the model's edge comes from carry: more MBS, T-bills plus borrowing for
  liquidity, and swaps to contain the CET1 shock.
- In the OOS period, the edge comes from avoiding market-value losses, i.e. the single event
  of Section 6.

## 8. Proposed fix after the OOS test (evaluated on dev / holdout only; it cannot be re-validated on the OOS window)

**Operating cash floor:** reserves ≥ 3.6% × deposits.

- 3.6% is the 95th percentile of USB's quarterly net funding outflow as a share of deposits
  in 2005–2014, so no test-window data are used.
- The parameter is `res_floor_dep`; it was switched off for the frozen test.

| | Original dev | With floor dev | Original holdout | With floor holdout |
|---|---|---|---|---|
| VAR-XGB cum P&L | 23.15 | 23.07 | −0.77 | −0.41 |
| Minimum quarter-end reserves | −4.30 | **+0.44** | −2.98 | **+16.5** |

For a cost of only about $0.08bn, the floor removes the negative reserves. This fix must be
validated on **new**, unseen data (e.g. data published for 2026Q4 and later); 2015–2022
cannot be used again to show that it works.

## 9. Self-check: "interpretable training, no overfitting"

- **Parameter sources.** Every new parameter has a data source that does not overlap the
  test windows:
  - spread shock: 2002–2014;
  - cash floor: 2005–2014;
  - CET1 cap: USB's own shock level on the first decision date;
  - swap cap: 50%, fixed in advance.
- **Model selection.** All model choices were made on the development sample, with the
  selection rule written down before looking at the results.
- **Failures reported as they are.** The strict OOS failure (H2) is reported plainly, and so
  is the non-significance of H3.
- **Newly found weaknesses:**
  1. The risk-neutral LP makes "all-in / all-out" duration decisions, even though F1
     forecasts are not significantly better than RW (v2's DM tests). Possible next steps:
     shrink F1's drift, or add a mean-CVaR term to the objective. This needs a new test
     window.
  2. F2 affects decisions only when the survival constraint binds. At USB's realistic
     collateral level, the binding constraints are the LCR and CET1, not the deposit
     outflow F2 forecasts. This is itself an empirical result about RQ2 → RQ4 transmission.

## 10. Reproduction

```bash
python src/rq2_macro.py
python src/f2_variants.py
python src/backtest.py dev && python src/backtest.py holdout
python src/backtest.py dev swap_max_share=0 ; python src/backtest.py dev swap_max_share=1.0
python src/backtest.py oos            # pre-registered strict OOS (already run, results frozen)
python src/backtest.py oos swap_max_share=0 ; python src/backtest.py oos loan_lendable=0.1 c_min_dep=0.05
python src/bt_robustness.py dev ; python src/bt_robustness.py oos
python src/backtest.py dev res_floor_dep=0.036 ; python src/backtest.py holdout res_floor_dep=0.036
python src/compare_usb.py ; python src/bt_figure.py ; python tests/test_alm.py
```
