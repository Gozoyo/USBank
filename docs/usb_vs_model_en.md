# Our System vs U.S. Bancorp's Existing Practice: Model Performance and Strategy

Date: 2026-12-11; rerun 2026-12-12 with the LCR rule update. Code: `src/usb_vs_model.py` (uses existing result files only; no model is
re-run). Outputs:

- `results/usb_vs_model_rates.csv`
- `results/usb_vs_model_deposits.csv`
- `results/usb_vs_model_strategy.csv`
- `results/fig_usb_vs_model.png`

**Strategy used.** The strategy layer compares USB with the v7 main configuration,
**VAR-XGB-MP-CF**: a rolling 4-quarter LP with the three constraint layers (cash-flow payment
nodes, regulatory LCR, capital defence). Each quarter it plans four quarters ahead and executes
only the first (see `definitions_and_framework_en.md`, §1 and §6.3). The v4/v5 single-period
main, VAR-XGB, is kept as a reference; §2.1 shows how far the two differ.

**LCR rule update (2026-12-12).** All numbers below use the corrected LCR: Level 2 assets
count for at most 40% of HQLA, and Ginnie Mae MBS are Level 1 (only Fannie/Freddie MBS are
Level 2A at 85%), with USB's own Ginnie Mae share each quarter. See
the note at the top of `definitions_and_framework_en.md`. The forecast layer (Section 1) is unaffected.

This section answers one question: **where does our system differ from what USB already
does, and does the difference help?** The comparison has two layers:

1. **Forecasts:** our F1/F2 models compared with the assumptions the bank already uses.
2. **Strategy:** our C2 decisions compared with USB's actual book.

"USB actual" (M0) means USB's reported cash, AFS securities and secured borrowing, run through
the same ledger, prices and LCR rules as the model. Both sides face identical rates, deposits,
loans and exogenous items, so every difference comes from the treasury decision.

## 0. Summary

| | USB's existing practice | Our system | Result |
|---|---|---|---|
| **Rate view** | Market forward curve as the ALM baseline (10-K NII sensitivity) | F1 forecasts (VAR main; XGB tested) | Our forecasts **do not beat** the forward curve. F1 is used for scenarios, and its drift is shrunk towards the forward curve in real time (λ_L = 0) |
| **Deposit / liquidity view** | Regulatory LCR run-off rates (fixed by deposit class, 30-day stress) | F2: quantile forecast conditional on the rate scenario, learned from peer banks | Regulatory run-off ≈ 18.5% of deposits, about 4.5× USB's worst realised quarter (−4.1%). F2 is a *calibrated* view (5% quantile breached 2.3% of quarters) but missed 2022Q4 |
| **Strategy** | Stable buy-and-hold securities book, large cash buffer, secured borrowing, no hedging of the pool in our data | Re-planned every quarter over four quarters (first quarter executed): more MBS, less cash, T-bills, pay-fixed swaps, a committed line for the payment nodes | Similar or higher return, **significantly lower volatility**, about half the CET1 rate shock, an LCR close to the floor (within the Level 2 cap) |
| **Where the difference comes from** | — | — | Shorter net duration, through swaps: the model gains in rising-rate quarters and gives some back in falling-rate quarters |

## 1. Forecast layer: our models vs the bank's assumptions

### 1.1 Rates: F1 vs the forward curve

Banks do not bet against the market in their ALM baseline. USB's NII sensitivity starts from
the implied forward curve. Here is how our models compare, at a 3-month horizon:

| Window | Model | Role | Avg RMSE (bp) | 3m yield RMSE | 10y yield RMSE | DM t vs RW |
|---|---|---|---|---|---|---|
| Dev 2010–2025 | **FWD** | **Bank's baseline** | **41.6** | 32.4 | 44.4 | −0.38 |
| | RW | No-change benchmark | 42.2 | 39.6 | 42.7 | — |
| | VAR | Our F1 (main) | 42.7 | 33.3 | 46.5 | 0.39 |
| | XGB | Our F1 (ML) | 50.2 | 44.1 | 52.4 | **3.93** |
| Holdout 2026 | **FWD** | **Bank's baseline** | **34.0** | 25.2 | 24.1 | −0.85 |
| | RW | | 35.3 | 21.6 | 25.5 | — |
| | VAR | | 42.3 | 22.0 | 30.2 | **6.02** |
| | XGB | | 43.4 | 16.2 | 35.3 | 2.75 |

What this shows:

- **The bank's forward curve is the best average forecast in both windows.**
- VAR is statistically tied with it in development but worse in 2026.
- XGB is significantly worse than the random walk.
- XGB does better at the very short end in 2026 (3m yield RMSE 16.2bp), but this does not
  carry over to the long end, which is what drives securities values.

**How our system handles this.** It does not substitute its own view for the market's:

- the real-time shrinkage weight on the F1 level drift is **λ_L = 0**, i.e. full shrinkage to
  the forward curve;
- the F1 distribution is used only to build scenarios.

The experiment in the factorial backtest confirms it: XGB-XGB vs VAR-XGB is −0.65
[−1.24, −0.18] (2015–2022), so ML in F1 slightly *hurts* decisions.

### 1.2 Deposits: F2 vs the regulatory run-off assumption

USB's existing liquidity rule is the LCR. It assumes fixed 30-day run-off rates by deposit
class. From USB's own disclosures (2022Q3–2026Q2), the weighted deposit outflows (rows 5, 10,
11) average **18.5% of the deposit base**.

We compare three deposit assumptions with USB's realised quarterly deposit growth,
2015–2025 (43 quarters):

| Assumption | Avg level | Share of quarters breached (ideal 5% for a 5% quantile) | Covers the worst quarter (2022Q4, −4.08%)? |
|---|---|---|---|
| Regulatory LCR run-off (stress, 30 days) | −18.5% | 0% | Yes, by a factor of ≈ 4.5 |
| USB's own history, 5% quantile (expanding) | −1.2% | 11.4% | No |
| **Our F2 (XGB, conditional on rates), 5% quantile** | **−3.4%** | **2.3%** | No (forecast −3.5% vs −4.08%) |

How to read this:

- **They answer different questions.**
  - The LCR is a *stress* assumption, deliberately far beyond anything USB has experienced.
  - F2 is a *forecast* of next-quarter deposits that moves with the rate scenario.
  - Our system keeps both: the LCR as a hard constraint, and F2 inside the cash-flow layer
    (payment nodes at days 1, 7 and 30, and the 90-day survival constraint).
- **F2 is better calibrated than USB's own history.** USB's history understates the tail
  (11.4% breaches vs 5% nominal), while F2 is slightly conservative (2.3%). This comes from
  learning tails from peer banks.
- **Neither forecast covered 2022Q4.** The regulatory stress buffer is what protects the bank
  in a quarter like that. This is why our C2 never relaxes the LCR.
- **F2's decision value is limited at USB.** The constraint attribution shows that the survival
  constraint never binds with USB's actual collateral, so F2 changes decisions only when
  collateral is scarce (v5 report, Section 2.1). At USB the binding liquidity rule is the
  regulatory one.

## 2. Strategy layer: what the model does differently, and how it performs

### 2.1 Performance and risk

Pool P&L is pre-tax, in $bn. "Mean/vol" is quarterly mean P&L divided by its standard
deviation.

| | 2015Q1–2022Q2 (strict OOS) | | 2022Q3–2025Q3 (dev) | | 2025Q4–2026Q2 (holdout) | |
|---|---|---|---|---|---|---|
| | **USB** | **Model** | **USB** | **Model** | **USB** | **Model** |
| Cumulative P&L | −2.00 | **3.79** | 21.34 | **22.57** | −0.15 | **2.63** |
| Cumulative NII | **18.03** | 17.01 | 19.43 | **21.81** | 4.31 | **4.71** |
| Quarterly P&L volatility | 2.70 | **1.83** | 1.80 | **1.36** | 1.08 | **0.65** |
| Mean / vol | −0.02 | **0.07** | 0.91 | **1.27** | −0.04 | **1.36** |
| Worst quarter | −10.12 | **−6.09** | −1.58 | **−0.19** | −1.27 | **+0.50** |
| Max drawdown | −20.28 | **−12.84** | −1.58 | **−0.19** | −1.27 | **0.00** |
| Quarters beating USB | — | 60% | — | 62% | — | 3 of 3 |
| Correlation of quarterly P&L with USB | — | 0.92 | — | 0.93 | — | 0.67 |

Block bootstrap of the difference, model minus USB (90% intervals):

| Window | Cumulative P&L difference | Volatility difference |
|---|---|---|
| 2015–2022 | +5.79 [−6.71, 17.86] | **−0.87 [−1.31, −0.27]** |
| Dev | +1.24 [−1.97, 4.09] | **−0.43 [−0.75, −0.09]** |

At 95% the volatility intervals are [−1.38, −0.20] (2015–2022) and [−0.80, −0.01] (dev). The
dev result rests on 13 quarters and only just excludes zero, so we call it significant at 90%
and borderline at 95%. Part of it may come from the benchmark: USB's own hedges are not in M0
(Section 4).

The same bootstrap against the v4/v5 single-period main (VAR-XGB) shows what the v7 layers
cost:

| Window | Cumulative P&L difference | Volatility difference |
|---|---|---|
| 2015–2022 | −0.43 [−1.03, 0.65] | +0.05 [−0.01, 0.06] |
| Dev | +0.00 [−0.08, 0.06] | +0.004 [−0.000, 0.009] |

None of these differences is significant. The multi-period plan and the payment nodes buy
path-wise checks and a 4-quarter forward plan at a cost of at most $0.43bn over 30 quarters.

**The robust difference is risk, not return.**

- The volatility, worst-quarter and drawdown reductions hold in every window.
- The volatility reduction is significant in both long windows against M0. Against USB with
  its own hedges it is significant only in 2015–2022 (Section 2.5).
- The return advantage is positive in every window but not statistically significant.

The model's P&L is highly correlated with USB's (0.92–0.93). It runs the same franchise
balance sheet and changes the *mix* at the margin; it is not a different bank.

### 2.2 Regulatory and capital metrics

| | 2015–2022 USB | Model | Dev USB | Model | Holdout USB | Model |
|---|---|---|---|---|---|---|
| Average LCR | **1.33** | 1.26 | **1.25** | 1.05 | **1.11** | 1.01 |
| Minimum LCR | **1.05** | 1.00 | **1.10** | 1.00 | **1.06** | 1.00 |
| Max CET1 hit, worst IRRBB shock (bp) | 468 | **213** | 212 | **169** | 206 | 204 |
| Minimum CET1 incl. AOCI (%) | 7.02 | **8.06** | 10.83 | 10.76 | 12.09 | **12.34** |
| Minimum CET1 after the worst IRRBB shock (%) | 6.57 | **7.73** | 8.49 | **8.54** | **10.82** | 10.68 |
| Minimum quarter-end reserves | **12.1** | 1.1 | **30.2** | 2.0 | **47.2** | 3.7 |
| Committed line in the plan (average, $bn) | 0 | 3.9 | 0 | 0.0 | 0 | 5.0 |
| Minimum day-1 cash margin ($bn) | 5.5 | **6.4** | **39.3** | 14.2 | **51.5** | 9.3 |
| Minimum day-7 cash margin ($bn) | −1.1 | **−0.4** | **29.0** | 4.2 | **39.5** | −3.6 |
| Minimum day-30 cash margin ($bn) | 25.7 | **32.6** | 50.2 | **52.9** | **64.7** | 57.4 |
| Liquidity execution cost ($mn) | 0 | 97 | 0 | 0.9 | 0 | 21 |

The day-*n* cash margins use one common yardstick for both sides: cash available by day *n*
minus the outflow of USB's worst realised quarter (−4.08% of deposits, spread over the payment
nodes) plus the non-deposit outflows, net of the minimum cash floor. Positive means covered.

The model uses the regulatory room USB leaves unused:

- **USB runs its LCR well above 100%** (1.25 on average in dev). The model runs it close to
  the floor in every window (average 1.01–1.26, minimum exactly 1.00), because LCR headroom
  earns nothing in the objective.
- **The Level 2 cap binds for the model.** The model holds more Fannie/Freddie MBS than USB.
  In 19 of 30 quarters (2015–2022) and 6 of 13 (dev) its Level 2 holdings exceed 40% of HQLA,
  and the excess does not count. So it must hold enough Level 1 assets (reserves, Treasuries,
  Ginnie Mae MBS) to meet the LCR on its own: (5/3) L1 ≥ net outflows.
- **USB keeps a large cash buffer** (minimum $12–47bn of reserves at quarter end). The model
  keeps very little and relies on the execution ladder: contingent line, then bills, then repo,
  then sales. That costs $97mn over 2015–2022 and left no unresolved shortfall in any window.
- **It meets the payment nodes with less spare cash.** On the common yardstick, USB's day-7
  margin after 2022 is $29–39bn. The model's is −0.4 in 2015–2022, where the node constraint
  binds, and 4.2 in dev, where the Level 2 cap already forces enough Level 1 assets. In the
  holdout it is −3.6: the yardstick (USB's worst quarter) is harsher there than the model's own
  F2-based demand, which the plan meets in every quarter (all node, LCR, survival and capital
  slacks are zero). Where the nodes bind, a committed line ($3.9–5.0bn on average) fills the
  day-1 and day-7 gaps.
- **In exchange, it takes far less rate risk to capital.** The worst-case IRRBB hit to CET1 is
  less than half of USB's in 2015–2022 (213bp vs 468bp), and its minimum CET1 including AOCI
  is higher. Its CET1 after the worst shock never falls below 7.7%, well above the 4.5% floor
  that the multi-period plan imposes in every stage.

A real treasury would likely want a larger LCR margin than our model's 1.00 floor (management
buffer, intra-quarter volatility). This is the clearest place where the model is more
aggressive than the bank, and it is a setting (LCR_min), not a forecast.

### 2.3 Balance-sheet behaviour

Average $bn unless stated:

| | 2015–2022 USB | Model | Dev USB | Model | Holdout USB | Model |
|---|---|---|---|---|---|---|
| Cash + T-bills | 27.6 | 32.6 | **60.1** | 46.4 | **53.3** | 26.7 |
| Agency MBS | 69.5 | **76.8** | 52.7 | **76.6** | 61.6 | **95.6** |
| Secured borrowing | **10.1** | 9.5 | **19.2** | 7.3 | **19.4** | 0.8 |
| Pay-fixed swaps (notional) | 0 | **34.3** | 0 | **38.8** | 0 | **41.7** |
| Duration, gross of swaps (yrs) | 3.9 | 4.1 | 2.8 | 3.5 | 3.1 | 4.3 |
| **Duration, net of swaps (yrs)** | 3.9 | **2.7** | 2.8 | **2.1** | 3.1 | **2.7** |
| Range of net duration (yrs) | 1.0 | 3.1 | 0.7 | 0.5 | 0.4 | 0.5 |
| Turnover (traded securities / pool, per year) | 0.24 | 0.31 | 0.08 | **0.52** | 0.06 | **0.55** |

Five behavioural differences:

1. **Hedged carry instead of unhedged duration.** The model holds *more* MBS than USB, for the
   spread over Treasuries. It then swaps out about half of the rate duration with pay-fixed
   swaps (cap: 50% of 5y + MBS). Net duration ends up 0.4–1.3 years *shorter* than USB's. The
   remaining risk is the MBS–Treasury basis, which is stressed at 54bp.
2. **Bills instead of excess reserves, and less borrowing.** The model funds liquidity from
   T-bills and reserves rather than borrowing against collateral. Its secured borrowing
   averages $9.5bn (2015–2022) and $7.3bn (dev), against USB's $10.1bn and $19.2bn, and under
   $1bn in the holdout. After 2022 it holds $14bn less cash and bills than USB.
3. **Active, not static.** USB's book changes slowly: net duration moves within a 0.4–1.0-year
   range per window. The model's net duration moves 3.1 years in 2015–2022. After 2022 it is
   as stable as USB's (0.5 vs 0.7 years), but the model trades more: in dev its turnover is
   about 6.5× USB's. The 25% quarterly turnover limit and trading costs bound this.
4. **Pre-2020 vs post-2020 regime.**
   - 2015–2019: the model was almost all MBS plus swaps.
   - 2020–2021: it moved into reserves while USB kept adding securities, so it avoided much of
     the 2022 loss.
   - 2023–2025: it held bills, MBS and swaps.

   See `fig_usb_vs_model.png`, top panels.
5. **No hedge accounting, AFS→HTM transfers or acquisitions.** The model has no such tools,
   while USB used all three in 2022–23. These events explain most of the gap between our
   price model and USB's reported AOCI in dev (correlation 0.38, vs 0.84 in 2015–2022).

### 2.4 Where the difference comes from: P&L by rate regime

Each quarter is classified by the change in the 5-year Treasury yield over the realisation
quarter (rising > +25bp, falling < −25bp, otherwise flat). Cumulative pool P&L, $bn:

| Regime | 2015–2022 USB | Model | Model − USB | Dev USB | Model | Model − USB |
|---|---|---|---|---|---|---|
| Rising (10 / 4 quarters) | −27.38 | −16.40 | **+10.98** | −1.67 | +1.69 | **+3.36** |
| Flat (14 / 5) | 14.50 | 14.32 | −0.18 | 10.10 | 10.96 | +0.86 |
| Falling (6 / 4) | 10.88 | 5.87 | **−5.01** | 12.91 | 9.93 | **−2.98** |

In the holdout, both quarters with rising rates favour the model (+2.61) and there are no
falling-rate quarters.

**This is the core of the strategy difference.** The model is structurally shorter in net
duration, so:

- it **outperforms when rates rise** (+11.0bn in 2015–2022, +3.4bn in dev);
- it **gives some back when rates fall** (−5.0bn and −3.0bn);
- it is neutral in flat quarters.

The two largest single-quarter gaps illustrate this:

- **Decision 2021Q4 → realised 2022Q1** (start of the hiking cycle): model −6.09 vs USB
  −10.12, i.e. **+4.03**.
- **Decision 2019Q4 → realised 2020Q1** (COVID rate collapse): model −0.77 vs USB +3.35,
  i.e. **−4.12**. The payer swaps lost value when rates fell.

**Honest reading.** Over 2015–2026, rates rose on net, which flatters a shorter-duration
book. The model was *not* forecasting rates better: F1 does not beat the forward curve, and
the shrinkage weight is 0. Its edge comes from the objective and the constraints:

- it holds the CET1 rate-shock budget at USB's own starting level;
- it fills that budget with hedged MBS carry rather than outright duration.

If rates had fallen steadily over the sample, the return comparison would likely reverse,
while the volatility and capital-shock advantages would remain. That is why we present the
risk reduction, not the return, as the main result.

### 2.5 Robustness: a benchmark with USB's own hedges (M0-H)

M0 has no swaps, because the Call Report does not show which swaps hedge securities. USB's
10-Ks do. We added a second benchmark, **M0-H**: USB's actual book plus its disclosed pay
fixed/receive floating fair-value-hedge swaps, modelled as 5y payer swaps (`USB_PAYFIX` in
`src/backtest.py`; interpolated between reporting dates).

| Year-end | 2014–2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|
| Pay-fixed hedge notional, $bn | 0 | 0.1 | 16.65 | 5.54 | 24.14 | 29.74 |

From 2025 the 10-Qs give quarter-ends ($bn): 2025Q1 28.28, Q2 28.36, Q3 26.61, Q4 25.15;
2026Q1 24.27, Q2 23.27, Q3 25.92.

Up to 2019 USB's fair value hedges covered only its fixed-rate debt, which is outside our
pool. Source: derivatives note of each 10-K (FY2014–FY2025) and 10-Q (2025–2026), SEC EDGAR
XBRL R pages.

| | 2015–2022 M0 | M0-H | Model | Dev M0 | M0-H | Model | Holdout M0 | M0-H | Model |
|---|---|---|---|---|---|---|---|---|---|
| Cumulative P&L | −2.00 | −0.26 | **3.79** | 21.34 | 21.32 | **22.57** | −0.15 | 1.26 | **2.63** |
| Quarterly P&L volatility | 2.70 | 2.55 | **1.83** | 1.80 | **1.35** | 1.36 | 1.08 | 0.72 | **0.65** |
| Worst quarter | −10.12 | −9.31 | **−6.09** | −1.58 | −0.47 | **−0.19** | −1.27 | −0.35 | **+0.50** |
| Max CET1 hit, worst IRRBB shock (bp) | 468 | 453 | **213** | 212 | 169 | 169 | 206 | **171** | 204 |
| Net duration (yrs) | 3.94 | 3.88 | **2.65** | 2.77 | 2.07 | **2.05** | 3.11 | **2.33** | 2.73 |

Block bootstrap, model minus M0-H (90% intervals):

| Window | Cumulative P&L difference | Volatility difference |
|---|---|---|
| 2015–2022 | +4.05 [−7.23, 14.67] | **−0.73 [−1.08, −0.26]** (95%: [−1.14, −0.20]) |
| Dev | +1.25 [−0.50, 2.62] | +0.02 [−0.11, 0.15] |

**Reading.**

- **2015–2022: the risk result holds.** USB hedged almost nothing before 2021, so M0-H is close
  to M0. The model's volatility is still significantly lower, at 90% and at 95%.
- **2022–2025: the risk result disappears.** Once USB's hedges are included, USB's net
  duration, P&L volatility and CET1 hit are the same as the model's (2.07 vs 2.05 years, 1.35
  vs 1.36, 169 vs 169bp). The earlier dev volatility advantage (−0.43) came from the benchmark leaving
  out USB's hedges.
- **The model hedged earlier.** USB built its hedges in 2021 and from 2023, after the hiking
  cycle had started; at end-2022 it had only $5.5bn. The model ran $34bn of payer swaps on
  average already in 2015–2022. This timing explains most of the 2015–2022 gap: a rule that
  holds the rate-shock budget fixed hedges before the shock, not after.
- **Return is not significantly different in any window**, against either benchmark.

## 3. Conclusions for the paper

1. **Model performance vs the bank's assumptions.**
   - *Rates:* our rate forecasts do not improve on the market forward curve the bank already
     uses. Our system therefore keeps the forward curve as its baseline and uses forecasts only
     for scenarios.
   - *Deposits:* our deposit forecasts are better calibrated than USB's own history. They are a
     complement to the regulatory run-off assumption, not a replacement; that assumption
     remains the binding liquidity rule at USB.
2. **Strategy vs the bank's book.** The model differs in four ways:
   - more MBS, hedged with pay-fixed swaps;
   - liquidity from bills rather than borrowing or excess reserves;
   - an LCR close to the floor, with the Level 2 cap forcing enough Level 1 assets;
   - a 4-quarter plan, re-solved and rebalanced every quarter.

   The net effect is a **shorter net duration than USB**.
3. **Performance.**
   - Return is similar or higher in every window, but not significantly.
   - **Volatility, worst quarter and drawdown are lower in every window** against USB's book
     without hedges. Against USB with its disclosed hedges (Section 2.5), the volatility
     reduction is significant only in 2015–2022, before USB hedged; in 2022–2025 the two are
     the same.
   - The worst-case CET1 rate shock is up to 55% smaller.
   - The cost is a thinner cash and LCR cushion, handled by the committed line and the
     execution module at $1–97mn.
4. **The source of the difference is risk positioning, not forecasting skill.** It shows up as
   gains in rising-rate quarters and give-backs in falling-rate quarters.

5. **The v7 layers cost little.** Against the v4/v5 single-period main, the multi-period plan
   with payment nodes changes cumulative P&L by +$0.00bn to −$0.43bn and quarterly
   volatility by at most 0.05, none of it significant.

## 4. Caveats

- M0 is USB's *reported* book run through *our* bucket prices and ledger. Hedges, hedge
  accounting, AFS→HTM transfers and intra-quarter trades are not visible in the Call Report
  data we use, so "USB swaps = 0" means "not modelled", not "USB never hedged". USB did use
  fair-value hedges of AFS securities in 2022–23. Leaving them out overstates M0's rate risk in
  dev. Section 2.5 adds them (benchmark M0-H): the dev volatility advantage then disappears,
  while the 2015–2022 one remains. Notionals are interpolated between reporting dates; the hedges' maturity
  and the portfolio-layer structure are not modelled.
- **LCR disclosure gap (fixed 2026-12-12).** USB's 2023Q3 disclosure is missing from our data. It used to be
  filled by linear interpolation, which used the 2024Q1 disclosure (published May 2024) in the
  2023Q4 and 2024Q1 decisions: a look-ahead. It is now filled by carrying 2023Q2 forward, so a
  decision uses only published disclosures. The 2023Q4 disclosure was added from the original
  PDF. The effect is limited to the LCR of those two decisions; P&L is unchanged to $1mn.
- Average LCRs are our proxy, calibrated to USB's disclosed LCR with a one-quarter lag.
  Before 2022Q3 they use the frozen earliest disclosure. The Level 2 split of HQLA outside the
  pool is calibrated to USB's disclosed Level 2 total. Agency CMOs are assumed to have the same
  Ginnie Mae share as pass-throughs.
- The regime split has few quarters per cell (4–14) and is descriptive only.
- The 2015–2022 window was a pre-registered confirmatory test in v4. The v5 numbers in that
  window are post-hoc (v5 report, Section 6), and so are the v7 numbers. The holdout has only
  3 quarters.
- The day-*n* cash margins are a yardstick, not a regulatory test: they assume USB's worst
  realised quarterly outflow arrives within 90 days.

## 5. Reproduction

```bash
python src/backtest.py oos ; python src/backtest.py dev ; python src/backtest.py holdout
python src/bt_robustness.py dev ; python src/bt_robustness.py oos
python src/usb_vs_model.py
```
