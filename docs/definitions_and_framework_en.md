# Framework, definitions and time structure (v7)

> The consolidated write-up, with full equations and the v8 analyses (ML decision value, 2026
> energy shock, dedication vs immunization), is [final_report_en.md](final_report_en.md).

Date: 2026-12-11, LCR rule update 2026-12-12, liquidity fixes (PR #3) 2026-12-13 · Framework unchanged: **F1 → F2 → C1 → C2**, objective unchanged:
**maximise expected return**

This note answers the professor's review. It keeps the original design and makes four things
explicit:

1. **Which resource covers which risk.** Cash covers cash needs; capital covers losses.
2. **Three constraint layers.** The risk constraints are split into Cash Flow, Regulatory
   Liquidity and Capital Defence.
3. **Three time dimensions.**
   - quarterly optimisation of a **4-quarter plan** (multi-period C2; only the first quarter
     is implemented);
   - payment nodes inside the quarter, borrowed from the time structure of bond dedication;
   - the 30-day LCR horizon.
4. **Precise definitions.** Every quantity is defined, with its time index and data frequency.

**LCR rule update (2026-12-12).** The LCR now follows two HQLA rules it had left out
(12 CFR 249.20–21):

- **Level 2 cap.** Level 2 assets count for at most 40% of HQLA, i.e. at most 2/3 of Level 1.
- **Ginnie Mae MBS are Level 1.** They carry the full faith and credit of the U.S., so they
  count at 100%. Only Fannie Mae and Freddie Mac MBS are Level 2A at 85%. The Ginnie Mae share
  is USB's own, each quarter, from the Call Report (FDIC fields SCGNM / SCGTY: 17–45% of agency
  pass-throughs, 2015–2026).

HQLA outside the pool (mainly HTM securities) is split into Level 1 and Level 2 so that USB's
disclosed Level 2 total is matched. With these rules, USB's own book has a Level 2 share of 43%
in 2022Q4 against a disclosed 42%, and 20% in 2025Q2 against a disclosed 13%. Every backtest
and table was rerun, so all results below include the new rule. Results before this date
(v1–v5 reports) used the old LCR and are kept as historical records.

Code changes:

- `src/alm.py`: payment nodes, the dedication and immunization options, and the LCR Level 2
  cap with the Ginnie Mae split (two linear LCR rows, below).
- `src/alm_mp.py`: multi-period C2 (C2-MP), the v7 main optimiser.
- `src/backtest.py`: the new strategies and logs.
- `src/v6_experiments.py`: tables.

There are 20 unit tests, plus 10 timeline and leakage tests (`tests/test_timeline.py`).

**Period names (2026-12-13).** All periods are decision quarters, defined once in
`src/periods.py` and explained in [timeline_en.md](timeline_en.md):

| Label used here | Code key | Decision quarters |
|---|---|---|
| Test A (back-test) | `oos` | 2015Q1–2022Q2 |
| Validation | `dev` | 2022Q3–2025Q3 |
| Test B (holdout) | `holdout` | 2025Q4–2026Q2 |
| Forward test | `forward` | 2026Q3 |

Tables below write the windows as years (2015–22, 2022–25, 2025–26) in the same order.

---

## 1. The optimisation problem in one view

**v7 main configuration: VAR-XGB-MP-CF.** This is a multi-period C2 with all three layers.

At the end of each quarter t, C2 plans the next **H = 4 quarters**, stages τ = 0..3, i.e.
quarters t..t+3. For every stage it chooses:

- holdings x_τ: reserves, T-bills, 2y, 5y, agency MBS;
- pledged securities e_τ;
- secured borrowing b_τ;
- a committed, pre-arranged secured line k_τ;
- pay-fixed swaps h_τ.

```
max   Σ_{τ=0}^{3} expected return_τ
      return_τ = interest + expected price change + swap result − funding cost − line fee − trading cost

s.t.  for every stage τ:
      Balance sheet:  Σ x_τ = net funding + b_τ + E_τ                 (A = L + E, C1 ledger)
      Dynamics:       x_{τ+1} = (1 + expected return) x_τ + buys − sells
                      E_{τ+1} = E_τ + (1 − tax) return_τ             (equity rolls forward)

  ①  CASH FLOW        for every stress scenario s and payment node n ∈ {day 1, 7, 30, 90}:
                      cash obtainable by day n  −  stressed outflow due by day n  ≥  C_min
  ②  REGULATORY       LCR_t = HQLA_t / 30-day net cash outflows_t ≥ 100%,
      LIQUIDITY       HQLA = L1 + min(L2, 2/3 L1)       (Level 2 at most 40% of HQLA)
                      as two linear rows:  L1 + L2 ≥ NCO  and  (5/3) L1 ≥ NCO
                      L1 = reserves + Treasuries + Ginnie Mae MBS; L2 = 85% × Fannie/Freddie MBS
  ③  CAPITAL DEFENCE  after-tax loss of the book (net of swaps) under each of the six BCBS rate
                      shocks ≤ USB's own risk appetite (share of RWA); swaps only against
                      designated 5y notes / MBS
                      post-stress CET1 ≥ 4.5% of RWA under each shock (regulatory minimum)
      Operational:    collateral (b + k ≤ lendable collateral), encumbrance, turnover
```

Only the stage-0 decision is implemented. At t+1 the plan is discarded and the 4-quarter
problem is solved again with new data: a **rolling-horizon (model-predictive-control)**
scheme.

**Expected path.**

- Stage 0 uses F1's shrunk 3-month forecast.
- Later stages assume no further expected change, because F1 has no skill beyond one quarter.
- Every stage faces the full F2 stress D(s) and all three layers. A plan is therefore
  feasible only if every quarter of it is safe.

The three layers are hard in the mathematical sense. The LP is solved in lexicographic phases,
and any shortfall is reported, never hidden:

| Status | Meaning |
|---|---|
| `ok` | all constraints met |
| `limit_exceeded` | an internal limit was exceeded |
| `HARD_BREACH` | a regulatory, cash-flow or capital shortfall remains |

## 2. Which resource covers which risk

| Risk | Random variable | Tail | Measured by | Covered by | Layer |
|---|---|---|---|---|---|
| Deposit run / funding outflow | deposit growth g_{t+1} | **left** tail (outflow) | F2 conditional 5% quantile → stressed outflow D(s) | **Liquidity buffer**: reserves, T-bills, Treasuries, committed line k, secured borrowing against collateral, MBS (slow) | ① Cash Flow |
| Regulatory 30-day stress | prescribed outflow rates | prescribed | LCR (12 CFR 249) | **HQLA stock** (Level 1 incl. Ginnie Mae MBS; Fannie/Freddie MBS as Level 2A at 85%, capped at 40% of HQLA) | ② Regulatory |
| Interest-rate / market loss | change in value of the book | **right** tail of losses | worst loss under six IRRBB shocks (+54bp MBS spread shock) | **Capital** (CET1) and **hedges** (pay-fixed swaps) | ③ Capital Defence |
| Losses from forced sales in a run | realised loss on bonds sold | — | realised AOCI in the execution module (C1) | Layer ① avoids it, since the sale order is bills first and MBS last; whatever remains hits **capital** | ① → ③ |

### 2.1 What F2 forecasts, and what it does not

F2 forecasts Q_{0.05}(deposit growth_{t+1} | rate scenario s). It does **not** forecast
Q_{0.95}(financial loss), the traditional capital VaR.

| | F2 (our model) | Capital VaR |
|---|---|---|
| Random variable | deposit growth | economic loss |
| Tail | left | right |
| Measures | how much cash may flow out | how much value may be lost |
| Defended by | cash and funding sources | equity / capital |

The F2 quantile is a **stress quantile of liquidity demand**. It enters layer ①, and only
layer ①.

Like any quantile, it says nothing about the size of a breach. On the peer panel (12,950
bank-quarters, 2010–2025):

| Statistic | Value |
|---|---|
| Breach rate | 3.6% |
| Average overshoot when breached | 6.0 pp of deposits |
| Median overshoot | 2.5 pp |

Source: `results/v6_tail_beyond_q05.csv`. That is why layer ① adds C_min (1% of deposits), and
why layer ② holds HQLA against the regulatory 30-day run-off, 18.5% of deposits on average.

A note on names: "VAR" in F1 is a vector autoregression, not Value-at-Risk.

### 2.2 Why equity cannot cover a liquidity shortfall

Equity is a **source of funds** on the liability side. It is not cash. A bank short of $20bn
of cash cannot pay with $50bn of equity. It raises cash only by:

- selling assets;
- borrowing against collateral;
- issuing shares and receiving the proceeds.

So:

> **Liquidity buffer covers cash needs. Capital buffer absorbs financial losses.**
> The two are not interchangeable.

In the model, equity appears only in the balance-sheet identity and in layer ③. The cash
available in layer ① is a sum of *assets*, valued in the stress scenario:

```
cash by day n (s) =  Σ_i  1[days-to-cash_i ≤ n] (x_i − e_i)(1 − price loss_i(s) − fire-sale haircut_i)
                   + k                                       committed line, same day
                   − margin calls on pledged securities(s) − swap variation margin(s)
```

This is also why the F2 outflow is **not** an economic-capital requirement. The two layers
interact in one direction only: if the liquidity buffer fails and bonds must be sold at a
loss, that loss hits capital. Layer ① keeps this from happening.

## 3. Time structure

The calendar (evaluation periods, information set at each decision, missing data) is in
[timeline_en.md](timeline_en.md). This section covers the time structure inside a decision.

### 3.1 Three time dimensions

| Dimension | Design | Where |
|---|---|---|
| **Optimisation frequency** | Every quarter, with a 4-quarter planning horizon (rolling multi-period LP) | C2-MP |
| **Cash-flow monitoring** | Payment nodes day 1, 7, 30, 90 inside the quarter (ex ante, in C2). Ex post, an intra-quarter cash trough with outflows before inflows, covered by the funding ladder | C2 layer ①; C1 execution module |
| **Regulatory liquidity horizon** | 30-day LCR, checked at every decision date | C2 layer ② |

Quarterly allocation and continuous cash management do not conflict. The asset mix is set
each quarter; cash timing inside the quarter is constrained ex ante and managed ex post.

### 3.2 Payment nodes: the bond-dedication time structure

Bond dedication matches each liability payment date with assets that deliver cash by that
date. We use the same time structure for the stressed outflow, without changing the
objective.

| Source of cash | Days to cash | Counts from node |
|---|---|---|
| Reserves at the Fed | 0 | day 1 |
| Committed secured line k (pre-arranged, fee 10bp a year) | 0 | day 1 |
| T-bills, 2y and 5y Treasuries (sale or repo) | 1 | day 1 |
| Agency MBS (TBA settlement) | ~30 | day 30 |

| Node | Cumulative share of the stressed outflow D(s) due | Reason |
|---|---|---|
| day 1 | 20% | Runs are front-loaded (authors' assumption) |
| day 7 | 40% | |
| day 30 | 70% | Same horizon as the LCR |
| day 90 | 100% | End of the quarter: the original 90-day survival constraint |

**Stressed outflow, term by term:**

```
D_{t+1}(s) = Dep_t × max(0, −Q^{F2}_{0.05}(s)) + Dep_t × non-deposit outflow rate_{t−1}
```

- **Deposit part.** The rate-conditional F2 quantile. It rises in the same rate scenarios that
  cut bond values.
- **Non-deposit part.** USB's disclosed stressed outflows for derivatives and collateral,
  committed facilities, other contingent items and maturing unsecured debt. LCR rows 12 and
  15–18; 7.1% of deposits on average.
- **No double count.** The LCR's own deposit run-off rows are left out here.
- **Example, 2025Q3.** Deposits $537.7bn; worst F2 quantile −2.76%, so the deposit part is
  $14.8bn. The non-deposit part is about $38bn. The largest D(s) is $52.8bn.

**What the nodes revealed.** Without nodes the model can pass the 90-day test in total but
not in time, because most of its liquidity sits in MBS, which takes about a month to turn
into cash. Worst node margins on a common yardstick, in $bn, net of C_min:

| Strategy | Window | day 1 | day 7 | day 30 | day 90 |
|---|---|---|---|---|---|
| USB actual (M0) | 2015–22 | 5.4 | −1.1 | 25.7 | 15.9 |
| Model without nodes (VAR-XGB) | 2015–22 | −2.4 | **−10.3** | 27.1 | 17.6 |
| **Model with nodes (VAR-XGB-CF)** | 2015–22 | 6.4 | −0.4 | 25.5 | 14.4 |
| USB actual (M0) | 2022–25 | 39.3 | 29.0 | 50.1 | 34.6 |
| Model without nodes | 2022–25 | 14.2 | 4.2 | 53.9 | 38.5 |
| **Model with nodes** | 2022–25 | 14.2 | 4.2 | 53.9 | 38.5 |

Since the LCR update, the Level 2 cap forces enough Level 1 assets after 2022 that the nodes no
longer bind there: with or without nodes the model holds the same book. Before the update, the
model without nodes had a day-7 margin of −27.4 in 2022–25. In 2015–22 the nodes still bind.
The reserve floor (PR #3) also shrinks the gap without nodes (day 7: −21.8 before the floor, −10.3 after).

The common yardstick is the six IRRBB shocks plus USB's worst historical quarterly outflow
(4.08%) plus non-deposit outflows. The LP itself is constrained against F2's demand, which is
slightly smaller. The small negative day-7 numbers for the model with nodes measure the gap
between the two demands. They are not breaches of the LP constraint, which holds in every
quarter.

**How the model closes the gap.** It does not sell its MBS. Since the liquidity fix (PR #3,
`docs/liquidity_fixes_en.md`) the committed line counts as cash only from day 30, and reserves
must stay at or above 3.6% of deposits, so the day-1 and day-7 nodes are met with reserves and
Treasuries. (Before the fix, the model pre-arranged a committed line of $3.8bn on average in
2015–22 and counted it from day 1.)

**Cost of the cash-flow layer:**

| Window | Cum P&L without nodes | Cum P&L with nodes | Cost |
|---|---|---|---|
| 2022–25 | 22.53 | 22.53 | 0 |
| 2025–26 | 2.69 | 2.68 | $11mn |
| 2015–22 | 4.37 | 4.28 | $0.09bn |

Volatility, worst quarter and the CET1 hit are unchanged. The cash-flow layer is therefore
part of the v7 main configuration (VAR-XGB-MP-CF, §6.3), whose node margins are almost the
same (2022–25: 14.2 / 4.2 / 52.9 / 37.3). VAR-XGB stays as the v4/v5 reference.

### 3.3 Data frequency: one rule

All modules exchange data at **quarter-end**. Each series is converted by one rule:

- **stocks** (yields, balances, deposits) at end of period;
- **activity and conditions** (fed funds average, VIX, oil) as period averages;
- **flows** as differences of end-of-period stocks, or year-to-date income turned into
  quarterly flows.

Publication lags are applied first.

| Source | Native | Converted to | Used in | Lag |
|---|---|---|---|---|
| Treasury yields, fed funds (daily), IORB | daily | month-end (F1); quarter-end (C1/C2, F2 rate keys) | F1, F2, C2 | — |
| 30y mortgage rate | weekly | quarter-end | C2 (MBS yield) | — |
| CPI, unemployment, VIX, oil, fed funds (monthly) | monthly / daily | monthly (F1), quarterly mean (F2) | features | CPI, unemployment: 1 month |
| Call Reports (USB + 318 banks) | quarterly | as reported; YTD income → quarterly | F2, C1 | peers: train on targets ≤ t−1 |
| USB LCR disclosure | quarterly averages of daily values | rates per $ of deposits (total HQLA, Level 2 HQLA, outflows) | layer ①, ② | 1 quarter |
| Ginnie Mae share of agency MBS | quarterly (Call Report) | as reported | layer ② | — |

**Why F1 is monthly.** Monthly origins triple the number of forecast evaluations: 192 months vs
64 quarters, 2010–2025. Only the origin in the last month of quarter t with a 3-month horizon
enters C2, so its target is exactly quarter-end t+1.

**Why the LCR disclosure is used as rates.** The disclosure covers the holding company and is
a quarterly average. The Call Report covers the bank and is quarter-end. Rates per $ of
deposits avoid mixing entities and timings.

**Decision timeline.**

- End of quarter t:
  - F1 is run with origin month = the last month of t and horizon h = 3;
  - F2 is run for target t+1, using peer data up to t−1 and the LCR disclosure for t−1;
  - C2 decides.
- During t+1: the C1 execution module covers any cash trough.
- End of t+1: the quarter is realised (P&L, AOCI, equity, CET1) and C2 is re-solved.

## 4. Glossary

| Symbol | Definition (t = quarter, $bn) |
|---|---|
| Dep_t | USBNA deposits, end of quarter (Call Report) |
| Q^{F2}_{0.05}(s) | F2 5% conditional quantile of g_{t+1} = 100 (Dep_{t+1}/Dep_t − 1), given scenario s's change in the 3m and 10y yields |
| s | Stress scenario. 5 from F1 (centre, level ± 5/95% error, slope ± 5/95% error) and 6 BCBS IRRBB shocks |
| x_{t,i}, e_{t,i} | Holdings and pledged amounts by bucket (reserves, bills, 2y, 5y, MBS) |
| b_t, k_t, h_t | Secured borrowing; committed undrawn secured line; pay-fixed 5y swap notional |
| NF_t | Net funding = deposits + other liabilities − HTM − loans − other assets (exogenous) |
| E_t | Book equity: E_{t+1} = E_t + (1 − tax) P&L_{t+1} + other changes (taken from USB's actual path) |
| CET1_t, RWA_t | Regulatory CET1 (AOCI excluded: USB is Category III and opted out) and RWA. GSE MBS risk weight 20% |
| HQLA_t, NCO_t | LCR numerator (rule weights, Level 2 capped at 40%) and 30-day net outflows (USB's disclosed rate × deposits, incl. its 85% reduced-LCR factor) |
| L1_t, L2_t | Level 1 HQLA (reserves, Treasuries, Ginnie Mae MBS); Level 2A HQLA (85% of Fannie/Freddie MBS) |
| D_{t+1}(s) | Stressed outflow over the next quarter (§3.2) |
| C_min | Cash floor at every node, 1% of deposits |

## 5. Liquidity process, step by step

| Step | When | Action | Module |
|---|---|---|---|
| 1 | end of t | Information set: market data at t, balance sheet at t, LCR disclosure t−1, peer data ≤ t−1 | data |
| 2 | end of t | Rate scenarios: NS factors, VAR centre shrunk to no-change, error fan | F1 |
| 3 | end of t | Stressed outflow D(s) for each rate scenario | F2 |
| 4 | end of t | Choose the balance sheet subject to layers ① ② ③ | C2 |
| 5 | during t+1 | Cash monitoring. If the trough falls below the floor: draw line k → sell bills → secured borrowing → sell 2y/5y → sell MBS last; any unresolved gap is reported | C1 execution |
| 6 | end of t+1 | Realise the quarter: coupons, price changes (AOCI), swap margin, funding, tax; equity and CET1; stock-flow identity checked to 1e-6 | C1 ledger |
| 7 | every t | Log status, binding constraints and shadow prices; breaches are never netted | logs |

Step 5 links liquidity to capital. A forced sale turns an unrealised loss (AOCI) into a
realised one, which reduces CET1. Layer ① is designed so that step 5 draws on cash and the
committed line first.

## 6. Ideas taken from the professor's comments

### 6.1 Bond dedication

**Adopted as a time structure (layer ①, §3.2).** A strict dedication benchmark (DED) was also
run. It requires reserves + bills ≥ the full stressed outflow, so the stress is paid entirely
from cash in hand. Result:

- Pays the stress from cash: margins at every node are positive.
- No intra-quarter execution is needed: $0 vs $67–97mn for the model in 2015–2022.
- Costs little in 2022–26: $0.04–0.09bn of P&L per window. In 2015–22 it earns $0.28bn more
  than VAR-XGB (4.50 vs 4.22).
- Needs $12–28bn more secured borrowing to keep MBS carry.

It remains a conservative alternative configuration.

### 6.2 Immunization

Immunization sets the duration of assets equal to that of liabilities, so that value does not
move with rates. Our pay-fixed swaps apply the same idea partially: they cut the duration of
designated MBS and 5y notes inside layer ③.

A full-immunization benchmark (IMM, net duration of the book = 0) shows the trade-off:

| Window | Model (VAR-XGB-MP-CF) | IMM |
|---|---|---|
| 2015–22, rates up | 3.83 | **5.93** |
| 2022–25 | **22.56** | 17.91 |

IMM's volatility is 75–90% lower. It is a zero-risk-appetite reference point.

**Not adopted as the main design**, for two reasons:

- It ignores carry. The bank's actual risk appetite is a positive duration.
- Immunizing the securities book alone does not immunize the bank. Non-maturity deposits have
  positive effective duration, so a bank with zero-duration assets is exposed when rates
  fall. Proper immunization needs a deposit-duration model, which is out of scope.

### 6.3 Multi-period optimisation: the main optimiser

The professor accepts a rolling single-period model. We went one step further and made the
4-quarter rolling-horizon LP (C2-MP, `src/alm_mp.py`, formulated in §1) the main optimiser.
The single-period LP stays as a special case (H = 1) and as the v4/v5 reference.

**Why multi-period:**

1. **Every decision is tested against the next four quarters.** Equity, the balance sheet,
   LCR, the cash-flow nodes and capital must hold along the whole path, not only at the
   next quarter-end.
2. **The post-stress CET1 floor applies along the path.** A capital-adequacy guarantee is
   checked on the projected equity.
3. **The output is a forward plan.** The treasury gets the form an ALCO uses: the
   recommended action now plus its 4-quarter projection.

**Results by window** (`results/v6_mp_summary.csv`, `v6_benchmarks.csv`):

| Window | Single-period + nodes (VAR-XGB-CF) | **Multi-period + nodes (VAR-XGB-MP-CF)** | USB (M0) |
|---|---|---|---|
| 2015–22: cum P&L / vol / worst quarter | 4.28 / 1.78 / −5.93 | **3.83 / 1.83 / −6.09** | −2.00 / 2.70 / −10.12 |
| 2022–25: cum P&L / vol / worst quarter | 22.53 / 1.36 / −0.18 | **22.56 / 1.36 / −0.19** | 21.34 / 1.80 / −1.58 |
| 2025–26: cum P&L / vol / worst quarter | 2.68 / 0.63 / +0.52 | **2.65 / 0.64 / +0.51** | −0.15 / 1.08 / −1.27 |
| Hard breaches (any window) | 0 | **0** | — |

**Checks:**

- With H = 1, C2-MP reproduces the single-period results exactly (4.284 = 4.284).
- H = 8 gives almost the same result as H = 4 (2022–25: 22.49 vs 22.56).
- The post-stress CET1 floor never binds. The lowest post-stress CET1 is 7.73%, against
  6.57% for USB.

**What planning is worth.** The value of planning is the gain in planned 4-quarter P&L over
fixing the first quarter at the single-period decision. It averages **$0.1–5.3mn per
quarter**, under 0.2% of planned P&L.

- Realised results differ from the single-period model only within noise. The LP is nearly
  indifferent between 2y notes, 5y notes, reserves and swaps once the binding LCR and CET1
  constraints are met.
- The value is small because the expected rate path is flat beyond one quarter and every
  binding constraint is stage-wise.

So moving to multi-period **does not buy return**. It buys the path-wise safety checks and
the forward plan above, at no material cost.

**Forward plan behind the recorded 2026Q3 decision** (`results/v6_mp_plan_forward.csv`, $bn):

| Stage | Quarter | Planned P&L | Equity | Reserves | MBS | Swaps | Borrowing |
|---|---|---|---|---|---|---|---|
| 0 (implemented) | 2026Q3 | 1.44 | 67.8 | 27.7 | 57.1 | 8.5 | 7.1 |
| 1 | 2026Q4 | 1.63 | 69.0 | 19.5 | 54.9 | 0.0 | 6.0 |
| 2 | 2027Q1 | 1.66 | 70.3 | 19.5 | 48.6 | 0.0 | 26.4 |
| 3 | 2027Q2 | 1.69 | 71.6 | 19.5 | 41.0 | 0.0 | 51.3 |

Later stages show the usual end-of-horizon effect: with no stage after τ = 3, the plan
reaches for one more quarter of carry. This is why only stage 0 is implemented and the plan
is re-solved every quarter.

**Why rolling-horizon and not a full multistage stochastic programme.**

- A tree with 11 scenarios per quarter has about 14,600 nodes over four quarters, plus
  non-anticipativity constraints. F1 and F2 have no skill to justify branching beyond one
  quarter.
- Applying the robust "for all s" constraints at every stage keeps the LP small and
  auditable.

## 7. Why these models

**Criteria:**

- produces what C2 needs (quantiles, scenarios, linear constraints);
- fits the data size;
- has out-of-sample evidence;
- is interpretable and auditable (SR 11-7);
- is consistent with regulatory definitions;
- is tractable.

| Module | Chosen | Main alternatives | Reason |
|---|---|---|---|
| F1 | Nelson–Siegel factors + VAR, shrunk to no-change in real time; RW, forward, ACM, XGBoost as comparators | per-maturity models, affine models, pure ML | 3 interpretable factors keep the curve smooth (Diebold–Li). XGBoost is significantly worse than RW in 2026. The forward curve is the best centre forecast, so F1 is used as a **scenario generator**, not a bet on rates |
| F2 | Global quantile XGBoost on 318 peer banks + USB correction, conditional on rate moves | USB-only series, mean regression with normal errors, regulatory run-off rates only | USB alone has about 60 quarters and no run: its own 5% quantile is breached 11.4% of the time vs 2.3% for F2. Quantile regression targets the tail directly. Making it rate-conditional links F1 to F2 |
| C1 | Explicit stock-flow ledger | static snapshot | Closes A = L + E every quarter, separates cash from price changes and AOCI from realised gains, and reproduces USB's equity path exactly |
| C2 | LP, maximise return over a 4-quarter rolling horizon, three hard layers, HiGHS | mean-variance, CVaR, dynamic programming / RL, multistage stochastic programme, pure dedication or immunization | Linear regulatory constraints, a global optimum, and **shadow prices** that show which layer binds and what it costs. Dedication and immunization are each one constraint, available inside the LP |

## 8. Appendix: the layers and industry-standard measures

The layers are designed around *resources*. Standard measures are reported to show where the
strategy stands; they are not additional objectives.

| Our layer / measure | Industry standard | Relationship |
|---|---|---|
| ① Cash flow, payment nodes and 90-day survival | Regulation YY internal liquidity stress tests (several horizons incl. 30 and 90 days) | custom, same purpose |
| ② LCR | 12 CFR 249 LCR ≥ 100% | proxy: rule weights incl. the Level 2 cap and Ginnie Mae as Level 1; outflow rates from USB's disclosure |
| ③ CET1 hit under six shocks | BCBS IRRBB ΔEVE (outlier test 15% of Tier 1) | partial: securities + swaps only, after tax, / RWA |
| C2-MP post-stress CET1 ≥ 4.5% | stress capital buffer framework, post-stress minimum 4.5% | custom stress, standard threshold |
| reported: NSFR proxy, ΔNII ±200bp, leverage | 12 CFR 249 NSFR; IRRBB ΔNII; 12 CFR 217 leverage | proxies (`results/v6_risk_measures.csv`) |

USB vs the v7 model:

| Window | Strategy | LCR avg / min | Worst ΔEVE, % CET1 | Min CET1 | Min post-stress CET1 | Min 90-day margin, % deposits |
|---|---|---|---|---|---|---|
| 2015–22 | USB (M0) | 1.33 / 1.05 | 40.6 | 9.88% | 6.57% | 5.2 |
| 2015–22 | VAR-XGB-MP-CF | 1.26 / 1.00 | 20.8 | 9.85% | 7.73% | 7.4 |
| 2022–25 | USB (M0) | 1.25 / 1.10 | 16.6 | 10.18% | 8.49% | 7.1 |
| 2022–25 | VAR-XGB-MP-CF | 1.05 / 1.00 | 13.8 | 10.10% | 8.54% | 7.4 |

## 9. Caveats

- **Payment-node assumptions.** The outflow profile (20/40/70/100%) and the days-to-cash are
  assumptions. Daily cash flows are not observed: the data are quarterly.
- **Modelled book only.** ΔEVE and immunization cover securities and swaps. There is no
  deposit-duration model.
- **After-the-fact results.** DED, IMM, VAR-XGB-CF and the v7 main VAR-XGB-MP-CF were
  evaluated after the pre-registered 2015–2022 test. Their results there are descriptive.
- **Significance tests.** The block bootstrap (`bt_robustness.py`) now includes the v7 main.
  Against USB (M0) its volatility reduction is significant at 90% in both long windows (−0.88
  [−1.31, −0.27] in 2015–22, −0.43 [−0.75, −0.09] in dev) and its return gain is not. In dev
  the 95% interval only just excludes zero: 13 quarters. Against VAR-XGB, the P&L difference
  is not significant (−0.54 [−1.19, 0.64] and +0.03 [−0.02, 0.07]). See
  `usb_vs_model_en.md`, §2.1. Against a benchmark that includes USB's disclosed hedges (M0-H,
  §2.5 there), the reduction holds in 2015–22 (−0.73 [−1.08, −0.26]) but not in dev (+0.01
  [−0.11, 0.15]).
- **LCR disclosure gap (fixed 2026-12-12).** USB's 2023Q3 disclosure is missing from our data. It used to be
  filled by linear interpolation, which used the 2024Q1 disclosure (published May 2024) in the
  2023Q4 and 2024Q1 decisions: a look-ahead. It is now filled by carrying 2023Q2 forward, so a
  decision uses only published disclosures. The 2023Q4 disclosure was added from the original
  PDF. The effect is limited to the LCR of those two decisions; P&L is unchanged to $1mn.
- **LCR proxy.** The Level 2 split of HQLA outside the pool is calibrated to USB's disclosed
  Level 2 total. Agency CMOs are assumed to have the same Ginnie Mae share as pass-throughs.
  Before 2022Q3 the disclosure rates are frozen (as before).

## 10. Reproduction

```
python src/collect_data.py usb_extra        # incl. Ginnie Mae / agency MBS split (SCGNM, SCGTY)
python src/backtest.py dev | oos | holdout   # all strategies incl. VAR-XGB-MP-CF (main), VAR-XGB-CF, DED, IMM
python src/backtest.py forward               # 2026Q3 forward decision (re-recorded 2026-12-12, LCR update)
python src/backtest.py oos mp_horizon=1      # C2-MP = single period check; also dev mp_horizon=8,
python src/backtest.py dev max_trade=0.1     # dev/oos max_trade=0.1
python src/v6_experiments.py                 # tables in results/v6_*.csv
python tests/test_alm.py                     # 20 checks
```
