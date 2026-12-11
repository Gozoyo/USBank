# System v3: back to the original four-model framework, with F1 → F2 transmission

Date: 2026-12-11. Replaces the C1/C2 and backtest parts of
[system_v2_report.md](system_v2_report.md). Parameters are set in advance and were not tuned
on any test quarter.

```
Macro and market environment
      |
Model 1  F1 yield curve: VAR vs XGBoost (RW and forward curve as baselines) -> central forecast + uncertainty
      |                           |
Asset side: security prices,      Liability side: Model 2  F2 deposits (conditional forecast)
yields and secured funding        Q_τ(g_{t+1} | Z_t, Δy3m(s), Δy10(s))  <- one deposit outflow per rate scenario s
capacity move with rates
      |                           |
      +---- scenario set s = 5 F1 fan scenarios + 6 BCBS IRRBB shocks; each gives Δy and a deposit outflow ----+
                                  |
Model 3  C1 balance sheet: explicit cash-flow ledger, A = L + E asserted every quarter
                                  |
Model 4  C2 optimisation: max E[interest income + market-value change − funding cost − trading cost]
         s.t. C_t(x,s) ≥ C_min ∀s, LCR ≥ 100%, A = L + E, collateral, trade size, capital (CET1-shock cap)
```

**Mapping to the original setup.**

- Model 1 goes back to **VAR vs XGBoost**. The AR and term-premium-adjusted forwards added in
  v2 move to the appendix.
- Model 4's liquidity constraint is written as in the original setup,
  **C_t(x,s) ≥ C_min for every scenario s**. This replaces the CVaR of v1/v2.

## 1. The issue list, item by item

| Issue | What v3 does | Where |
|---|---|---|
| **Look-ahead bias** | (1) F2 trains only on peer data public before the decision date (target quarters ≤ t−1, given the Call Report publication lag); the holdout is frozen at 2025Q3. (2) LCR calibration uses the **t−1** disclosure, which is published about 45 days after quarter end. (3) The first quarter, 2022Q3, has no earlier disclosure and uses its own; this is flagged in the log (`lag_ok`). (4) USB's own quarter-end balance sheet is treated as known inside the bank. | `f2_conditional.py`, `backtest.py::calibration` |
| **F1 → F2 transmission** | F2 becomes a conditional quantile regression. It adds the target quarter's Δ3m and Δ10y yield changes and their interactions with the uninsured and non-interest-bearing deposit shares. Each rate scenario looks up its own deposit 5% quantile, so rates and deposit outflows **move together within one scenario**. | `f2_conditional.py`, `backtest.py::scenario_set` |
| **Collateral constraint** | Ratio caps such as "borrowing ≤ 10% of assets" are removed. New variable: pledged amounts e_i. Constraint: b + k ≤ lendable loan value (0.6 × 1–4 family residential loans, FDIC `LNRERES`) + Σ(1 − repo haircut_i)·e_i. Pledged securities do not count as HQLA and cannot be sold in stress, and they face margin calls when rates rise. | `alm.py::solve` |
| **Time scale and double counting of liquidity demand** | Two time scales are handled separately: **30 days** via the LCR (regulatory basis) and **90 days** via a survival constraint, matching the Reg YY internal stress-test horizon (check the original before citing). 90-day demand D(s) = F2's conditional deposit outflow + the outflows of the **non-deposit** LCR lines (rows 12, 15, 16, 17, 18: unsecured debt, derivatives and collateral, credit and liquidity facilities, other contractual and contingent obligations). The LCR deposit outflow rows (5, 10, 11) are **not added again**, and the "50% NCO overlay" of v1/v2 is removed. | `backtest.py::lcr_rows` |
| **Bank vs holding-company basis** | The LCR disclosure is a holding-company quarterly daily average; the Call Report gives USBNA quarter-end values. Their deposit bases differ by about 7% (ratio 0.91–1.08). v3 converts each LCR line into **a rate per $1 of the disclosed deposit base** and multiplies it by USBNA quarter-end deposits, instead of mixing dollar amounts directly. | `lcr_rows`, `calibration` |
| **Decision value of F2** | The backtest uses a factorial design: F2 linear vs XGB, plus a "with / without transmission" ablation (Section 4). | `STRATS` |
| **Accounting basis** | Reported separately: NII (interest income − funding cost − fees), realised gains (on sale, the matching share of AOCI moves to retained earnings) and AOCI. CET1 ratios are reported **excluding AOCI** (USB's basis as a Category III bank that opts out of AOCI) and **including AOCI**. RWA comes from FDIC `RWAJT`, adjusted for the 20% MBS risk weight. Constraint: after-tax AOCI loss under the worst IRRBB shock ≤ cap × RWA, with the cap by default **equal to USB's own level at the start** (same risk budget). | `ledger_step`, `backtest.py` |
| **MBS** | A fifth bucket, agency MBS, is added. Yield = 30-year mortgage rate − 75bp; effective duration 5.5; **negative convexity −80** (duration extends when rates rise, and prepayment caps the upside when rates fall); Level 2A for the LCR (85%); repo haircut 7%. M0 is split by the actual Call Report mix ($112.5bn MBS, $24bn Treasuries); the v1/v2 assumption of "all Treasuries" was wrong. | `alm.py` |
| **Robustness** | v3's scenario set is deterministic, so there are no random seeds. The uncertainty comes from the small number of quarters, so a block bootstrap is used, for both the base case and the scarce-collateral case. | `bt_robustness.py` |
| **2026 test** | Pseudo-out-of-sample: the team had seen 2026 data, and the v2/v3 designs were made after seeing v1's 2026 results. The paper must say so. | — |
| **Infeasibility** | The "relax LCR / CVaR step by step" ladder is removed. Every constraint has a slack variable: the penalty is 1,000 per $ for regulatory and survival constraints and 10 per $ for internal limits. Any shortfall sets the status to `HARD_BREACH` and is reported separately (`hard_shortfall_bn`). The static strategy M1 is not solved, so `lcr_below_min_q` is counted separately for it. | `solve`, `summarise` |

## 2. Are the C2 variables reasonable? (v2 → v3)

| Variable | v2 | Problem | v3 |
|---|---|---|---|
| x_i holdings | 4 buckets (reserves, bill, 2y, 5y) | Most of USB's securities are MBS, but there was no MBS bucket | **5 buckets**, MBS added |
| buy/sell | Included reserves | Reserves are cash and should not count as turnover | Only the 4 securities buckets; reserves are set by the identity |
| b borrowing | ≤ 10% of assets | A ratio cap with no collateral | **Secured** borrowing only (FHLB + repo), subject to collateral; unsecured debt is exogenous, in other liabilities |
| k pre-positioned capacity | ≤ 10% of assets, counted at 70% | Same as above | Uses the same collateral pool, pays a commitment fee, fully drawable in stress |
| e_i pledged | None | The same security was used to borrow and also counted as saleable liquidity (double counting) | **New:** the pledged part is not HQLA, cannot be sold, and needs margin when rates rise |
| η, u_s (CVaR) | 400 scenarios | Inconsistent with the original ∀s; opaque because it relies on sampling | 11 **named** scenarios, one hard constraint each |
| Slack variables | None (a relaxation ladder instead) | Breaches were treated as "feasible" | One slack per constraint type, reported separately |

## 3. The F2 conditional model: how rates reach deposits

Training sample: peers with assets ≥ $100bn (USB excluded), about 1,800 bank-quarters. The
table shows quantiles of next-quarter deposit growth (%) at USB's latest characteristics
(`results/f2c_rate_response.csv`):

| Scenario (Δ3m, Δ10y) | LIN 5% | LIN 10% | LIN median | XGB 5% | XGB 10% | XGB median |
|---|---|---|---|---|---|---|
| Unchanged | −4.72 | −3.04 | 1.17 | −2.38 | −1.27 | 1.17 |
| Short +100bp | −4.33 | −3.77 | 0.32 | −2.74 | −2.35 | −0.36 |
| Short +200bp | −4.50 | −3.93 | −0.52 | −2.76 | −2.37 | −1.18 |
| +300bp / +150bp | −5.52 | −3.35 | −2.07 | −2.90 | −2.59 | −2.14 |
| Short −100bp | **−5.11** | −2.31 | 2.02 | −2.35 | −0.87 | 2.24 |

- **Hikes:** the median falls clearly, by about −0.85pp (LIN) to −1.5pp (XGB) per 100bp, and
  the 10% quantile falls with it. This is the deposit disintermediation (deposit beta)
  channel.
- **With cuts, LIN's 5% tail actually gets worse.** Historical emergency cuts (2008, 2020)
  came with crises, so the model learned that "cuts = stress". The paper must say this
  plainly and must not present it as causal.
- **Forecast accuracy.** Conditioning on the actual rate change does **not** improve USB's
  pinball loss (LIN 5%: 0.305 vs 0.302; XGB: 0.233 vs 0.222). The rate channel works mainly
  on the median, while the tail is driven by stress variables (VIX, uninsured deposits).
  XGB's USB tail is narrower and has lower pinball loss.

## 4. Backtest: why there are so many strategies

Each strategy answers **one question**. This is a factorial design with ablations, not a menu
from which the reader picks a model:

| Strategy | Single change relative to VAR-LIN | Question answered |
|---|---|---|
| M0 | What USB actually did | Does optimisation add value over the bank's actual policy? |
| M1 | Solved only once on day one, then held | Does **rolling** (dynamic) optimisation add value? |
| **VAR-LIN (main)** | — | — |
| XGB-LIN | F1 switched to XGBoost | Does ML add value for **rate** forecasts? |
| VAR-XGB | F2 switched to XGBoost | Does ML add value for **deposit** forecasts? |
| XGB-XGB | Both switched | Do the two kinds of ML interact? |
| VAR-LIN-0 | Deposit stress does not react to the rate scenario | Does **F1 → F2 transmission** add value? |
| FWD-LIN (appendix) | F1 switched to the market forward curve | How does it compare with the industry baseline? |

The main text shows only the M0, M1 and VAR-LIN rows; the rest go into a small ablation table.

### 4.1 Base case (USB's actual collateral, C_min = 1% of deposits), development 2022Q3–2025Q3

| Strategy | Cum P&L ($bn) | Cum NII | Quarterly vol | Worst quarter | Min LCR | Min survival margin | Avg MBS | Avg borrowing |
|---|---|---|---|---|---|---|---|---|
| M0 | 21.34 | 19.43 | 1.80 | −1.58 | 1.07 | 23.2 | 52.7 | 19.2 |
| M1 | 22.83 | 20.87 | 2.10 | −2.09 | **0.97 ✗** | 5.1 | 74.8 | 0.0 |
| **VAR-LIN** | 22.07 | 20.14 | **1.55** | **−0.60** | 1.00 | 4.8 | 57.4 | 18.8 |
| XGB-LIN | 21.07 | 18.08 | 1.64 | −1.02 | 1.01 | 4.8 | 37.4 | 19.1 |
| VAR-XGB / VAR-LIN-0 | Same as VAR-LIN | | | | | | | |
| FWD-LIN | 21.82 | 20.07 | 1.57 | −0.60 | 1.00 | 4.8 | 57.3 | 20.2 |

2026 holdout (3 quarters), cumulative P&L; no strategy breached any constraint:

| M0 | M1 | VAR-LIN | XGB-LIN | FWD-LIN |
|---|---|---|---|---|
| −0.15 | 0.41 | 0.46 | 0.60 | 0.63 |

**Interpretation.**

- **Which constraints bind.** With USB's actual collateral, **the binding constraints are the
  LCR and the capital (IRRBB) limit, not the 90-day survival constraint**.
- **Why.** USB has about $79bn of lendable residential loans that can be pre-pledged for
  standby funding, so liquidity "insurance" is cheap.
- **What this means for F2.** Neither the choice of F2 model nor the transmission **changes**
  the decision; the three variants are identical.

This is a result in itself: for a large bank with ample collateral such as USB, the rate-risk
budget is more binding than liquidity.

### 4.2 When does the liquidity constraint bind? (sweep of C_min and the lendable share)

| Setting | VAR-LIN capacity k | VAR-LIN-0 (no transmission) margin under common stress | VAR-XGB margin under common stress |
|---|---|---|---|
| C_min = 2% | 0 | +0.2 | +0.2 |
| C_min = 5% | 2.1 | **−4.5** | **−4.5** |
| C_min = 8% | 5.3 | **−7.1** | **−15.7** |

When C_min rises, the optimiser's first response is to **pay commitment fees for pre-positioned
capacity k**. This costs almost nothing: cumulative P&L differs by only about $0.02bn. The
version without transmission is systematically **under-prepared**, because its deposit stress
does not worsen in the hike scenarios.

With **scarce collateral** (lendable share 10%, C_min 5%; `fig_bt_scarce_collateral.png`),
liquidity must be met by holding assets:

| Strategy | Cum P&L | Quarterly vol | Avg MBS | Common-stress margin | Breach quarters |
|---|---|---|---|---|---|
| M0 | 21.34 | 1.80 | 52.7 | +3.9 | — |
| **VAR-LIN** | 22.53 | **0.85** | 34.2 | −0.9 | 1 (shortfall 0.85) |
| VAR-LIN-0 | 22.78 | 1.47 | 55.5 | −4.5 | 0 |
| VAR-XGB | 22.06 | 1.55 | 57.4 | −4.5 | 0 |
| XGB-LIN | 22.32 | 0.74 | 30.4 | −0.9 | 1 |

Block bootstrap (`bt_bootstrap_dev.csv`), differences in volatility relative to VAR-LIN:

- VAR-LIN-0: **+0.62 [0.29, 0.97]**;
- VAR-XGB: **+0.70 [0.33, 1.10]**.

Neither interval contains 0. The differences in cumulative P&L are not significant.

→ **The value of transmission is risk management, not return.**

- Once liquidity binds, the strategy with transmission **holds less long-duration MBS**,
  because "rate hikes" means both falling security values and deposit outflows. Its
  volatility is significantly lower.
- Strategies without transmission run short under the same stress.

Caveat: the common stress uses LIN's transmission model, which favours VAR-LIN, so it cannot
count as independent evidence. The independent evidence is the realised volatility from the
bootstrap.

**With no collateral at all** (lendable share 0), all secured borrowing must be collateralised
by securities. The optimised strategies are forced to deleverage and cannot meet the survival
constraint in 1–3 quarters. Those quarters are reported as `HARD_BREACH` (e.g. VAR-LIN's
cumulative shortfall of $21.6bn) and **are not hidden**.

### 4.3 Robustness (base case, relative to M0, 90% intervals)

- **VAR-LIN vs M0:** cumulative P&L +0.73 [−0.67, 2.06]; **volatility −0.25 [−0.44, −0.06]**.
  Lower risk is significant and higher return is not, consistent with v1/v2.
- **ML in F1 (XGB-LIN vs VAR-LIN):** P&L −0.99 [−4.17, 1.93], not significant.

## 5. Conclusions (replacing v2 Section 4)

1. The value of rolling optimisation lies in **significantly lower risk**; a static LP
   violates the LCR.
2. F1: neither VAR nor XGB beats the random walk, and ML did not significantly improve
   decisions in the backtest.
3. **F1 → F2 transmission is necessary.** For USB, hikes lower both the median and the tail
   of deposit growth while also depressing security prices. When liquidity binds, strategies
   that ignore this are systematically under-prepared and have significantly higher realised
   volatility.
4. For a bank with **ample collateral** such as USB, the binding constraints are the
   rate-risk (capital) budget and the LCR. The 90-day survival constraint can be met cheaply
   with pre-pledged funding capacity. The scarcer the collateral, the more F2 and the
   transmission matter.
5. Stress definitions (C_min, the deposit quantile, the lendable share) are governance
   decisions. Report sweeps, not a single point.

## 6. Remaining limitations

- The lendable share 0.6, the MBS spread −75bp, the convexity −80 and the repo haircuts are
  set by the authors. Actual FHLB and discount-window capacity should be checked against
  USB's 10-K.
- The maturity split of M0's Treasuries (1/3 two-year, 2/3 five-year) is still an
  assumption; HTM is exogenous.
- AOCI starts from 0 at the beginning (USB's existing AOCI is not included); tax is paid
  quarterly on economic P&L.
- The confounding of rate cuts with crises makes LIN's 5% tail too fat in cut scenarios.
- The 2022Q3 decision has no lagged LCR disclosure; the 2023Q3–Q4 disclosures are
  interpolated.
- 2026 is pseudo-out-of-sample.

## 7. Reproduction

```bash
python src/collect_data.py usb_extra          # USBNA collateral, RWA, CET1, securities mix
python src/f1_rates.py dev && python src/f1_rates.py holdout
python src/f2_conditional.py dev && python src/f2_conditional.py holdout
python src/backtest.py dev && python src/backtest.py holdout
python src/backtest.py dev loan_lendable=0.1 c_min_dep=0.05      # scarce collateral
python src/backtest.py holdout loan_lendable=0.1 c_min_dep=0.05
python src/bt_robustness.py && python src/bt_figure.py && python tests/test_alm.py
```

New data:

- `data/raw/usb_extra.csv` (FDIC);
- `usb_lcr_rows.csv` (USB LCR disclosure rows extracted from the original project, 15 quarters);
- `fred_MORTGAGE30US.csv`, `fred_DFF.csv`, `fred_DGS7.csv`.
