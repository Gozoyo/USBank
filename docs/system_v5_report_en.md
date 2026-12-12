# A Forecast-Driven Liquidity ALM System for U.S. Bancorp — v5 Report

MATH 583 final project · 2026-12-11 · code: https://github.com/Gozoyo/USBank

> **LCR rule update (2026-12-12):** the LCR now applies the Level 2 cap (Level 2 ≤ 40% of HQLA)
> and counts Ginnie Mae MBS as Level 1. All result files were rerun with it. The numbers in
> this report predate the update and are kept as a historical record; current results are in
> `definitions_and_framework_en.md` and `usb_vs_model_en.md`.

## 0. What this study claims, and what it does not

**Research question.** How do changes in interest rates move a bank's *liquidity demand*
(deposit outflows) and its *liquidity supply* (the value of its liquid assets) at the same
time? And given rate and deposit forecasts, how should a bank allocate its **adjustable
liquidity pool** to maximise economic return while staying liquid and within regulatory
limits?

**Object of study.** The adjustable liquidity pool of U.S. Bank N.A.:

- reserves, T-bills, 2y and 5y Treasuries, agency MBS;
- secured borrowing (FHLB and repo) and a committed line;
- pay-fixed interest-rate swaps.

Loans, held-to-maturity securities, deposits and other liabilities are taken as **given**
from the Call Report. They are the bank's franchise decisions, which the treasury cannot
change within a quarter. We therefore measure the **economic return of the adjustable
asset–funding mix**: carry, market-value change, funding cost, hedge and trading costs.

**Not claimed.** We do not forecast U.S. Bancorp's accounting profit, its holding-company
LCR, or its total CET1 path. Where the model needs those numbers, it uses approximations
that are stated and checked (Section 5).

**The four models (RQ1–RQ4).**

| Model | Question | Method |
|---|---|---|
| F1 | Where are rates going? | Nelson–Siegel factors; VAR vs XGBoost; RW/forward baselines; real-time shrinkage |
| F2 | How much can deposits run off, *given* a rate path? | Rate-conditional quantile model (XGBoost; linear for interpretation), trained on large peer banks |
| C1 | How does the balance sheet evolve? | Explicit cash-flow ledger with A = L + E asserted every quarter, plus the Liquidity Execution Module |
| C2 | What should the pool hold? | LP: max E[return] s.t. LCR ≥ 1, 90-day survival ∀ scenarios, collateral, CET1/AOCI risk budget, trade size, hedge limit |

## 1. Problem 1 — Is "Liquidity Supply ≥ Liquidity Demand" really achieved?

v5 enforces liquidity at two levels: a **planning** constraint and an **execution**
constraint.

### 1.1 Planning level (inside C2, at the decision date)

**LCR (30 days).** Unencumbered HQLA ≥ net cash outflows. HQLA weights are 1 for Level 1
assets and 0.85 for agency MBS. Outflow rates come from USB's public LCR disclosure
(the t−1 disclosure, because of the publication lag).

**90-day survival, for every scenario s.** The scenario set has 11 members:

- 5 F1 rate scenarios;
- 6 BCBS IRRBB shocks.

In each scenario:

C(x, s) = Σ unencumbered securities × (1 − price loss(s) − fire-sale haircut) − margin calls(s) + committed line − swap margin outflows(s)

Liquidity demand is

D(s) = F2's 5% quantile deposit outflow given s's rate change + LCR non-deposit outflows

The constraint is C(x, s) − D(s) ≥ C_min.

The constraints are **hard in the mathematical sense** because C2 is solved lexicographically:

1. Phase 1 solves with no slack at all.
2. Phase 2 is used only if phase 1 is infeasible. Internal limits may then be exceeded (flagged).
3. Phase 3 is used only if no feasible decision exists. It minimises the regulatory shortfall
   and reports it as `HARD_BREACH`.

**Assumptions behind the planning layer, and why they are reasonable:**

| Assumption | Why it is reasonable | Where it can fail |
|---|---|---|
| Unencumbered Treasuries and agency MBS can be monetised within 90 days at a stressed price minus a haircut (0–4%) | Deep markets; these assets are LCR-eligible by regulation | Market-wide dysfunction (e.g. Treasuries in March 2020); tested in §1.3 |
| Haircuts and pledged collateral follow FHLB/repo practice (2–7%) | Typical published haircut schedules | Haircuts are higher in a crisis |
| Deposit stress is a 5% quantile, conditional on the rate scenario | Supervisory stress tests use severe-but-plausible outflows | SVB-type runs lie beyond the 5% quantile; C_min is the extra buffer |

### 1.2 Execution level (inside C1, during the quarter) — the Liquidity Execution Module

The planning layer shows that assets *could* cover demand. It does not show that cash *is
there* when outflows hit. v4 tracked cash only at quarter end, and its strict OOS test failed
for exactly this reason: in 4 quarters the reserves ended negative. v5 adds the cash equation:

    C(t+1) = C(t) + cash inflows + settled security sales + settled borrowings − cash outflows,
    and C ≥ cash_min (= 0) at every point of the quarter.

- **Path assumption (conservative).** Within a quarter, *all outflows arrive before any
  inflow*. The intra-quarter trough is therefore C(t) + Σ negative flows.
- **Funding ladder.** If the trough is below `cash_min`, the treasury raises the gap in a fixed
  order. Each step has a settlement time that fits well inside a quarter:
  1. draw the committed line;
  2. sell T-bills (T+1);
  3. secured borrowing (repo/FHLB, same day), within its collateral capacity
     (lendable loans + Σ (1 − haircut) × securities − existing borrowing);
  4. sell 2y, then 5y notes (T+1);
  5. sell MBS last, because TBA settlement can take up to a month.
- **Reporting.** Anything still missing is an *unresolved* shortfall that would need the
  discount window. It is reported and never netted away.
- **Balance-sheet update.** Securities fall, borrowing rises, and the AOCI on any sold share
  is realised. Bid-ask costs, an optional forced-sale discount, and half a quarter of interest
  on new borrowing reduce P&L.
- **Checks.** The stock-flow identity is asserted after execution (and unit-tested).

### 1.3 Results

Model = VAR-XGB, the main strategy. Values in $bn unless stated.

| Window | Min cash trough before execution | Quarters needing execution | Cash raised | Execution cost | Unresolved | Min cash after execution |
|---|---|---|---|---|---|---|
| Development 2022Q3–2025Q3 | −5.8 | 7 of 13 | 20.6 | $24mn | **0** | 1.7 |
| Holdout 2025Q4–2026Q2 | −2.0 | 1 of 3 | 2.0 | $0.1mn | **0** | 3.8 |
| 2015Q1–2022Q2 (post-hoc for v5, see §6) | −23.0 (2022Q3 deposit outflow) | 17 of 30 | 51.9 | $119mn | **0** | 0.7 |

**Every gap was closed with secured borrowing.** That is the key assumption, so we stressed
it directly: the repo and FHLB markets closed during execution, and every forced sale bearing
the full fire-sale haircut.

| Repo-shut stress | Development | 2015–2022 |
|---|---|---|
| How the gap was closed | Sales | $23.7bn of 2y notes and $27.8bn of MBS sold |
| Execution cost | $160mn | $1.36bn |
| Unresolved shortfall | 0 | 0 |
| Return vs USB actual | still positive (+1.11) | still positive (+5.37) |

**Answer to Problem 1.** Liquidity supply ≥ liquidity demand now holds at three levels:

- **Planning:** LCR and 90-day survival are hard constraints.
- **Execution:** cash never goes below 0 inside a quarter, even under the conservative
  path assumption.
- **Repo closure:** it still holds when repo markets shut.

What remains an assumption is that agency MBS can be sold within the quarter. That is
standard regulatory practice for Level 2A assets, but it is not guaranteed in a market-wide
crisis.

## 2. Problem 2 — Does the forecast really reach the optimisation? Constraint attribution

For every LP solve we record, for each constraint:

- its **slack** (distance to the limit, in natural units);
- its **shadow price** (HiGHS dual), meaning the gain in expected quarterly return from
  relaxing it by one natural unit, which equals the loss from tightening it;
- whether it **binds** (slack ≈ 0 and shadow > 0).

The **binding frequency** is the share of quarters in which it binds
(`results/v5_attribution.csv`, `fig_v5_attribution.png`).

Main strategy (VAR-XGB):

| Constraint | Binding share, dev | Binding share, holdout | Binding share, 2015–22 | Shadow price when binding | Median slack |
|---|---|---|---|---|---|
| **CET1/AOCI risk budget** (worst IRRBB after-tax loss ≤ cap) | **0.92** | **1.00** | **1.00** | **$15–19mn / quarter per +10bp of RWA** | 0bp |
| Hedge-designation limit (swaps ≤ 50% of 5y + MBS) | 1.00 | 0.67 | 0.63 | $1.5–2.8mn per $1bn | 0 |
| LCR ≥ 1 | 0.15 | **1.00** | 0.00 | $5–9mn per +10pp LCR_min | 0.11 LCR points (dev) |
| Turnover (≤ 25% of the book per quarter) | 0.31 | 0.67 | 0.10 | ~$1mn per $1bn | |
| Reserves ≥ 0 (LP bound) | 0.31 | 0.00 | 0.40 | < $1mn per $1bn | |
| 90-day survival ∀s (where F2 enters) | **0.00** | **0.00** | **0.00** | 0 | $29–46bn |
| Collateral capacity | 0.00 | 0.00 | 0.00 | 0 | $49–78bn |

**Interpretation.**

- **What drives the decisions.** USB's adjustable pool is limited by the **capital cost of
  rate risk** (AOCI under IRRBB shocks) and, in 2025–26, by the **LCR**. It is not limited
  by 90-day survival. Most of the extra return comes from holding more MBS, which earns
  carry, while pay-fixed swaps keep the CET1 hit within budget. The hedge limit binds for
  the same reason.
- **What this means for F2.** The rate-conditional deposit forecast enters only through the
  survival constraint, which has $29–46bn of slack. It therefore **does not change the
  optimal decision** at USB's actual collateral levels. VAR-XGB, VAR-LIN and VAR-XGB-0 (no
  F1→F2 link) give identical results. This is a finding, not a bug: for a bank with a large
  HQLA-eligible book, deposit-stress *precision* has no marginal value. Deposit-stress *level*
  matters through the LCR.

### 2.1 When does F2 matter? (no crisis manufactured)

Rather than inventing a liquidity crisis, we varied the two parameters that realistically
determine whether survival binds (`results/v5_f2_grid.csv`):

- **collateral capacity:** lendable share of residential loans, 0.1–0.6 (USB's
  realistic range is roughly 0.3–0.6);
- **survival buffer** C_min: 1–5% of deposits.

| | C_min = 1% | C_min = 3% | C_min = 5% |
|---|---|---|---|
| Survival binds, dev (any lendable) | 0% | 15% | 15% |
| Allocation change from the F1→F2 link | 0 | 0 | **$4.1bn per quarter, at lendable 0.1 only** |
| Allocation change, linear vs XGB F2 | 0 | 0 | **$42bn per quarter at lendable 0.1** (LIN is more conservative and has 1 hard breach) |
| Survival binds, 2015–2022 | 0% | 0% | 0% |

**Answer to Problem 2 — when do ML forecasts improve bank decisions?** A forecast can
change a decision only if it enters a **binding** constraint or the objective with an
edge larger than its error.

- **F2 (deposits).** For USB it matters only when collateral is scarce (lendable ≈ 0.1)
  *and* the survival buffer is high (≥ 5% of deposits). A smaller or less HQLA-rich bank
  sits much closer to that region. That is where a rate-conditional deposit model earns its
  keep.
- **F1 (rates).** F1 enters the objective, and its value is measured in §3.
- **Value of the binding constraints.** The shadow prices give a direct dollar value of the
  regulatory and risk limits: one extra 10bp of CET1 risk budget is worth about
  $15–19mn per quarter to the pool.

## 3. Problem 4 — Does return maximisation produce overly aggressive strategies?

In v4, the risk-neutral LP made **bang-bang** duration decisions. When the curve was flat
(2018Q4–2022Q2), a +10–20bp upward drift in the VAR level forecast was enough to move the
entire pool out of fixed-rate securities. This looked good in 2022, but it was a single bet
on one event, not skill.

v5 uses **forecast shrinkage**, ŷ_used = (1 − λ)·y_current + λ·ŷ_model, with one λ per
Nelson–Siegel factor. λ is chosen **in real time and never from backtest P&L**. It is the
forecast-combination weight λ_k = clip(Σ d·e / Σ d², 0, 1), where:

- d = model forecast change − random-walk forecast change;
- e = realised change − random-walk forecast change;

using only forecasts whose target date is no later than the decision date.

Estimated λ:

| Window | Level | Slope | Curvature |
|---|---|---|---|
| 2015–2022 | 0.00 | 0.09 | 0.01 |
| Dev | 0.00 | ≈ 0.45 | 0–0.16 |

So the data say that the 3-month level forecast adds nothing beyond "no change". This
agrees with the F1 Diebold–Mariano results, where VAR does not beat the random walk.

| | Pool P&L vs USB actual, dev | Holdout | 2015–2022 | Volatility vs USB, 2015–2022 |
|---|---|---|---|---|
| λ = 1 (no shrinkage, v4 behaviour) | +1.73 | −0.66 | +10.53 | −2.00 |
| **λ real time (v5)** | **+1.26** | **+2.80** | **+6.51** | −0.92 |
| λ = 0.5 | +1.33 | +2.76 | +12.71 | −1.89 |
| λ = 0 (no-change forecast) | +1.22 | +2.83 | +5.91 | −0.85 |

**Value of the F1 forecast** (v5 minus λ = 0), with block-bootstrap 90% intervals:

- dev: +0.04 [−0.09, 0.25];
- 2015–2022: +0.60 [−0.79, 1.24].

Neither is significant.

**Answer.**

- **Shrinkage removes the aggressive, forecast-driven swings.** The return results are
  stable whether shrinkage is real-time or λ = 0.
- **The remaining advantage over USB is not forecasting skill.** It comes from the
  *constraint structure*: a fixed CET1/AOCI risk budget plus hedging. USB's own IRRBB CET1
  hit rose from 213bp to 468bp in 2019–2021; the model kept it at ≤ 213bp.
- **Remaining aggressive features, stated openly:**
  - the pool concentrates in agency MBS plus swaps (holdout average $96bn of MBS vs USB's
    $62bn);
  - the LP stays risk-neutral inside its constraints.

  The CET1 budget, the 25% turnover limit, the 50% hedge limit and the 54bp MBS–Treasury
  basis shock are what bound it.

## 4. Return and risk results (v5 main configuration)

$bn; pool P&L pre-tax; "vs M0" means relative to USB's actual pool run through the same
ledger.

| Window | Status | USB actual: cum P&L / vol | Model: cum P&L / vol / worst quarter | Min LCR | Hard breaches | 90% CI of P&L difference | 90% CI of vol difference |
|---|---|---|---|---|---|---|---|
| Dev 2022Q3–2025Q3 | Used for design | 21.34 / 1.80 | 22.60 / 1.36 / −0.17 | 1.00 | 0 | +1.26 [−1.98, 4.18] | −0.44 [−0.75, −0.09] |
| Holdout 2025Q4–2026Q2 | Seen in v3, so secondary | −0.15 / 1.08 | 2.65 / 0.64 / +0.51 | 1.00 | 0 | (3 quarters) | |
| 2015Q1–2022Q2 | v4 confirmatory; v5 post-hoc | −2.00 / 2.70 | 4.50 / 1.79 / −5.93 | 1.07 | 0 | +6.51 [−6.51, 18.54] | −0.92 [−1.34, −0.27] |

What the evidence supports:

- **Consistent:** lower P&L volatility, significant in both long windows.
- **Not significant:** higher cumulative return.

**ML comparisons (factorial design, 2015–2022):**

- XGB-XGB vs VAR-XGB: −0.65 [−1.24, −0.18]. ML in F1 slightly *hurts* decisions.
- VAR-LIN vs VAR-XGB: 0 (F2 does not bind).
- Link vs no link: 0.

## 5. Problem 3 — Is the balance sheet realistic enough?

It is approximate by design. Every approximation, its reason and its check:

| Approximation | Reason | Check |
|---|---|---|
| USBNA Call Report (bank) instead of the USB holding company | Quarterly, public, consistent with the peer panel | LCR rows converted to *rates per $ of deposits*, so entity size does not matter |
| AFS split into 2y/5y/MBS buckets by Call Report shares; Treasuries split 1/3 : 2/3 | No CUSIP-level holdings are public | **AOCI test:** our price model applied to USB's actual AFS book matches reported AOCI changes with correlation 0.84 (2015–22); see below for 2022–25 |
| Duration/convexity per bucket; MBS negative convexity | Standard ALM bucket approach | Robustness: MBS duration and convexity × 1.25 → conclusions unchanged |
| Loans, HTM, deposits and other items exogenous (taken from actual data) | They are franchise decisions, not treasury decisions | M0 reproduces USB's actual equity path exactly (unit test) |
| LCR outflow rates before 2022Q3 frozen at the earliest disclosure | Earlier rows are not in our data | Robustness: × 0.8, × 1.2, or the 2022–25 average → P&L differences of 6.51–6.59, no breaches |
| Pool P&L is economic (carry + MV), not GAAP net income | The adjustable mix is the object of study | NII, realised gains, AOCI and CET1 with/without AOCI are reported separately |

**Why the AOCI match is weaker in 2022–25.** The correlation falls to 0.38 because of three
events our pool model does not represent:

- USB's 2022 AFS→HTM transfer, which freezes AOCI and amortises it afterwards;
- its 2023 securities sales;
- the Union Bank acquisition.

This is a known limit of treating HTM as exogenous.

**USB actual vs model: average balance sheet** (`results/compare_usb_sheet.csv`,
`fig_compare_usb.png`), dev 2022Q3–2025Q3, $bn:

| | Reserves | Bills | 2y + 5y | MBS | Secured borrowing | Swaps | Duration | LCR | IRRBB CET1 hit | CET1 incl. AOCI |
|---|---|---|---|---|---|---|---|---|---|---|
| USB actual | 60.1 | 0 | 23.0 | 52.7 | 19.2 | 0 | 2.8y | 1.25 | 183bp | 12.82% |
| Model | 18.8 | 21.6 | 0.4 | 76.7 | 0.4 | 38.4 | 3.8y | 1.12 | 167bp | 12.80% |

**P&L attribution, dev (model − USB):**

| Component | Contribution |
|---|---|
| Carry | −1.43 |
| Funding cost saved | +3.01 |
| Swap interest | +0.81 |
| Trading cost | −0.02 |
| Execution cost | −0.02 |
| Market value | −1.09 |
| **Total** | **+1.26** |

Reading the comparison:

- **Where the model's edge comes from:** cheaper funding, plus hedged MBS carry in place
  of short Treasuries.
- **The trade-off it makes:** it keeps less cash and holds bills instead, which is exactly
  why the execution module is needed.

A fuller comparison of model performance and strategy with USB's existing practice (forecasts
vs the bank's own assumptions, behaviour, regulatory metrics, P&L by rate regime) is in
[usb_vs_model_en.md](usb_vs_model_en.md).

## 6. Problem 5 — Is the backtest credible? The validation chain

We separate *what each window can prove*. We do not let a window prove more than its history
allows.

| Evidence | What it can support | Its limit, stated |
|---|---|---|
| Development 2022Q3–2025Q3 | Design and model selection | In-sample for every choice |
| Holdout 2025Q4–2026Q2 | Secondary consistency check | **Seen by the team in v3**, so not an independent final test; only 3 quarters |
| 2015Q1–2022Q2, v4 strict OOS (pre-registered, hashes in `docs/oos_preregistration.md`) | **Confirmatory evidence for v4**: 5 of 6 hypotheses passed; H2 (cash ≥ 0) failed | (a) LCR rows before 2022Q3 are proxies frozen at a later disclosure; (b) F1/F2 forecast scores in this window were part of model comparison |
| 2015–2022 re-run with v5 | **Post-hoc diagnostic only.** Shows the H2 failure mode is fixed. Not evidence of out-of-sample performance | The execution module, shrinkage and the (optional) cash floor were all introduced *after* seeing the v4 failure. Even where a parameter comes from earlier data (the 3.6% floor from 2005–14), the *decision to add it* used the test result |
| Robustness grid (19 one-at-a-time changes) | Whether the conclusions depend on any one assumption | Changes one assumption at a time; no joint worst case |
| **Forward test** (`docs/forward_test_preregistration.md`) | **The only clean test of v5.** Decision for 2026Q3 recorded and hashed on 2026-12-11, before the 2026Q4 outcome exists | One quarter per step; the outcome arrives about end of January 2027 |

On the three concerns raised:

1. **The 2026 results have been seen.** Agreed. The holdout is demoted to a secondary check.
   The forward test replaces it as the final independent test.
2. **Historical LCR proxies.** The proxy enters only as fixed structural ratios. The
   robustness rows show it shifts minimum LCR (1.00–1.34) and survival margins, but not the
   return or risk conclusions:
   - P&L vs USB: +6.51 to +6.59;
   - 0 breaches in every variant.

   A 2-quarter disclosure lag changes nothing material.
3. **A fix chosen after a failure.** Agreed, and handled by labelling:
   - v4's OOS result stands as recorded, including its failure (frozen files in
     `results/v4_frozen_oos/`; v5 code with the new switches off reproduces it exactly);
   - v5's 2015–2022 numbers are diagnostic only;
   - the operating cash floor is *not* part of the v5 main configuration. Execution
     replaced it, because the right fix for a missing accounting step is to model that step,
     not to add a buffer.

**Robustness summary** (`results/v5_robustness.csv`; model P&L minus USB actual, $bn):

| Change | Dev | Holdout | 2015–22 | Breaches / unresolved |
|---|---|---|---|---|
| v5 main | +1.26 | +2.80 | +6.51 | 0 / 0 |
| Trading cost × 3 | +1.23 | +2.71 | +6.46 | 0 / 0 |
| Repo shut + full fire-sale discount | +1.11 | +2.80 | +5.37 | 0 / 0 |
| MBS spread shock 0 / 100bp | +1.60 / +1.07 | +2.49 / +2.89 | +6.14 / +5.99 | 0 / 0 |
| MBS duration & convexity × 1.25 | +1.02 | +2.56 | +6.34 | 0 / 0 |
| MBS yield −100bp (lower carry) | +1.05 | +2.73 | +6.22 | 0 / 0 |
| No swaps | +0.27 | +0.90 | +4.35 | 0 / 0 |
| Collateral lendable 0.3 | +1.26 | +2.80 | +6.51 | 0 / 0 |
| LCR lag 2 quarters | +1.25 | +2.80 | +6.51 | 0 / 0 |
| LCR proxy × 0.8 / × 1.2 / average | +1.26 / +1.25 / +1.25 | +2.80 | +6.51 / +6.59 / +6.51 | 0 / 0 |
| λ = 1 / 0.5 / 0 | +1.73 / +1.33 / +1.22 | −0.66 / +2.76 / +2.83 | +10.53 / +12.71 / +5.91 | 0 / 0 |

What the grid shows:

- **Robust across the board:** the sign of the return difference, zero breaches, and the
  lower volatility.
- **Most sensitive:** swaps (they deliver most of the dev advantage) and the forecast
  weight λ (only on 2015–2022).

## 7. The narrative, closed

1. **Rates move liquidity demand.** After 2008, a +1pp short-rate rise lowers large-bank
   deposit growth by about 1.5pp at the median and 2.3pp at the 10% quantile (H.8,
   1985–2025, quantile regression). Before 2008 the effect is absent, so F2 is trained on
   post-2008 peer data and conditioned on the rate path.
2. **Rates move liquidity supply.** The same rate shock lowers the stressed value of the
   securities book. C2 sees both effects in every scenario.
3. **Which effect binds for USB.** Supply-side capital risk (AOCI/CET1) and the LCR bind;
   90-day survival does not. So the best use of forecasts is to set the *level* of risk,
   not to time it. Shrunk F1 forecasts and an F2 that rarely binds are the honest result.
4. **Liquidity holds in execution, not only on paper.** The execution module closes every
   intra-quarter gap, by borrowing or, if repo is shut, by selling. No unresolved
   shortfall appears in any window or stress.
5. **What return improvement is credible.** Lower volatility at an equal-or-lower capital
   risk budget is consistent and significant. A higher return is consistently positive
   but not significant. It comes from hedged MBS carry and cheaper funding, not from rate
   prediction.
6. **What would change the conclusion.** The forward test; a bank with scarce collateral,
   where F2 would bind; and a joint worst case of repo closure plus an MBS spread shock
   plus a deposit run beyond the 5% quantile.

## 8. Limitations

- The LP is risk-neutral within its constraints. Mean-CVaR is a natural extension.
- Results are single-bank only. A held-out-bank test would need peer LCR rows.
- HTM, the AFS→HTM transfers and M&A are outside the pool model.
- Swaps are cleared and carry no counterparty risk; swap spread = 0.
- Execution uses a conservative within-quarter ordering rather than daily cash-flow data.

## 9. Reproduction

```bash
python src/backtest.py dev ; python src/backtest.py holdout ; python src/backtest.py oos
python src/v5_experiments.py        # attribution, F2 relevance grid, robustness grid (~2 min)
python src/bt_robustness.py dev ; python src/bt_robustness.py oos
python src/compare_usb.py ; python src/bt_figure.py
python src/forward_test.py          # records the 2026Q3 forward decision
python src/backtest.py oos exec_on=0 shrink=1   # reproduces the frozen v4 OOS exactly
python tests/test_alm.py            # 12 tests
```

Earlier reports, in Chinese: `docs/system_v4_report.md` and earlier versions.
Literature: `docs/literature.md`.
