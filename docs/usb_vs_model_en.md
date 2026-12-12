# Our System vs U.S. Bancorp's Existing Practice: Model Performance and Strategy

Date: 2026-12-11. Code: `src/usb_vs_model.py` (uses existing result files only; no model is
re-run). Outputs:

- `results/usb_vs_model_rates.csv`
- `results/usb_vs_model_deposits.csv`
- `results/usb_vs_model_strategy.csv`
- `results/fig_usb_vs_model.png`

**Strategy used.** The strategy layer compares USB with the v7 main configuration,
**VAR-XGB-MP-CF**: a rolling 4-quarter LP with the three constraint layers (cash-flow payment
nodes, regulatory LCR, capital defence). Each quarter it plans four quarters ahead and executes
only the first (see `definitions_and_framework_en.md`, §1 and §6.3). The v4/v5 single-period
main, VAR-XGB, is kept as a frozen reference; §2.1 shows how far the two differ.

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
| **Strategy** | Stable buy-and-hold securities book, large cash buffer, secured borrowing, no hedging of the pool in our data | Re-planned every quarter over four quarters (first quarter executed): more MBS, less cash, T-bills, pay-fixed swaps, a committed line for the payment nodes | Similar or higher return, **significantly lower volatility**, about half the CET1 rate shock, an LCR close to the floor after 2022 |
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
| Cumulative P&L | −2.00 | **3.96** | 21.34 | **22.57** | −0.15 | **2.64** |
| Cumulative NII | **18.03** | 17.04 | 19.43 | **21.83** | 4.31 | **4.70** |
| Quarterly P&L volatility | 2.70 | **1.83** | 1.80 | **1.36** | 1.08 | **0.65** |
| Mean / vol | −0.02 | **0.07** | 0.91 | **1.27** | −0.04 | **1.36** |
| Worst quarter | −10.12 | **−6.09** | −1.58 | **−0.19** | −1.27 | **+0.50** |
| Max drawdown | −20.28 | **−12.84** | −1.58 | **−0.19** | −1.27 | **0.00** |
| Quarters beating USB | — | 60% | — | 62% | — | 3 of 3 |
| Correlation of quarterly P&L with USB | — | 0.92 | — | 0.93 | — | 0.66 |

Block bootstrap of the difference, model minus USB (90% intervals):

| Window | Cumulative P&L difference | Volatility difference |
|---|---|---|
| 2015–2022 | +5.97 [−6.52, 18.07] | **−0.87 [−1.30, −0.27]** |
| Dev | +1.23 [−1.99, 4.12] | **−0.43 [−0.75, −0.09]** |

The same bootstrap against the v4/v5 single-period main (VAR-XGB) shows what the v7 layers
cost:

| Window | Cumulative P&L difference | Volatility difference |
|---|---|---|
| 2015–2022 | −0.54 [−0.98, 0.28] | +0.04 [−0.00, 0.05] |
| Dev | −0.03 [−0.09, 0.01] | +0.005 [+0.001, +0.010] |

The P&L differences are not significant. In dev the volatility is significantly higher, but
only by 0.005 ($5mn a quarter). The multi-period plan and the payment nodes buy path-wise
checks and a 4-quarter forward plan at a cost of at most $0.54bn over 30 quarters.

**The robust difference is risk, not return.**

- The volatility, worst-quarter and drawdown reductions hold in every window.
- The volatility reduction is significant in both long windows.
- The return advantage is positive in every window but not statistically significant.

The model's P&L is highly correlated with USB's (0.92–0.93). It runs the same franchise
balance sheet and changes the *mix* at the margin; it is not a different bank.

### 2.2 Regulatory and capital metrics

| | 2015–2022 USB | Model | Dev USB | Model | Holdout USB | Model |
|---|---|---|---|---|---|---|
| Average LCR | 1.38 | **1.43** | **1.25** | 1.12 | **1.10** | 1.00 |
| Minimum LCR | 1.11 | **1.17** | **1.07** | 1.00 | **1.03** | 1.00 |
| Max CET1 hit, worst IRRBB shock (bp) | 468 | **213** | 212 | **169** | 206 | 204 |
| Minimum CET1 incl. AOCI (%) | 7.02 | **8.09** | 10.83 | 10.75 | 12.09 | **12.34** |
| Minimum CET1 after the worst IRRBB shock (%) | 6.57 | **7.73** | 8.49 | **8.54** | **10.82** | 10.68 |
| Minimum quarter-end reserves | **12.1** | 0.7 | **30.2** | 1.7 | **47.2** | 3.8 |
| Committed line in the plan (average, $bn) | 0 | 8.9 | 0 | 4.0 | 0 | 4.2 |
| Minimum day-1 cash margin ($bn) | 5.5 | **6.4** | **39.3** | 10.0 | **51.5** | 9.3 |
| Minimum day-7 cash margin ($bn) | −1.1 | **−0.4** | **29.0** | −0.4 | **39.5** | −3.6 |
| Minimum day-30 cash margin ($bn) | 25.7 | **32.6** | **50.2** | 40.7 | **64.7** | 62.7 |
| Liquidity execution cost ($mn) | 0 | 118 | 0 | 39 | 0 | 9.9 |

The day-*n* cash margins use one common yardstick for both sides: cash available by day *n*
minus the outflow of USB's worst realised quarter (−4.08% of deposits, spread over the payment
nodes) plus the non-deposit outflows, net of the minimum cash floor. Positive means covered.

The model uses the regulatory room USB leaves unused:

- **USB runs its LCR well above 100%** (1.25 on average in dev). After 2022 the model runs it
  close to the floor (1.12, minimum exactly 1.00), because LCR headroom earns nothing in the
  objective. In 2015–2022 the model's LCR is *higher* than USB's (1.43 vs 1.38): there the
  payment nodes, not the LCR, set the cash level.
- **USB keeps a large cash buffer** (minimum $12–47bn of reserves at quarter end). The model
  keeps very little and relies on the execution ladder: contingent line, then bills, then repo,
  then sales. That costs $118mn over 2015–2022 and left no unresolved shortfall in any window.
- **It meets the payment nodes with little spare cash.** On the common yardstick, USB's day-7
  margin after 2022 is $29–39bn; the model's is about zero (−0.4) in both long windows,
  because the node constraint is built to be just met. In the holdout it is −3.6: the
  yardstick (USB's worst quarter) is harsher there than the model's own F2-based demand, which
  the plan meets in every quarter (all node, LCR, survival and capital slacks are zero). The
  committed line ($4–9bn on average) is what fills the day-1 and day-7 gaps.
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
| Cash + T-bills | 27.6 | 28.8 | **60.1** | 39.4 | **53.3** | 29.3 |
| Agency MBS | 69.5 | **77.7** | 52.7 | **76.8** | 61.6 | **95.6** |
| Secured borrowing | **10.1** | 5.4 | **19.2** | 0.4 | **19.4** | 3.3 |
| Pay-fixed swaps (notional) | 0 | **35.5** | 0 | **38.8** | 0 | **41.7** |
| Duration, gross of swaps (yrs) | 3.9 | 4.3 | 2.8 | 3.8 | 3.1 | 4.2 |
| **Duration, net of swaps (yrs)** | 3.9 | **2.8** | 2.8 | **2.2** | 3.1 | **2.7** |
| Range of net duration (yrs) | 1.0 | 3.1 | 0.7 | 1.3 | 0.4 | 0.4 |
| Turnover (traded securities / pool, per year) | 0.24 | 0.26 | 0.08 | **0.52** | 0.06 | **0.54** |

Five behavioural differences:

1. **Hedged carry instead of unhedged duration.** The model holds *more* MBS than USB, for the
   spread over Treasuries. It then swaps out about half of the rate duration with pay-fixed
   swaps (cap: 50% of 5y + MBS). Net duration ends up 0.4–1.2 years *shorter* than USB's. The
   remaining risk is the MBS–Treasury basis, which is stressed at 54bp.
2. **Bills instead of reserves, and little borrowing.** The model funds liquidity from T-bills
   and reserves rather than borrowing against collateral. After 2022 its secured borrowing is
   almost zero; in the v5 attribution this saved $3.0bn of funding cost in dev, the largest
   single item. In 2015–2022 it borrows more ($5.4bn on average) to meet the payment nodes.
3. **Active, not static.** USB's book changes slowly: net duration moves within a 0.4–1.0-year
   range per window. The model's net duration moves 3.1 years in 2015–2022 and 1.3 years in
   dev, and in dev its turnover is about 6.5× USB's. The 25% quarterly turnover limit and trading costs bound this.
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
| Rising (10 / 4 quarters) | −27.38 | −16.33 | **+11.05** | −1.67 | +1.71 | **+3.38** |
| Flat (14 / 5) | 14.50 | 14.46 | −0.04 | 10.10 | 10.95 | +0.85 |
| Falling (6 / 4) | 10.88 | 5.84 | **−5.04** | 12.91 | 9.92 | **−2.99** |

In the holdout, both quarters with rising rates favour the model (+2.62) and there are no
falling-rate quarters.

**This is the core of the strategy difference.** The model is structurally shorter in net
duration, so:

- it **outperforms when rates rise** (+11.1bn in 2015–2022, +3.4bn in dev);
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
   - an LCR close to the floor after 2022, with cash just meeting the payment nodes;
   - a 4-quarter plan, re-solved and rebalanced every quarter.

   The net effect is a **shorter net duration than USB**.
3. **Performance.**
   - Return is similar or higher in every window, but not significantly.
   - **Volatility, worst quarter and drawdown are lower in every window**, and the volatility
     reduction is significant in both long windows.
   - The worst-case CET1 rate shock is up to 55% smaller.
   - The cost is a thinner cash and LCR cushion, handled by the committed line and the
     execution module at $10–118mn.
4. **The source of the difference is risk positioning, not forecasting skill.** It shows up as
   gains in rising-rate quarters and give-backs in falling-rate quarters.

5. **The v7 layers cost little.** Against the v4/v5 single-period main, the multi-period plan
   with payment nodes changes cumulative P&L by −$0.03bn to −$0.54bn (not significant) and
   quarterly volatility by at most 0.04.

## 4. Caveats

- M0 is USB's *reported* book run through *our* bucket prices and ledger. Hedges, hedge
  accounting, AFS→HTM transfers and intra-quarter trades are not visible in the Call Report
  data we use, so "USB swaps = 0" means "not modelled", not "USB never hedged".
- Average LCRs are our proxy, calibrated to USB's disclosed LCR with a one-quarter lag.
  Before 2022Q3 they use the frozen earliest disclosure.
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
