# USB's own hedges, added to the USB benchmark

12 Dec 2026 · For the USBank team · Read-only: no existing file in the repo is changed.

| File | What it is |
|---|---|
| `STORY.md` | This note: the finding in plain words, then a claim-by-claim check |
| `hedges_results.md` | Every number below, written by the script (don't edit by hand) |
| `hedges.py` | The script. It imports `backtest.py` and `alm.py` and reads `results/bt_log_*.csv`. It writes only `hedges_results.md` |
| `usb_hedges.csv` | USB's disclosed pay-fixed swaps, 2014–2026, with the filing each figure comes from |

**Reproduce:** from the repo root, run `python supplement/hedges/hedges.py` (about 20 seconds). Before computing anything new, the script checks that it reproduces your own logged swap P&L, USB's CET1 hits, cumulative P&L, volatility and bootstrap intervals. It stops if any of them differ.

---

## The finding in plain words

Our headline is that the model runs USB's liquid book with clearly less risk than USB did. The reason we give: the model holds more mortgage bonds (MBS) but hedges about half their rate risk with pay-fixed swaps.

The catch is that our USB benchmark (M0) has no swaps at all. Our caveats say this means "not modelled". But USB reports its swaps every year, and from 2021 on it held a lot of exactly this kind of hedge.

USB's pay-fixed swaps hedging its securities, at year-end ($bn):

| 2014–19 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | Jun 2026 | Sep 2026 |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.1 | 16.7 | 5.5 | 24.1 | 29.7 | 25.2 | 23.3 | 25.9 |

We added these to M0, priced exactly as our model prices its own swaps, and reran our own significance test. The script reproduces `bt_robustness.py` exactly. What happens in each window:

- **2015–2022: our claim holds.** USB had almost no such hedges until 2021. The model's volatility is still clearly lower: −0.71, with a 90% interval of [−1.07, −0.26]. Before the hedges were added, it was −0.87.
- **2022–2025: the volatility advantage goes away.** With USB's hedges counted, the difference is −0.11 [−0.26, +0.08], or +0.02 [−0.11, +0.15] if the hedge is drawn as a straight line between year-ends. Neither is significant. In this window:
  - the capital hits are about the same: 167–171bp for USB vs 169bp for the model;
  - USB is slightly *less* rate-sensitive (net duration 2.1 vs 2.2 years);
  - the model still has the better worst quarter (−0.19 vs about −0.5);
  - the return gap (+1.3bn) was not significant before and still isn't.
- **2025Q4–2026Q2 holdout (3 quarters, descriptive only):**
  - USB's volatility falls from 1.08 to 0.73 (model 0.65);
  - its worst quarter improves from −1.27 to −0.36 (model +0.50);
  - its capital hit drops from 206bp to 170bp, below the model's 204bp;
  - its net duration falls from 3.1 to 2.3 years, shorter than the model's 2.7.

  The model still earns more ($2.64bn vs $1.27bn).

**Bottom line.** "The model takes clearly less risk than USB" holds for 2015–2022, when USB didn't hedge its securities. From 2022 on, USB's reported hedges close most of the gap.

A positive way to read this: the model recommends hedged mortgage-bond carry from the start, and that is the kind of position USB's filings show it holding from 2021 on. The model adds most when it holds that position earlier.

**Knock-on effect on the model.** `backtest.run` sets the model's capital-shock budget from USB's *unhedged* exposure at the start of each window. Counting USB's hedge at that date shrinks it:
- from 169bp to at most 144bp in 2022–2025;
- from 204bp to 167bp in the holdout.

The model would then have to hold less risk too. The re-run commands are in `hedges_results.md` table 4. We didn't run them, because our environment lacks xgboost.

---

## Claim-by-claim check

### Claim: "USB swaps = 0"; the model's lower risk comes from hedging USB doesn't do
*(usb_vs_model_en.md §0, §2.1, §2.3 item 1, §2.4, §3, §4; definitions_and_framework_en.md §9)*

**Verdict: partly true.** Right for 2015–2020: essentially no such hedges ($0.1bn at end-2020). Wrong from 2021 on: $5.5–29.7bn at year-ends 2021–2025 and $23–26bn in 2026.

**Basis:**
- No fair value pay-fixed swaps at year-ends 2014–2019. USB did have $4–12bn of *cash flow* pay-fixed swaps, but they hedge floating-rate liabilities, outside our pool, so we left them out.
- USB's accounting note says its fair value hedges cover "available-for-sale investment securities and fixed-rate debt". The pay-fixed side hedges the assets.
- Where a year-end appears in two filings, the figures agree. End-2020 differs by $0.1bn between the two reports.
- Results tables in `hedges_results.md`:
  - table 2: capital hit at each disclosure date;
  - table 3: every window, with the bootstrap;
  - table 4: the capital budget.
- Between disclosure dates the hedge is unknown. We show two versions, carrying the last disclosure forward and a straight line between disclosures, and they agree.

**Sources (all in `usb_hedges.csv`):**
- USB annual reports (10-K Exhibit 13) for 2015, 2016, 2018, 2019, 2020, 2021, 2022, 2023 and 2025;
- 10-Qs for 2Q26 and 3Q26.

All are on SEC EDGAR, USB CIK 36104.

**Suggested changes:**
- Add "USB + disclosed hedges" as a benchmark row in every window.
- Replace "USB swaps = 0 means not modelled" with the disclosed figures.
- Keep "significantly lower volatility" for 2015–2022 only. For 2022–2025, say the risk is similar once USB's hedges are counted.
- Narrow "shorter net duration than USB" to 2015–2021.
- Re-run dev and holdout with the hedged capital budget (table 4).

## What this does and doesn't say

- We describe what the filings show, not why USB did anything. Write "USB reported $25.2bn of pay-fixed fair value hedges", never "USB chose to hedge".
- Hedge figures are for the whole group (U.S. Bancorp); M0 is the bank (U.S. Bank N.A.). Most securities sit in the bank, but it's worth a footnote.
- The overlay uses our 5-year swap pricing. USB's real swaps may differ in maturity. Swap cash isn't routed through the execution module (a small effect).
- This adds USB's hedges on top of the logged results. The proper version is to give M0 the hedge inside `backtest.py` and re-run. That's the team's call.

*AI disclosure: prepared with AI assistance (Claude). Every number comes from `hedges.py` or a cited filing.*
