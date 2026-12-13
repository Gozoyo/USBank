# A Forecast-Driven Liquidity ALM System for U.S. Bancorp — Final Report (v8.1)

MATH 583 · Fall 2026 · Code: `src/` · Results: `results/` · Slides: `deck/USB_ALM_team_deck_v8.pptx` (team deck) · `deck/USB_ALM_deck.pptx` (detailed deck)

**What the system does.** It decides, each quarter, how U.S. Bank N.A. (USBNA) should hold
its liquidity pool. The pool is reserves, T-bills, 2y and 5y notes and agency MBS, plus secured
borrowing and pay-fixed swaps. Four modules run in order:

- F1 forecasts the Treasury curve.
- F2 forecasts the lower tail of USB's deposit growth for each rate scenario.
- C1 is a stock-flow ledger.
- C2 is a linear programme that maximises expected return subject to hard liquidity, capital
  and survival constraints.

**What we can claim.**

- **Lower risk than USB's actual book in Test A (2015–22).** The model's quarterly P&L volatility
  is lower than USB's. The 90% bootstrap interval of the difference excludes zero against USB's
  book and against USB's book with its disclosed swaps.
- **Every liquidity layer holds in every quarter.** No hard breach occurs and no shortfall is left
  unresolved. Since the liquidity fix (v8.1, PR #3) reserves never fall below 3.6% of deposits
  and the committed line no longer counts as cash in the first week.
- **The return advantage is not significant.** Return is higher in every window, but never
  significantly so.
- **After 2022 the risk advantage disappears once USB's own hedges are counted.**
- **F1 has no forecasting skill against the forward curve.**
- **F2's machine-learning model adds insurance, not return.**

---

## 1. Problem and balance-sheet scope

![Balance sheet scope](../results/fig_balance_sheet_scope.png)

The Call Report balance sheet is split by who controls each line.

| Block | Lines (USBNA, 2026Q2, $bn) | Role in the system |
|---|---|---|
| Decided by C2 | Reserves 66, AFS securities 88 (bills, 2y, 5y, agency MBS), secured borrowing 28, swap notional (off balance sheet) | decision variables |
| Exogenous, stressed | Deposits 542 | F2 gives the stressed outflow |
| Held at reported value | HTM 74, loans 408, other assets 69, other liabilities 66 | exogenous, read from each quarter's Call Report |
| Evolves | Equity 69 | starts at USB's book equity and then accumulates the strategy's own P&L |

The identity *A = L + E* turns into one pool identity:

$$\underbrace{x_{res}+\textstyle\sum_{i\in\text{sec}}x_i}_{\text{pool}} \;=\; NF_t + b_t + E_t,\qquad NF_t = Dep_t + OL_t - HTM_t - Loans_t - OA_t .$$

*NF* is exogenous net funding, $56bn at 2026Q2. Whatever deposits and loans do, the pool
absorbs the difference.

---

## 2. Data split: one clock, four periods (missing item 1)

Full rules: [timeline_en.md](timeline_en.md). Figure: `results/fig_timeline.png`.

**Clock.** The decision is made at the end of quarter *t*. At that point:

- market data are known through *t*;
- CPI and unemployment are known through month 2 of *t*;
- USB's own book at *t* is known;
- peer Call Reports and USB's LCR disclosure are known through *t*−1.

| Period | Decision quarters | n | Role | Status |
|---|---|---|---|---|
| Warm-up | before 2015Q1 | – | first model fits only; no ALM decisions | F1 forecasts scored from 2010 |
| **Test A** (back-test) | 2015Q1–2022Q2 | 30 | test | pre-registered in v4; post-hoc since v5 |
| **Validation** | 2022Q3–2025Q3 | 13 | design choices for v5–v7 | seen |
| **Test B** (holdout) | 2025Q4–2026Q2 | 3 | models frozen at end of 2025Q4 | seen in v3 |
| **Forward test** | 2026Q3 | 1 | decision recorded before any outcome | outcome ~end of Jan 2027 |

Training is rolling-origin: every quarter's forecasts use only data that existed before it. So
2015–22 is not "removed from training". It is scored out of sample after being trained on
in real time.

**Leakage controls.** Ten automated tests in `tests/test_timeline.py` check that:

- the periods are contiguous;
- F2 trains on targets ≤ *t*−1;
- CPI and unemployment are lagged one month;
- the LCR disclosure is lagged one quarter;
- F1 scenario errors use only realised targets.

**Missing data.**

| Gap | Treatment |
|---|---|
| USB LCR before 2022Q3 | 2022Q3 ratios held fixed |
| USB LCR 2023Q3 | carried forward |
| CET1 before 2014 | not needed; scoring starts in 2015 |
| USB swap notionals | year-ends interpolated |
| 2023Q2 MUFG merger quarter | dropped from F2 targets |

---

## 3. F1 — yield-curve forecasting (missing item 2a)

**Factors.** For each month-end, the FRED constant-maturity curve (1m–30y) is fitted with
Nelson–Siegel factors $f_t=(L_t,S_t,C_t)$, using the Diebold–Li λ = 0.0609:

$$y_t(\tau)=L_t+S_t\,\frac{1-e^{-\lambda\tau}}{\lambda\tau}+C_t\left(\frac{1-e^{-\lambda\tau}}{\lambda\tau}-e^{-\lambda\tau}\right).$$

**Candidate models** for $\hat f_{t+h}$, h = 1 and 3 months, expanding window:

| Code | Model |
|---|---|
| RW | $\hat f_{t+h}=f_t$ |
| FWD | the factors of the forward curve implied by today's curve |
| AR | AR(1) per factor (Diebold–Li 2006) |
| VAR | $f_{t+1}=c+Af_t+\varepsilon_t$, iterated *h* steps |
| TPF | forwards with the ACM term premium removed |
| XGB | gradient-boosted trees on factor changes with lags and macro features |

**Real-time combination (shrinkage).** The forecast used for factor *k* is

$$\tilde f_{k,t+h}=f_{k,t}+\lambda_{k,t}\,(\hat f^{VAR}_{k,t+h}-f_{k,t}),\qquad
\lambda_{k,t}=\operatorname{clip}_{[0,1]}\frac{\sum_s d_{k,s}e_{k,s}}{\sum_s d_{k,s}^2},$$

where:

- $d$ is the model's forecast change minus the no-change forecast;
- $e$ is the realised change;
- the sums run only over targets ≤ *t*.

**Scenario fan.** The fan is the shrunk centre plus the empirical 5% and 95% quantiles of the
shrunk forecast's past errors, separately for level and slope. The six BCBS IRRBB shocks are
added to it.

**Accuracy** (Validation targets 2010–2025, RMSE in bp, average over 3m, 2y, 5y and 10y):

| h | RW | FWD | VAR | XGB | DM *t* of FWD vs RW |
|---|---|---|---|---|---|
| 1 month | 23.0 | 23.1 | 23.7 | 29.1 | 0.24 |
| 3 months | 42.2 | **41.6** | 42.7 | 50.2 | −0.38 |

### Why scenarios still come from VAR and not from the forward curve

1. **The forward curve's edge is not significant.** Against no change, the forward curve's
   Diebold–Mariano statistic is −0.38 at 3 months. No model beats no change.
2. **The level forecast is already pure no-change.** The shrinkage weight for the level is
   λ<sub>L</sub> = 0 in every quarter of every window. VAR enters only through the slope, with
   λ<sub>S</sub> ≈ 0.5 after 2022, and a little through the curvature, with λ<sub>C</sub> ≤ 0.17.
   The centre that C2 sees is therefore close to "no change, with a partial slope view".
3. **What a scenario set needs is a joint error distribution, not a point.** The forward curve
   gives a single path. VAR gives a model whose shrunk errors are measured in real time, and
   those errors set the width of the fan. Using the forward curve as the centre is exactly our
   variant FWD-XGB. Its decisions differ: on average $7–34bn of the pool is reallocated (§11). Its
   outcomes do not differ significantly:
   - cumulative P&L is −0.15bn vs the main single-period model in Test A, with 90% CI
     [−1.47, +0.46];
   - volatility is −0.03bn, with CI [−0.05, 0.00];
   - see §11.
4. **The main specification was frozen before Test B and pre-registered for the forward test.**
   Swapping to FWD now, after seeing that it did marginally better on Test B, would be a design
   choice made with the results in view. We report FWD as a decision-equivalent alternative and
   recommend it as the centre for any future refit.

---

## 4. F2 — deposit-stress quantiles (missing item 2b)

**Target.** $g_{i,t+1}$ is the log growth of deposits (%) of bank *i* from *t* to *t*+1.

**Data.** FDIC Call Reports, 2005Q1–2026Q3: 318 banks and 20,636 bank-quarters. Merger quarters
(growth > 15%) are removed.

**Conditional quantile model.**

$$Q_\tau\!\left(g_{i,t+1}\mid Z_{i,t},\,\Delta y^{3m}_{t+1}(s),\,\Delta y^{10y}_{t+1}(s)\right),\qquad \tau\in\{0.05,0.10,0.50\}.$$

**Drivers $Z$, all known at *t*.**

- last quarter's growth;
- uninsured share, and uninsured share × fed funds;
- non-interest-bearing share × cumulative hikes;
- log assets;
- equity/assets;
- 4-quarter cumulative fed-funds change;
- VIX.

**Rate path.** It enters through the scenario's changes in the 3-month and 10-year yields, alone
and interacted with the uninsured and non-interest-bearing shares. These interactions are the
deposit-beta and disintermediation channels.

**Estimators.**

- **LIN** is linear quantile regression, minimising the pinball loss
  $\sum \rho_\tau(g-z'\beta)$ with $\rho_\tau(u)=u(\tau-\mathbb 1\{u<0\})$.
- **XGB** is quantile gradient boosting: 300 trees, depth 3, learning rate 0.05, fixed in
  advance and never tuned.

**Sample and output.** Estimation uses large peers (assets ≥ $100bn) with USB left out, trained
on targets ≤ *t*−1. For each target quarter the output is USB's quantile on a grid of
(Δ3m, Δ10y), from −3 to +3pp and from −2 to +2pp. C2 reads the stress for any rate scenario off
this grid.

### Why USB's own history understates its tail, and why the peer model is more conservative

| Evidence | USB's own history (U1) | Peer-trained XGB |
|---|---|---|
| 5% quantile for 2022Q4 (actual −4.08%) | −1.54% | −3.93% |
| 5% quantile for 2023Q1 | −1.44% | −4.71% |
| 10% coverage, USB, Validation (target 10%) | 14.0% | 4.7% |
| 5% coverage, all banks (8,713 bank-quarters) | 6.7% (own-history LOCAL) | 3.8% |
| Responds to the rate scenario? | no (one number) | yes |

Why the two differ:

1. **Short sample, no run in it.** USB has about 80 quarters of its own data, nearly all from a
   falling or zero-rate regime. Its worst quarter in the sample is −4.08% (2022Q4). An empirical
   5% quantile can never go below what has been observed, and here it is far less severe than
   that.
2. **The peer panel borrows the cross-section.** Large banks hit by the 2022–23 rate shock show
   what a USB-like balance sheet does under that shock, even though USB never went through it.
   That is why the peer model is more conservative.
3. **Conditioning on rates.** The peer model widens the tail when the scenario has rising rates.
   For target 2026Q4 the XGB 5% quantile moves from −2.5% (no rate change) to −3.0% (the
   realised 2026 move). U1 stays at −1.65% whatever happens (§12).
4. **What it costs.** In calm periods the peer model's pinball loss for USB is slightly higher
   (0.27 vs 0.21 at the 5% quantile). That is the price of a quantile that does not under-cover
   in stress.

---

## 5. Liquidity supply and demand: formal definitions (missing item 3)

For a scenario *s*, with holdings $x$ (five buckets), pledged securities $e$, borrowing *b*,
committed undrawn line *k*, and pay-fixed swap notional *h*:

**Total Liquidity Demand** over 90 days:

$$D(s)=\underbrace{\max\!\big(0,-Q_{0.05}(s)\big)\,Dep_t}_{\text{deposit run-off (F2)}}\;+\;\underbrace{\rho^{nd}_{t-1}\,Dep_t}_{\text{non-deposit outflows}}\;+\;\underbrace{\textstyle\sum_i(1-h^{repo}_i)\,\ell_i(s)\,e_i}_{\text{margin calls on pledged collateral}}\;+\;\underbrace{\max(0,-v^{sw}(s))\,h}_{\text{swap variation margin}}$$

The terms are:

- $Q_{0.05}(s)$ is F2's conditional 5% quantile.
- $\rho^{nd}$ is the non-deposit outflow rate from USB's latest LCR disclosure (wholesale
  funding, commitment draws and derivatives). It is 7.9% of deposits at 2026Q2.
- $\ell_i(s)$ is bucket *i*'s price loss in *s*, including the MBS spread shock.

**Liquidity Supply** over 90 days:

$$S(s)=\sum_i (x_i-e_i)\,\big(1-\ell_i(s)-h^{sale}_i\big)\;+\;k .$$

**Hard constraint.** $S(s)-D(s)\ge C_{\min}=1\%\times Dep_t$ for every scenario *s*.

**Two further layers.**

- **Regulatory (LCR).** Unencumbered HQLA must be at least 100% of the net cash outflow, with
  Level 2 capped at 40% of HQLA (12 CFR 249) and Ginnie Mae MBS counted as Level 1.
- **Payment nodes (timing).** At day *n* ∈ {1, 7, 30}, only sources that can be cashed by day *n*
  count: reserves on day 0; bills and notes T+1; MBS after about 30 days; the committed line
  only from day 30 (a run's first week is when lines fail). The demand due by each node is
  20%, 40% and 70% of $D(s)$.
- **Operating cash floor.** Reserves $x_{res}\ge 3.6\%\times Dep_t$, the 95th percentile of USB's
  quarterly net funding outflow over 2005–2014 (before any test window).

**Worked example: forward decision 2026Q3** ($bn). Eleven scenarios are checked: five from the
F1 fan and six IRRBB shocks. The binding one is the +200bp parallel shock.

$$D=\underbrace{2.94\%\times 541.9}_{15.9}+\underbrace{7.9\%\times 541.9}_{42.8}=58.7,\qquad S=112.5,\qquad S-D=53.8\;\ge\;C_{\min}=5.4 .$$

On the common yardstick, the same six shocks are applied with USB's worst realised outflow
(−4.08%) to every strategy. On that yardstick the margin after $C_{\min}$ is 42.2, and the
payment-node margins are:

| Day 1 | Day 7 | Day 30 | Day 90 |
|---|---|---|---|
| 48.7 | 35.7 | 61.7 | 42.2 |

---

## 6. C1 — balance-sheet dynamics (missing item 4)

**State** at the start of quarter *t*:

- $x_t$: market value of reserves, bills, 2y, 5y and MBS;
- $e_t$: pledged securities;
- $b_t$: borrowing;
- $k_t$: committed line;
- $h_t$: swap notional;
- $E_t$: equity;
- $A_t$: AOCI by bucket.

Notation: $y_0$ is the yield vector at *t*, $\Delta y$ the realised change, and $r^{res}$ the
rate on reserves.

**Securities** (marked to market; they change only by trades and price):

$$x_{i,t+1}=x_{i,t}+\text{Buy}_{i,t}-\text{Sell}_{i,t}+\Delta MV_{i,t},\qquad \Delta MV_{i,t}=-\Big(D_i\,\Delta y_i-\tfrac12 C_i\,\Delta y_i^2\Big)\,x_{i,t},$$

where $D_i$ is duration and $C_i$ convexity (MBS convexity is negative).

**Liabilities**:

$$b_{t+1}=b_t+\text{NewBorrow}_t-\text{Repay}_t+\Delta b^{exec}_t,\qquad Dep_{t+1},\,OL_{t+1}\ \text{from the Call Report (exogenous)}.$$

**Cash (reserves).** Every cash flow lands here:

$$
\begin{aligned}
C_{t+1}= C_t &+ \text{Sales}-\text{Purchases}+\Delta b - \text{TC}\\
&+ \underbrace{\tfrac14 y_0\cdot x_t + \tfrac14 r^{res}C_t}_{\text{coupons, interest}} - \underbrace{\tfrac14 (ff+s^b)\,b_t}_{\text{funding}} - \underbrace{\tfrac14 f^{k}k_t}_{\text{fee}}\\
&+ \underbrace{\tfrac14 (ff-y^{5y})h_t + v^{sw}(\Delta y)h_t}_{\text{swap interest, variation margin}} - \text{Tax}_t + \Delta NF_t + \Delta E^{other}_t .
\end{aligned}
$$

**P&L, equity and AOCI**:

$$\Pi_t=\underbrace{\text{coupons}+\text{swap interest}-\text{funding}-\text{fee}}_{NII_t}+\sum_i\Delta MV_{i,t}+v^{sw}h_t-\text{TC}_t,\qquad E_{t+1}=E_t+(1-\tau)\Pi_t+\Delta E^{other}_t,$$

$$A_{i,t+1}=A_{i,t}(1-\text{sold share}_i)+\Delta MV_{i,t},\qquad \text{realised gain}=\textstyle\sum_i \text{sold share}_i\,A_{i,t}.$$

**Capital**:

$$CET1^{ex\,AOCI}_{t+1}=CET1^{USB}_{t+1}+\sum_{s\le t}(1-\tau)\big(NII_s+\text{realised}_s-\text{TC}_s\big)^{\text{model}-\text{USB}},$$

with $RWA_{t+1}=RWA^{USB}_{t+1}+0.20\,(x^{mbs}-x^{mbs,USB})$.

**Identity**, asserted to 10⁻⁶ after every quarter and unit-tested:

$$\textstyle\sum_i x_{i,t+1}-b_{t+1}=NF_{t+1}+E_{t+1}.$$

**Validation.** Run on USB's own book (strategy M0), the ledger reproduces USB's reported
AFS AOCI path in the quarters when USB did not hedge (detailed deck, slide 11; `compare_usb_aoci.csv`).

---

## 7. C2 — the optimisation engine

**Single-period LP** (`alm.solve`). The variables are:

- $x$ (5 buckets) and trades buy/sell (4);
- pledged $e$ (4);
- $b$, $k$, $h$;
- non-negative slacks, which make breaches visible instead of infeasible.

**Objective**:

$$\max\; \mathbb E[\Pi_t]=\sum_i\big(\tfrac14 y_{0,i}-\ell_i(\bar s)\big)x_i+\big(\tfrac14(ff-y^{5y})+v^{sw}(\bar s)\big)h-\tfrac14(ff+s^b)b-\tfrac14 f^k k-\text{TC}(x-x^{prev}),$$

where $\bar s$ is the F1 centre.

**Constraints.**

| Constraint | Type |
|---|---|
| pool identity; trade accounting; $e_i\le x_i$ | accounting |
| $b+k\le$ lendable loans $+\sum_i(1-h^{repo}_i)e_i$ | collateral |
| LCR ≥ 1, as two linear rows for the Level 2 cap | regulatory, hard |
| $S(s)-D(s)\ge C_{\min}$ for every *s* in the F1 fan plus 6 IRRBB shocks | survival, hard |
| payment-node margins ≥ 0 at days 1, 7 and 30; line $k$ counts from day 30 | timing, hard |
| reserves ≥ 3.6% of deposits | operating cash floor, hard |
| after-tax AOCI loss under the worst IRRBB shock ≤ USB's own exposure at the start | internal, soft |
| turnover ≤ 25% of securities per quarter; swaps ≤ 50% of 5y notes + MBS | operational |

**Multi-period engine (main, `alm_mp.solve_mp`).** The model plans H = 4 quarters in one LP
with equity dynamics. Every constraint is imposed at every stage, plus a post-stress CET1 floor
of 4.5%. Only stage 0 is implemented and the plan is re-solved each quarter (model-predictive
control).

**Lexicographic phases.**

1. Solve with all slacks at 0.
2. If that is infeasible, allow internal limits to be exceeded.
3. If still infeasible, minimise the regulatory shortfall and report it.

In the back-test, phase 3 was never needed.

---

## 8. Execution (missing item 5)

### 8.1 From an optimal book to trades

C2 outputs target holdings. The trade ticket is the difference from the current book, subject to
the 25% turnover limit and to bid-ask costs inside the LP.

Ticket for the forward decision 2026Q3, starting from USB's actual book ($bn):

| Instrument | USB now | Model target | Ticket |
|---|---|---|---|
| Reserves | 48.8 | 27.7 | −21.1 (funds the purchase) |
| 2y notes | 7.5 | 27.4 | **buy 19.9** |
| 5y notes | 15.0 | 15.0 | – |
| Agency MBS | 57.1 | 57.1 | – |
| Secured borrowing | 8.3 | 7.1 | repay 1.2 |
| 5y pay-fixed swaps | 0 | 8.5 | **enter 8.5** |

### 8.2 Inside the quarter: the Liquidity Execution Module

The planning layer shows that assets *could* cover demand. Execution checks that cash *is
there* when outflows hit:

$$C_{\tau+1}=C_\tau+\text{inflows}+\text{settled sales}+\text{settled borrowing}-\text{outflows},\qquad C_\tau\ge 0\ \ \forall\tau .$$

**Path assumption (conservative).** Every outflow of the quarter arrives before any inflow, so
$C^{trough}=C_t+\sum(\text{negative flows})$.

**Funding ladder.** If the trough is negative, the gap is closed in this order:

1. draw the committed line (same day);
2. sell T-bills (T+1);
3. borrow repo/FHLB within collateral capacity (same day);
4. sell 2y notes, then 5y notes (T+1);
5. sell MBS (TBA, about a month).

Anything still missing is an *unresolved* shortfall. It is reported, never netted away.

| Main model | Test A | Validation | Test B |
|---|---|---|---|
| Quarters needing execution | 1 of 30 | 0 of 13 | 0 of 3 |
| Cash raised, $bn | 8.5 | 0 | 0 |
| Execution cost, $mn | 20 | 0 | 0 |
| Unresolved shortfall | **0** | **0** | **0** |

Before the liquidity fix (v8) the plan could hold zero reserves: execution was needed in 6 / 4 / 1
quarters, raising $38.8bn / $16.9bn / $4.3bn. The reserve floor and the day-30 line rule
(PR #3, `docs/liquidity_fixes_en.md`) moved that buffer into the plan itself, at almost no cost in
return (Test A P&L 3.79 → 3.83, volatility unchanged).

**Stress of the ladder.** With repo shut and every forced sale paying the full fire-sale
discount, gaps are closed by note and MBS sales. No shortfall is left unresolved, and return
stays above USB's (v5 report §1.3).

---

## 9. Results: model vs USB

| | Test A 2015–22 | | | Validation 2022–25 | | | Test B 2025–26 | | |
|---|---|---|---|---|---|---|---|---|---|
| $bn | Model | USB | USB+swaps | Model | USB | USB+swaps | Model | USB | USB+swaps |
| Cumulative P&L | 3.83 | −2.00 | −0.26 | 22.56 | 21.34 | 21.32 | 2.65 | −0.15 | 1.26 |
| P&L volatility | **1.83** | 2.70 | 2.55 | 1.36 | 1.80 | 1.35 | 0.64 | 1.08 | 0.72 |
| Worst quarter | −6.09 | −10.12 | −9.31 | −0.19 | −1.58 | −0.47 | +0.51 | −1.27 | −0.35 |
| Max CET1 hit (worst IRRBB), bp | 213 | 468 | 453 | 169 | 212 | 169 | 204 | 206 | 171 |

**Volatility difference vs USB in Test A**, block bootstrap, 90% CI:

- −0.88 [−1.31, −0.27] against USB's actual book;
- −0.73 [−1.08, −0.26] against USB with its swaps.

**How the model differs (Validation averages, $bn).**

| | Agency MBS | Pay-fixed swaps | Cash + T-bills | Secured borrowing |
|---|---|---|---|---|
| USB | 53 | 21 | 60 | 19 |
| Model | 77 | 39 | 47 | 8 |

The model holds more MBS for carry, hedges more of the rate risk with swaps, keeps less idle
cash and borrows less.

**Average LCR.**

| | Test A | Validation | Test B |
|---|---|---|---|
| USB, published | not disclosed | 112% | 107% |
| USB, our estimate | 133% | 125% | 111% |
| Model | 132% | 106% | 105% |

The model spends liquidity headroom down to the regulatory floor. It does not spend capital.
Our estimate for USB runs above USB's published LCR (+13pp in Validation, +4pp in Test B): it
counts the bank's own liquid assets against the group's outflow rates and uses quarter-end
rather than daily-average balances. Model and estimate are therefore compared on one basis;
statements about USB's actual LCR use the published figure (team deck, appendix A7).

Robustness: 18 checks; the Test A risk result survives all of them (detailed deck, slide 21;
`results/v5_robustness.csv`).

---

## 10. Bond dedication vs immunization (missing item 7)

| | Bond dedication (DED) | Immunization (IMM) | Main model |
|---|---|---|---|
| What it fixes | **cash timing**: stressed outflow D(s) paid from cash and bills in hand | **value**: net duration of the book = 0 | expected return, under hard liquidity and capital limits |
| Test A cum. P&L / vol | 4.50 / 1.76 | **5.93 / 0.17** | 3.83 / 1.83 |
| Validation cum. P&L / vol | 22.44 / 1.36 | 17.91 / 0.34 | 22.56 / 1.36 |
| Test B cum. P&L / vol | 2.62 / 0.63 | 3.39 / 0.06 | 2.65 / 0.64 |
| Min survival margin, $bn (Test A / Val. / Test B) | **42.5 / 54.8 / 61.4** | 27.2 / 18.6 / 54.7 | 22.5 / 37.3 / 39.4 |
| Execution needed | none | none | 1 / 0 / 0 quarters |
| Max CET1 hit, bp | 213 | **11** | 213 |
| Cost | $12–28bn more borrowing to keep MBS carry | gives up $4.7bn (−21%) of carry when rates fall or hold | – |

**Reading.**

- **Dedication is a liquidity tool.** It buys timing safety cheaply: about the same P&L, and
  survival margins 1.5 to 1.9 times larger. We adopt its time structure as the payment-node
  layer of C2.
- **Immunization is an interest-rate tool.** It wins when rates rise (2015–22) and loses carry
  otherwise.
- **Immunizing the securities book alone does not immunize the bank.** Non-maturity deposits
  have positive effective duration, so a bank with zero-duration assets is exposed when rates
  fall. Our swaps implement partial immunization of the designated MBS and 5y notes.

---

## 11. Does machine learning have decision value? (missing item 8)

`src/ml_value.py` holds C1 and C2 fixed and swaps only the forecasts. It runs in three settings:

- **base**: main parameters;
- **scarce**: lendable loans 10% and survival floor 5% of deposits;
- **no LCR**: the regulatory constraint removed.

Average allocation distance from the main inputs (VAR centre, XGB tail), $bn:

| Swap | Test A | Validation | Test B |
|---|---|---|---|
| F1 centre → forward curve | 15.3 | 34.0 | 7.1 |
| F1 centre → no change | 3.2 | 17.6 | 0.1 |
| F1 centre → XGB | 1.7 | 6.1 | 0.1 |
| F2 tail → linear QR | 0.0 | 0.0 (35.7 if scarce) | 0.0 |
| F2 tail → USB own history | 0.0 | 0.0 (4.9 if scarce) | 0.0 |

**Findings.**

1. **F1 changes decisions but not outcomes.** Every centre gives cumulative P&L within about $0.6bn
   of the others and volatility within $0.1bn. Neither the ML model (XGB) nor VAR is
   significantly better than the forward curve or no change. That is consistent with F1 having
   no forecasting skill.
2. **F2 matters only when its constraint binds.** In the main setting the LCR binds and the
   90-day survival constraint never does, so the three F2 models give identical decisions.
   Removing the LCR does not change this.
3. **When collateral is scarce, the F2 choice decides whether the bank survives its own stress
   test.** In Validation:
   - the USB-own-history tail produces a survival margin of **−$4.7bn** on the common
     yardstick, because it underestimated the outflow;
   - the peer XGB tail keeps **+$2.2bn**;
   - the linear tail is more conservative (+$8.5bn), but costs $0.8bn of P&L (22.33 vs 23.16) and once hits its
     own hard constraint.
4. **Conclusion.** ML's value here is **insurance**: a better-calibrated tail in the states
   where liquidity is scarce. It does not add return. A deck claim of the form "ML improves
   returns" would not be supported.

---

## 12. Case study: the 2026 energy shock (missing item 6)

![Energy case](../results/fig_energy_case.png)

**The shock.** Brent rose from $63 (Dec 2025) to $117 (Apr 2026) and spiked again to $124 in
Oct 2026. CPI inflation rose from 2.4% to 4.2%. The 2-year yield rose about 130bp. The models
were frozen at the end of 2025Q4, before the shock (`src/energy_case.py`).

| Outcome quarter | Δ2y | Model | USB | USB + swaps |
|---|---|---|---|---|
| 2026Q1 | +32bp | +0.51 | +0.34 | +0.55 |
| 2026Q2 | +35bp | +1.62 | +0.78 | +1.07 |
| 2026Q3 | +74bp | **+0.52** | **−1.27** | −0.35 |
| Total | | **+2.65** | −0.15 | +1.26 |

**Why the model held up.**

- Its MBS carry was hedged: swap notional went from $23bn to $51bn. So in 2026Q3 its
  market-value loss was −$1.10bn, against −$2.75bn for USB's book.
- Its LCR stayed at or above 100% and its survival margin at $39–46bn in every quarter.

**F2 under the shock** (target 2026Q4, 5% quantile of USB's deposit growth):

| Rate move | Peer XGB | Peer LIN | USB own history |
|---|---|---|---|
| No change | −2.49% | −4.37% | −1.65% |
| Realised 2026 (+0.5 / +0.85pp) | −3.00% | −4.07% | −1.65% |
| Fed +100bp, 10y +75bp | −2.94% | −3.90% | −1.65% |

The peer model raises the deposit stress as rates rise. USB's own history cannot react.

**Forward test, provisional.** The decision was made at 2026Q3 and its outcome quarter is
2026Q4. A price-only mark to 9 Dec 2026, with no carry and not the pre-registered outcome, gives:

| Book | Mark, $bn |
|---|---|
| Model | −0.49 |
| USB | −0.41 |
| USB + swaps | −0.78 |

The official outcome needs USB's 2026Q4 Call Report, expected around the end of January 2027.

---

## 13. Limitations

- Every historical period was seen before the final design. Only the forward test is clean.
- There is no deposit-duration model, so immunization covers only the securities book.
- The payment-node shares (20/40/70%) and days-to-cash are assumptions.
- The LCR proxy before 2022Q3 uses the 2022Q3 ratios. This is a parameter look-ahead; its
  sensitivity is tested.
- Data are quarterly, so intra-quarter timing is a modelled path, not observed.

## 14. Reproduction

```
python src/f1_rates.py dev && python src/f1_rates.py holdout
python src/f2_conditional.py dev && python src/f2_conditional.py holdout
python src/rerun_all.py          # every C1/C2 result: main windows, forward decision, all sensitivity runs, analyses
python src/ml_value.py          # section 11
python src/energy_case.py       # section 12
python src/scope_figure.py      # section 1 figure
python -m pytest tests -q
python deck/deck_data.py && python deck/build_deck.py
```
