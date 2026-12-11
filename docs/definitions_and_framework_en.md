# Definitions, time structure and design rationale (v6)

Date: 2026-12-11 · Scope: response to the professor's review (8 points) · Framework unchanged:
**F1 → F2 → C1 → C2**

This document does four things:

- pins down every quantity the system uses, with its time index;
- adds a multi-period version of C2;
- separates normal liquidity management, regulatory liquidity, tail-risk defence and capital;
- explains why each model was chosen over the alternatives.

Two classical ALM techniques, bond dedication and immunization, are added as benchmark
strategies.

No earlier result changes. Every strategy from v1–v5 reproduces to the last digit
(max |Δ| = 0 over all logs, including the frozen 2026Q3 forward decision). The v6 strategies
are added as extra rows.

| Professor's point | Where it is answered | What was added |
|---|---|---|
| 1. Sharper definitions (what is "liquidity demand"?) | §2, §3 | Glossary with symbols, units and time index; liquidity demand and supply written out term by term, with a 2025Q3 numerical example |
| 2. Time indicator; multi-period model | §1, §6 | Every variable indexed by quarter t and planning stage τ; **C2-MP**, a 4-quarter rolling-horizon LP (`src/alm_mp.py`) |
| 3. Why this model and not others | §8 | Criteria, alternatives considered, and the evidence for each module |
| 4. Liquidity process + capital adequacy + equity | §4, §5 | End-to-end liquidity process; equity and CET1 dynamics; a post-stress CET1 floor; how liquidity actions hit capital |
| 5. Industry risk measures vs our proxies | §5 | Mapping table: LCR, NSFR, ΔEVE, ΔNII, CET1, post-stress CET1, leverage, internal liquidity stress test; computed for every strategy |
| 6. Monthly vs quarterly data | §1 | One frequency rule for all data, with a source-by-source table |
| Bond dedication and immunization | §7 | Two benchmark strategies, DED and IMM, run in all three windows |
| Normal liquidity vs tail defence; LCR, VaR, equity | §3 | Four-layer separation; what LCR is and is not; why the F2 quantile is not a VaR; why equity is not liquidity |

---

## 1. Time structure and data frequency

### 1.1 Clocks

| Index | Meaning | Values |
|---|---|---|
| **t** | Calendar quarter: the decision clock of C1 and C2 | 2015Q1 … 2026Q3; one period = one quarter |
| **m** | Calendar month: the clock of F1 only | month-end, 2009-10 … 2026-11 |
| **τ** | Planning stage inside one C2-MP problem solved at t | τ = 0 … H−1, stage τ = quarter t+τ; H = 4 |
| **s** | Stress scenario | s = 1 … 11 (5 F1 scenarios + 6 BCBS IRRBB shocks) |

**Decision timing.**

- A decision dated t is taken at the end of quarter t, using the information set 𝓘_t.
- 𝓘_t contains only data published by then:
  - market data up to the last day of quarter t;
  - USB's LCR disclosure for t−1 (published about 45 days after quarter end);
  - peer Call Reports up to t−1.
- The decision is held through quarter t+1. It is then realised with quarter t+1 data.
- Every C2 problem is solved again at t+1 with 𝓘_{t+1}.

```
end of quarter t                 during quarter t+1                 end of quarter t+1
  𝓘_t available         ->  hold x_t; deposits move; execution   ->  realise P&L, AOCI, equity;
  F1 (origin m = last         module covers any intra-quarter         re-forecast; re-solve C2
  month of t, h = 3)          cash shortfall (C1)                     with 𝓘_{t+1}
  F2 (target t+1)
  C2 solves x_t
```

### 1.2 One frequency rule

All modules exchange data at **quarter-end**. Inside a module, a series keeps its native
frequency. It is converted to the quarterly clock by one rule:

> **Stocks** (yields, balances, deposits, holdings) are taken at **end of period**.
> **Rates of activity and conditions** (fed funds average, VIX, oil) are **period averages**.
> **Flows** (income, deposit growth) are **differences of end-of-period stocks**, or quarterly
> sums of year-to-date items.
> **Publication lags** are applied before alignment.

| Source | Native frequency | Used in | Conversion to the model clock | Lag applied |
|---|---|---|---|---|
| Treasury CMT yields 1m–30y (FRED DGS*) | daily | F1, C1/C2 | month-end (F1); quarter-end (C1/C2, F2 rate keys) | none (market data) |
| Effective fed funds DFF; IOER/IORB | daily | C1/C2 | quarter-end | none |
| 30y mortgage rate (MORTGAGE30US) | weekly | C1/C2 (MBS yield) | quarter-end | none |
| Fed funds monthly, VIX, Brent | monthly / daily | F1 features, F2 features | monthly mean (F1); quarterly mean (F2) | none |
| CPI, unemployment | monthly | F1, F2 features | month value; quarterly mean | 1 month (released the next month) |
| ACM term premium | daily / monthly | F1 (TPF benchmark) | month-end | none |
| H.8 deposits (DPS*) | weekly | rate → deposit evidence (RQ2) | quarter-end | none |
| FDIC Call Reports (USB and 318 banks) | quarterly, quarter-end stocks; income YTD | F2 target and features, C1 balance sheet | stocks as reported; YTD income → quarterly flows | peers: train only on targets ≤ t−1 |
| USB LCR disclosure (rows 1–34) | quarterly; **averages of daily values** by regulation | C2 (LCR, non-deposit outflows) | converted to **rates per $ of deposits** and applied to quarter-end deposits | 1 quarter |

**Why F1 is monthly while C2 is quarterly.**

- Yields are observed daily, so monthly origins give three times as many forecast evaluations
  (2010–2025: 192 months vs 64 quarters). This makes the Diebold–Mariano tests meaningful.
- Only the origin in the **last month of quarter t** with horizon **h = 3 months** enters C2.
  Its target is exactly quarter-end t+1, so the monthly and quarterly clocks meet at
  quarter-ends.

**Why the LCR disclosure is used as ratios.**

- The disclosure is a quarterly average for the holding company. The Call Report is a
  quarter-end figure for the bank (USBNA).
- Dollar amounts would mix two entities and two timings. Rates per $ of deposits (HQLA,
  outflows) are applied to USBNA's quarter-end deposits instead.

---

## 2. Glossary (all $bn unless stated; t = quarter)

| Symbol | Definition | Source / rule |
|---|---|---|
| Dep_t | USBNA total deposits at end of t | Call Report DEP |
| g_{t+1} | Deposit growth t → t+1, % = 100 (Dep_{t+1}/Dep_t − 1) | F2 target |
| q^{F2}_{τ,t+1}(s) | F2 conditional τ-quantile (τ = 5%) of g_{t+1}, given scenario s's change in the 3m and 10y yields | F2, quantile XGBoost |
| x_{t,i} | Holdings after trading, i ∈ {reserves, bills, 2y, 5y, agency MBS}, market value | C2 decision |
| e_{t,i} | Securities pledged (encumbered) | C2 decision |
| b_t | Secured term borrowing (FHLB + repo) | C2 decision |
| k_t | Committed, undrawn secured capacity (fee-bearing) | C2 decision |
| h_t | Pay-fixed 5y swap notional (hedges Treasury rate risk of 5y notes / MBS) | C2 decision |
| NF_t | Exogenous net funding = Dep + other liabilities − HTM − loans − other assets | Call Report |
| E_t | Book equity | C1 ledger |
| CET1_t, RWA_t | Common equity tier 1 capital (regulatory, AOCI excluded) and risk-weighted assets | Call Report RBCT1C, RWAJT; strategy-specific earnings gap added |
| Pool identity | Σ_i x_{t,i} = NF_t + b_t + E_t | C1, checked every quarter |
| HQLA_t | Σ_i w_i^{HQLA} (x_{t,i} − e_{t,i}) + HQLA outside the pool | w = 1 for Level 1, 0.85 for agency MBS (Level 2A, 15% haircut) |
| NCO_t | 30-day total net cash outflows under the LCR rule = nco_rate × Dep_t | USB disclosure row 34 / deposit base |
| D_{t+1}(s) | **Liquidity demand** over the next quarter in scenario s (see §3.1) | F2 + LCR disclosure |
| C_{t+1}(s) | **Liquidity supply** over the next quarter in scenario s (see §3.1) | C1 valuation |
| C_min | Survival floor = 1% of deposits (authors' choice) | PARAMS c_min_dep |
| ΔEVE_t | Change in economic value of the modelled book under an IRRBB shock | §5 |

---

## 3. Liquidity demand, liquidity supply and the four layers

### 3.1 What "liquidity demand" means, term by term

Liquidity demand is the **cash the bank must be able to pay out over the next quarter in a
stressed scenario s**:

```
D_{t+1}(s) =  Dep_t × max(0, −q^{F2}_{0.05,t+1}(s) / 100)          deposit outflow (F2)
           +  Dep_t × nondep_rate_{t−1}                             non-deposit stressed outflows
```

- **Deposit outflow.** The 5% conditional quantile of next quarter's deposit growth, given the
  rate move in scenario s. The deposit stress therefore rises in exactly the rate scenarios
  that also cut the value of the bonds (the F1→F2 link).
- **Non-deposit outflows.** LCR disclosure rows 12, 15, 16, 17 and 18:
  - derivative and collateral outflows;
  - drawdowns of committed credit and liquidity facilities;
  - other contractual and contingent outflows;
  - maturing unsecured debt.

  As a share of deposits they averaged **7.1%** over 2022Q3–2026Q2.
- **Not added again.** The LCR's own deposit run-off rows (5, 10, 11), on average 18.5% of
  deposits, would count deposits twice. They stay only inside the regulatory LCR (layer B).

**Example: decision 2025Q3, main strategy.**

| Item | Value |
|---|---|
| Deposits | $537.7bn |
| Worst F2 5% quantile across the 11 scenarios | −2.76% |
| Deposit outflow | $14.8bn |
| Non-deposit outflows | ≈ $38bn |
| Largest D(s) | **$52.8bn** |

**Liquidity supply** is the cash the bank can raise against the same scenario, valued *in*
that scenario:

```
C_{t+1}(s) = Σ_i (x_{t,i} − e_{t,i}) (1 − price loss_i(s) − fire-sale haircut_i)   unencumbered assets
           + k_t                                                                       committed line
           − Σ_i e_{t,i} (1 − repo haircut_i) price loss_i(s)                          margin calls
           − h_t × max(0, swap loss(s))                                                swap variation margin
```

The survival constraint is **C_{t+1}(s) − D_{t+1}(s) ≥ C_min for every s**.

**Equity is not in C(s).** Equity appears only in the pool identity, as a *source of funds*
(a liability-side item). It is not an asset that can be paid out. The formula
"liquidity supply = cash + bonds + equity" would count the same dollars twice:

- equity is the funding behind the cash and bonds;
- it absorbs *losses*, not withdrawals.

The capital side is treated separately in layer D.

### 3.2 Four layers: normal liquidity, regulatory, tail, capital

The professor's concern is that normal liquidity management and tail-risk defence were mixed
together. The system keeps them as separate layers, each with its own horizon, measure and
mechanism:

| Layer | Question | Horizon | Measure (our name) | Where | Type |
|---|---|---|---|---|---|
| **A. Normal (operating) liquidity** | Can we pay every expected flow inside the quarter, day by day? | intra-quarter | Cash trough C_t + Σ outflows ≥ cash_min; execution ladder | C1 execution module | operational rule, ex post |
| **B. Regulatory liquidity** | Do we meet the LCR rule? | 30 days, prescribed stress | **LCR** = HQLA / NCO ≥ 100% (rule weights) | C2 constraint (hard) | regulatory |
| **C. Tail-risk defence (internal)** | Do we survive a severe, rate-linked deposit and market stress? | 90 days, 11 scenarios | **Survival constraint** C(s) − D(s) ≥ C_min | C2 constraint (hard) | internal stress test |
| **D. Capital adequacy** | Can losses, including those from forced sales, be absorbed? | instant shock / 1 year | CET1-hit cap (internal); **post-stress CET1 ≥ 4.5%** (C2-MP); ΔEVE | C2 constraints; reported | capital |

**What LCR is, and what it is not.**

- The U.S. LCR rule (12 CFR 249) defines LCR = HQLA / total net cash outflows over a
  prescribed 30-day stress, ≥ 100%.
- HQLA eligibility and haircuts (Level 1, 2A, 2B) and the outflow and inflow rates by
  counterparty type are set by the rule.
- It is **not** the general statement "cash supply ≥ cash demand at every point in time".
- In our system only the constraint labelled `lcr` is the LCR:
  - its numerator uses rule weights;
  - its denominator uses USB's own disclosed outflow rates.

  We call it an **LCR proxy**, because the outflow rates are calibrated from the disclosure
  rather than recomputed line by line.
- The 90-day survival constraint (layer C) and the cash-trough rule (layer A) are internal
  measures. They are never called LCR.

**Why the F2 5% quantile is not a VaR.**

- A VaR is a quantile of a *loss* distribution of a portfolio's value. For example, a 95% VaR
  of $100mn means losses exceed $100mn with about 5% probability.
- q^{F2}_{0.05} is a quantile of the **liquidity-demand** distribution (deposit growth). The
  right name is a *stress quantile of liquidity demand*, sometimes called liquidity-at-risk.
- Like a VaR, it says nothing about how large the outflow is when the quantile is breached.
  On the peer panel (global quantile XGBoost "GX", 12,950 bank-quarters, 2010–2025):

  | Statistic | Value |
  |---|---|
  | Breach rate | 3.7% |
  | Average overshoot beyond the quantile | **5.9 percentage points** of deposits |
  | Median overshoot | 2.4 pp |

  Source: `results/v6_tail_beyond_q05.csv`.
- That is why the quantile is never the only defence. C_min adds 1% of deposits. Layer B
  holds HQLA against the regulatory 18.5% run-off, roughly 4.5× USB's worst quarter, and is
  the binding liquidity constraint at USB's collateral levels.
- A note on names: "VAR" in F1 is a *vector autoregression*, not Value-at-Risk.

---

## 4. The liquidity process end to end

| Step | When | What happens | Module | Output / control |
|---|---|---|---|---|
| 1. Information set | end of t | Market data at t; USB balance sheet at t; LCR disclosure for t−1; peer Call Reports ≤ t−1 | data layer | 𝓘_t, publication lags enforced |
| 2. Forecast rates | end of t | Nelson–Siegel factors; VAR centre shrunk towards no-change by the real-time weight λ (λ_L = 0); error fan from past forecast errors | F1 | 5 rate scenarios |
| 3. Forecast liquidity demand | end of t | Conditional 5% quantile of deposit growth for each rate scenario and each IRRBB shock | F2 | D_{t+1}(s), s = 1..11 |
| 4. Measure | end of t | LCR proxy; survival margin per s; CET1 hit under 6 IRRBB shocks; post-stress CET1 | C1 valuation | constraint inputs |
| 5. Optimise | end of t | Lexicographic LP: phase 1 all limits hard; phase 2 internal limits may be exceeded (flag `limit_exceeded`); phase 3 minimum regulatory/survival shortfall (flag `HARD_BREACH`) | C2 or C2-MP | x_t, e_t, b_t, k_t, h_t; shadow prices |
| 6. Execute (normal liquidity) | during t+1 | Outflows assumed to arrive before inflows. If the cash trough falls below cash_min, the gap is filled in this order: draw the committed line k → sell bills (T+1) → secured borrowing within collateral → sell 2y/5y → sell MBS (TBA, last). Anything still missing is reported as unresolved | C1 execution | cost, realised losses, unresolved gap |
| 7. Realise and reconcile | end of t+1 | Coupons, price changes (AOCI), swap margin, funding cost, tax; equity and CET1 rolled; stock-flow identity checked to 1e-6 | C1 ledger | P&L, E_{t+1}, CET1_{t+1} |
| 8. Monitor and escalate | every t | Status flag, binding constraints and shadow prices logged; breaches never netted away | logs | `bt_log_*.csv` |

### 4.1 Capital adequacy and equity

**Equity dynamics** (C1):

```
E_{t+1} = E_t + (1 − tax) × P&L_{t+1} + other equity changes
```

- P&L = interest + market-value change + swap result − funding − fees − trading cost −
  execution cost.
- "Other equity changes" (dividends, loan-book earnings) are taken from USB's actual equity
  path. M0 reproduces USB's equity exactly (unit test).

**Regulatory CET1.**

- USB is a Category III firm and has opted out of including AOCI in CET1. Regulatory CET1
  therefore moves with realised earnings, not with unrealised AFS losses:

  ```
  CET1_{t+1} = CET1^{USB}_{t+1} + cumulative (strategy earnings − USB earnings)
  ```

- Both CET1 excluding and including AOCI are reported. The second shows the loss that would
  hit capital if positions had to be sold, or if the AOCI filter were removed.

**The link between liquidity and capital.**

- A forced sale (step 6) **realises** the unrealised loss on the bonds sold. The loss moves
  from AOCI into retained earnings, and so into regulatory CET1.
- That is why the execution ladder sells bills first and MBS last, and why the execution
  module reports realised losses separately.
- Over 2015–2022 the main strategy spent $119mn on execution (bid-ask and borrowing). DED,
  which pre-funds the stress with cash and bills, spent $0 (§7).

**Capital constraints in C2.**

1. *CET1-hit cap (internal limit).* The after-tax loss of the book, net of swaps, under the
   worst of the six IRRBB shocks plus a 54bp MBS spread shock must not exceed the same share
   of RWA that USB itself carried at the first decision date. This is a "same risk appetite
   as the bank" rule.
2. *Post-stress CET1 floor (regulatory; new in C2-MP).*

   ```
   CET1_t + (E_{t+τ} − E_t) − after-tax loss_j(x_{t+τ}, h_{t+τ}) ≥ 4.5% × RWA_{t+τ}
   ```

   - It holds for every shock j and every stage τ.
   - RWA_{t+τ} = RWA_t + 0.20 × (x_mbs − x_mbs^{USB}), the GSE MBS risk weight.
   - 4.5% is the regulatory minimum. The stress capital buffer is designed to be used up in
     stress, down to this minimum, as in the Fed's stress-test framework.

   It never binds in our sample. The lowest post-stress CET1 is 7.7% for the model and 6.6%
   for USB (2015–2022). It sits in the model as the explicit capital-adequacy guarantee.

---

## 5. Industry risk measures vs our measures

| Industry measure | Standard | Our measure | Relationship | Role |
|---|---|---|---|---|
| **LCR** | 12 CFR 249: HQLA / 30-day net outflows ≥ 100% | `lcr` = rule-weighted HQLA / disclosed NCO rate × deposits | **Proxy** of the same rule (outflow rates calibrated from USB's disclosure, one-quarter lag) | hard constraint (layer B) |
| **NSFR** | 12 CFR 249 subpart K: available / required stable funding ≥ 100% | `nsfr_proxy` with simplified weights: ASF deposits 0.85, equity 1.0, other liabilities 0.5, short secured funding 0; RSF Level 1 securities 0.05, MBS 0.15, encumbered 0.5, HTM 0.10, residential loans 0.65, other loans 0.85, other assets 1.0 | **Proxy**, reported only | report |
| **Internal liquidity stress test** | Regulation YY (12 CFR 252): internal stress tests over several horizons (incl. 30 and 90 days), buffer of highly liquid assets | 90-day survival C(s) − D(s) ≥ C_min, 11 scenarios, F2-driven | **Custom**, same purpose | hard constraint (layer C) |
| **IRRBB ΔEVE** | BCBS d368: six standard shocks; outlier test ΔEVE > 15% of Tier 1 | Worst pre-tax value loss of securities + swaps under the six shocks, / CET1 | **Partial** (no loans, deposits, HTM) | report |
| **IRRBB ΔNII** | BCBS d368 / bank disclosures: 12-month NII change, ±200bp | Repricing gap of the modelled book (time-weighted repricing within 12 months: reserves 1.0, bills 0.875, 2y 0.25, 5y 0.10, MBS 0.05; borrowing −1; pay-fixed swap +1) × 2% | **Partial** (deposit leg identical for all strategies, excluded) | report |
| **CET1 ratio** | 12 CFR 217: ≥ 4.5% + buffers | CET1 / RWA, AOCI excluded (USB's opt-out) | **Same definition** (strategy adjusts earnings and MBS RWA) | report |
| **Post-stress CET1** | Fed stress test / stress capital buffer: post-stress minimum 4.5% | (CET1 − after-tax worst IRRBB loss) / RWA | **Custom stress, standard threshold** | constraint in C2-MP; report |
| **CET1 hit from AOCI** | Supervisors' AOCI sensitivity discussion after 2023 | After-tax worst IRRBB loss / RWA, in bp | **Custom** | internal limit (soft) |
| **Leverage** | 12 CFR 217: Tier 1 / average assets ≥ 4% | CET1 / total assets | **Proxy** (CET1 for Tier 1) | report |

**Results** (`results/v6_risk_measures.csv`; minimum or maximum over each window):

| Window | Strategy | LCR avg / min | NSFR proxy min | ΔEVE max, % CET1 | ΔNII +200bp, $bn | CET1 min | Post-stress CET1 min | Leverage min |
|---|---|---|---|---|---|---|---|---|
| 2015–22 | USB (M0) | 1.38 / 1.11 | 1.27 | **40.6** | 0.48 | 9.88% | 6.57% | 7.6% |
| 2015–22 | Model (VAR-XGB) | 1.37 / 1.07 | 1.28 | 20.8 | 1.33 | 9.86% | 7.73% | 7.5% |
| 2015–22 | Model, multi-period | 1.39 / 1.17 | 1.27 | 20.4 | 1.32 | 9.80% | 7.69% | 7.4% |
| 2022–25 | USB (M0) | 1.25 / 1.07 | 1.36 | 16.6 | 0.94 | 10.18% | 8.49% | 7.7% |
| 2022–25 | Model (VAR-XGB) | 1.12 / 1.00 | 1.36 | 13.5 | 1.59 | 10.10% | 8.62% | 7.9% |
| 2025–26 | USB (M0) | 1.10 / 1.03 | 1.37 | 16.2 | 0.83 | 12.88% | 10.82% | 8.9% |
| 2025–26 | Model (VAR-XGB) | 1.00 / 1.00 | 1.37 | 14.4 | 1.46 | 12.69% | 10.68% | 9.2% |

**How to read the table.**

- **Measures with different results:**
  - The model halves the ΔEVE of the securities book in 2015–2022.
  - It keeps the LCR at the 100% floor, a thinner margin than USB's.
  - It is more asset-sensitive (higher ΔNII when rates rise).
- **NSFR, CET1 and leverage** hardly differ, because loans, deposits and capital are the same
  for all strategies.
- **ΔEVE above 15%** for both strategies in 2015–2022 is a feature of looking at the
  securities book alone. A full-balance-sheet EVE would offset it with the value of sticky
  deposits, which we do not model.

---

## 6. Multi-period C2 (C2-MP)

### 6.1 Formulation

The single-period C2 (v1–v5) re-optimises every quarter, but each problem looks one quarter
ahead. C2-MP plans **H = 4 quarters** (τ = 0..3, quarters t..t+3) in one LP. It implements
only the τ = 0 decision and re-solves at t+1: a rolling-horizon, or model-predictive-control,
scheme.

```
max   Σ_{τ=0}^{H−1}  pnl_τ
pnl_τ = R_τ · x_τ + r^{swap}_τ h_τ − (ff + spread)/4 · b_τ − fee/4 · k_τ − tc · (buy_τ + sell_τ)

s.t. for every τ:
  Σ_i x_{τ,i} − b_τ − E_τ = NF                                   pool identity (A = L + E)
  x_{0,i} = x_{t−1,i} + buy_{0,i} − sell_{0,i}                   trades at t
  x_{τ,i} = (1 + R_{τ−1,i}) x_{τ−1,i} + buy_{τ,i} − sell_{τ,i}    securities roll forward
  E_0 = E_t,   E_τ = E_{τ−1} + (1 − tax) pnl_{τ−1}               equity roll forward
  encumbrance, collateral, LCR ≥ 100%, survival C(s) − D(s) ≥ C_min for all s,
  turnover, CET1-hit cap, hedge designation                      as in single-period C2
  CET1_t + (E_τ − E_t) − after-tax loss_j(x_τ, h_τ) ≥ 4.5% RWA_τ   for all six shocks j
```

**Expected path.**

- Stage 0 uses F1's shrunk 3-month forecast.
- Stages ≥ 1 assume no further expected change, the martingale assumption. F1 has no
  demonstrated skill beyond one quarter: even at 3 months the forward curve beats it.
- NF is held at its current value. D(s) is applied at every stage.

**Lexicographic phases.** As in C2, regulatory and survival constraints are hard at every
stage of the plan.

**Value of planning.** To measure what planning adds, C2-MP is re-solved with stage 0 fixed
to the single-period decision. The gain in planned 4-quarter P&L is the **value of
multi-period planning**. It is ≥ 0 by construction (unit test).

### 6.2 Results

| Window | Single-period: cum P&L / vol | Multi-period: cum P&L / vol | Value of planning, avg (max) per quarter | Planned 4-quarter P&L |
|---|---|---|---|---|
| 2015Q1–2022Q2 (30 q) | 4.51 / 1.79 | 4.08 / 1.83 | $3.8mn ($97mn) | $2.3bn |
| 2022Q3–2025Q3 (13 q) | 22.60 / 1.36 | 22.59 / 1.36 | $0.2mn ($2.8mn) | $6.9bn |
| 2025Q4–2026Q2 (3 q) | 2.65 / 0.64 | 2.65 / 0.64 | $0.2mn ($0.5mn) | $6.4bn |

**Consistency checks.**

- With H = 1, C2-MP reproduces the single-period results exactly (cumulative P&L 4.505).
- H = 8 gives the same result as H = 4 (22.587).
- With a tighter turnover limit (10% a quarter), where planning should matter most,
  multi-period is +$0.02bn in dev and −$0.21bn in 2015–2022.

**Conclusion.**

- Under our assumptions the myopic, quarterly-rolled LP is already almost optimal for the
  4-quarter problem. The value of planning is below 0.1% of planned P&L.
- The first-stage portfolios differ by $2–6bn on average. Those differences are almost free
  in expected value: the LP is nearly indifferent between 2y notes, 5y notes, reserves and
  swaps once the binding LCR and CET1 constraints are met.
- The realised P&L differences (−$0.42bn over 2015–2022) are therefore noise from those
  near-ties, not evidence for or against planning.

The reason is structural:

- With a martingale rate path beyond one quarter, every future stage faces the same expected
  returns.
- The binding constraints (LCR, CET1 hit, survival) are stage-wise.
- Turnover seldom binds.

So the multi-period model does not change the strategy. What it adds:

1. an explicit time dimension and a forward plan (equity, LCR, capital and balance-sheet path
   for the next four quarters), the form in which a treasury presents an ALM plan;
2. the post-stress capital floor checked on the whole path;
3. a framework where path-dependent inputs (e.g. a deposit-growth path, maturing debt,
   multi-quarter F1 forecasts) can be added.

**Forward plan behind the recorded 2026Q3 decision** (`results/v6_mp_plan_forward.csv`, $bn):

| Stage | Quarter | Planned P&L | Equity | Reserves | MBS | Swaps | Borrowing |
|---|---|---|---|---|---|---|---|
| 0 | 2026Q3 | 1.44 | 67.8 | 31.5 | 57.1 | 8.5 | 10.9 |
| 1 | 2026Q4 | 1.63 | 69.0 | 5.2 | 58.0 | 21.0 | 9.9 |
| 2 | 2027Q1 | 1.67 | 70.3 | 0.0 | 47.6 | 0.0 | 10.5 |
| 3 | 2027Q2 | 1.71 | 71.6 | 0.0 | 39.8 | 0.0 | 36.1 |

Late stages hold no reserves and more borrowing. This is the usual end-of-horizon effect: with
no stage after τ = 3, the plan maximises one more quarter of carry. Only stage 0 is ever
implemented.

### 6.3 Why rolling-horizon LP and not a full multistage stochastic programme

- **Tree size.** A scenario tree with 11 branches per quarter has 11⁴ ≈ 14,600 nodes over 4
  quarters, with non-anticipativity constraints. Our F1 and F2 have no forecasting skill to
  justify branching beyond one quarter.
- **Robustness.** Applying the robust constraints (all s) at every stage keeps the plan
  feasible for every scenario, at a small LP size: 4 × 35 variables.
- **Practice.** A rolling plan re-solved every quarter is how bank ALM plans are run (a
  quarterly ALCO cycle with a multi-quarter projection). The literature's multistage ALM
  models (e.g. Kusy–Ziemba 1986, Consigli–Dempster 1998) are the natural extension, listed in
  §9.

---

## 7. Bond dedication and immunization as benchmarks

Both are classical ALM techniques. Each is added to the same LP as one extra constraint, so it
faces the same regulatory, survival and capital constraints as the main strategy.

- **Dedication (DED), cash-flow matching for liquidity.** The stressed 90-day demand is
  pre-funded with cash that is in hand or matures inside the horizon. No bond sale or new
  borrowing is then needed in the stress:

  ```
  reserves + unencumbered bills ≥ max_s D(s) + C_min
  ```

- **Immunization (IMM), duration matching for value.** The modelled book's net dollar
  duration is set to zero, so its value is immune to a parallel shift (Redington, first
  order):

  ```
  Σ_i dur_i x_i − dur_5y × h − 0.25 × b = 0
  ```

| Window | Strategy | Cum P&L | NII | Market-value change | Vol | Worst quarter | Net duration | LCR avg | Cash + bills | Execution cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 2015–22 | USB (M0) | −2.00 | 18.03 | −20.03 | 2.70 | −10.12 | 3.94 | 1.38 | 27.6 | 0 |
| 2015–22 | Model | 4.51 | 17.01 | −12.50 | 1.79 | −5.93 | 2.93 | 1.37 | 28.3 | $119mn |
| 2015–22 | DED | 4.50 | 16.58 | −12.08 | 1.76 | −5.93 | 2.18 | 1.69 | 54.8 | 0 |
| 2015–22 | IMM | **5.93** | 5.97 | −0.04 | **0.17** | −0.04 | 0.04 | 1.69 | 121.2 | 0 |
| 2022–25 | USB (M0) | 21.34 | 19.43 | 1.91 | 1.80 | −1.58 | 2.77 | 1.25 | 60.1 | 0 |
| 2022–25 | Model | **22.60** | 21.82 | 0.78 | 1.36 | −0.17 | 2.20 | 1.12 | 40.3 | $24mn |
| 2022–25 | DED | 22.48 | 21.67 | 0.81 | 1.36 | −0.16 | 1.84 | 1.30 | 60.2 | $1mn |
| 2022–25 | IMM | 17.91 | 17.93 | −0.02 | 0.34 | +0.72 | 0.00 | 1.22 | 116.2 | 0 |
| 2025–26 | USB (M0) | −0.15 | 4.32 | −4.46 | 1.08 | −1.27 | 3.11 | 1.10 | 53.3 | 0 |
| 2025–26 | Model | 2.65 | 4.70 | −2.05 | 0.64 | +0.51 | 2.67 | 1.00 | 22.8 | $0.1mn |
| 2025–26 | DED | 2.62 | 4.65 | −2.03 | 0.63 | +0.50 | 2.18 | 1.25 | 62.9 | 0 |
| 2025–26 | IMM | 3.39 | 3.42 | −0.03 | 0.06 | +1.07 | 0.00 | 1.09 | 124.9 | 0 |

**What the benchmarks show.**

- **Dedication costs almost nothing.** It costs $0.01–0.12bn of P&L per window. It raises the
  LCR by 0.18–0.32 and removes the need for intra-quarter execution ($119mn → $0 in
  2015–2022).
  - It separates layer A from layer C cleanly: the stress is paid from dedicated cash, never
    from bond sales.
  - It is the natural answer to "normal liquidity mixed with tail defence", and a candidate
    main configuration.
  - Its cost is that it borrows more ($20–34bn) to keep MBS carry while holding the cash.
- **Immunization removes rate risk and gives up carry.** Volatility falls by 75–90% and ΔEVE is
  about 0.
  - It wins in 2015–2022 (+1.4bn vs the model), when the 5y yield rose about 2.5pp and ended in the 2022 shock.
  - It loses $4.7bn (21%) in 2022–2025 and wins again in the short 2026 window.
  - It is a **zero risk-appetite** benchmark. The model's CET1-hit cap equals USB's own risk
    appetite. The gap between IMM and the model is the price and reward of carrying the
    bank's chosen amount of duration.
- **Immunizing the securities book alone is not immunizing the bank.**
  - Non-maturity deposits have a positive effective duration because they reprice slowly.
  - A bank with zero-duration assets is therefore asset-sensitive: its full-balance-sheet EVE
    *rises* with rates, and its NII falls sharply when rates fall.
  - Proper immunization would set asset duration equal to the deposits' effective duration,
    which needs a deposit-beta model that this project does not estimate (see §9).

**Why the LP, rather than either classical method, is the main design.** Dedication and
immunization are each a **single constraint** that the LP can switch on:

- dedication fixes the composition of the liquidity buffer;
- immunization fixes the duration.

The LP chooses inside the space both leave open. It meets LCR, survival, collateral and
capital together, prices the trade-offs (shadow prices) and adapts each quarter. The classical
methods set the reference points that place the main strategy between "no rate risk" (IMM)
and USB's actual book (M0).

---

## 8. Why these models, and not others

**Selection criteria**, applied to every module, roughly in this order:

1. **Fit for the decision.** Does it produce what C2 needs: quantiles, scenarios, linear
   constraints?
2. **Data size.** About 64 USB quarters, 192 F1 months, 13k peer bank-quarters.
3. **Out-of-sample evidence.** Diebold–Mariano tests and pinball loss on a frozen holdout.
4. **Interpretability and auditability.** Bank model-risk guidance (SR 11-7) requires that a
   model be explainable, validated and benchmarked.
5. **Consistency with regulation.** Rule weights, IRRBB shocks, the CET1 definition.
6. **Tractability.** Solve time, global optimum, duals.

### F1: Nelson–Siegel factors + VAR (with XGBoost, RW, forward and ACM as comparators)

| Alternative | Why not the main choice |
|---|---|
| Forecast each maturity separately (AR, ML per tenor) | 11 correlated series. The curve is not guaranteed to stay smooth or arbitrage-sensible. NS gives 3 interpretable factors (level, slope, curvature) and keeps VAR and XGBoost comparable (Diebold–Li 2006) |
| Affine term-structure model (ACM) | Used as the TPF benchmark. Heavier to estimate, and its forecasting edge over forwards is not established in our sample |
| Pure ML (XGBoost, LSTM) | Tested. XGB is significantly *worse* than the random walk (DM t = 3.93 in 2026). Too little data for deep models |
| Market forward curve only | The bank's own baseline and the best centre forecast (dev RMSE 41.6bp). We keep it as a benchmark. The **real-time shrinkage** (λ_L = 0) sends F1's level forecast to no-change, a defensive design choice of the same kind |

The point of F1 is therefore **not** a better centre forecast. It is a **scenario generator**
with error bands from real-time forecast errors, which feed the survival constraint and the
F2 rate link.

### F2: global quantile XGBoost on a peer panel + USB correction

| Alternative | Why not |
|---|---|
| USB-only time series | About 60 observations and no crisis outflows. The 5% tail cannot be estimated (USB's own history quantile is breached 11.4% of the time) |
| Mean regression + normal errors | Deposit growth is skewed with fat tails; the normal 5% quantile is not credible. Quantile regression targets the tail directly |
| Linear quantile regression (B / GL) | Kept as comparator. XGB wins on pinball loss in the dev sample, and the rate × deposit-mix interaction is nonlinear |
| Regulatory run-off rates only | They are in the system (layer B), but they are fixed and do not respond to rates. F2 makes the stress rate-conditional (F1→F2) |
| Survival / hazard models of bank runs | Need run events; too few for USB-sized banks |

### C1: explicit stock-flow ledger

Alternatives were a static balance-sheet snapshot, or a simulation without accounting closure.
The ledger was chosen because the professor's original cash equation C_{t+1} = C_t + S_t −
D_t omits several flows:

- coupons;
- price changes vs cash;
- tax;
- AOCI vs realised gains.

A ledger that closes A = L + E to 1e-6 every quarter, and reproduces USB's actual equity path
(unit test), is what makes M0 and every strategy comparable.

### C2: linear programme, lexicographic, solved with HiGHS

| Alternative | Why not the main choice |
|---|---|
| Mean-variance / quadratic programme | Needs a covariance of bucket returns that is unstable across rate regimes. Regulatory constraints are linear anyway |
| Chance-constrained or CVaR programme | A natural extension (CVaR is linear in scenarios). With 11 scenarios a CVaR at 5% is not estimable. The robust "for all s" constraint is more conservative and transparent |
| Dynamic programming / RL | State space too large (5 buckets × collateral × swaps); no guarantee of constraint satisfaction; hard to audit |
| Multistage stochastic programme | See §6.3. C2-MP is the tractable multi-period version |
| Bond dedication / immunization alone | Each is one constraint, now available inside the LP (§7). Alone they ignore LCR, collateral and capital |

**Why an LP.**

- It finds the **global optimum** in milliseconds.
- Every constraint is **hard** in the mathematical sense, enforced by the lexicographic phases.
- Its **dual prices** say which constraint costs how much: the v5 attribution shows the LCR
  is binding and the survival constraint is not, at USB's collateral levels.

Bank treasuries and the original paper use LPs for the same reasons.

---

## 9. Caveats and extensions

- **Modelled book only.**
  - ΔEVE, ΔNII and the immunization constraint cover the securities book, swaps and
    borrowing.
  - Deposits enter only through the exogenous NF and through F2. No deposit-beta or
    deposit-duration model is estimated.
  - A full-balance-sheet EVE and NII would need one. This is the most important extension.
- **NSFR and leverage are proxies.** The weights are simplified, and CET1 stands in for Tier 1.
- **The post-stress capital floor never binds.** It is a guarantee, not a driver of results.
- **The C2-MP expected path is flat beyond one quarter.** With a skilful multi-quarter rate or
  deposit forecast, the value of planning could be larger.
- **Benchmark windows.** The 2015–2022 window was pre-registered in v4 for the main strategy
  only. DED, IMM and C2-MP are evaluated after the fact, and their results there are
  descriptive.

## 10. Reproduction

```
python src/backtest.py dev            # all strategies incl. VAR-XGB-MP, DED, IMM
python src/backtest.py oos
python src/backtest.py holdout
python src/forward_test.py            # 2026Q3 forward decision (earlier rows unchanged)
python src/backtest.py oos mp_horizon=1       # C2-MP consistency check (= single period)
python src/backtest.py dev mp_horizon=8
python src/backtest.py dev max_trade=0.1
python src/backtest.py oos max_trade=0.1
python src/v6_experiments.py          # v6 tables
python tests/test_alm.py              # 16 checks
```

Code:

- `src/alm_mp.py`: C2-MP.
- `src/alm.py`: the `dedicate` and `immunize` options.
- `src/backtest.py`: the new strategies and the post-stress CET1 log.
- `src/v6_experiments.py`: the risk measures and the tables.
