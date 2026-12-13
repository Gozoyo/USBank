# How our LCR treats USB and the model

12 Dec 2026 · For the USBank team · Read-only: no existing file in the repo is changed.

| File | What it is |
|---|---|
| `STORY.md` | This note: the findings in plain words, then a claim-by-claim check |
| `lcr_results.md` | Every number below, written by the script (don't edit by hand) |
| `lcr.py` | The script. It imports `backtest.py` and `alm.py` and reads `results/bt_log_*.csv` and `data/raw/usb_lcr_rows.csv`. It writes only `lcr_results.md` |
| `usb_afs_mbs_mix.csv` | USB's available-for-sale MBS by issuer, from the USBNA Call Reports (Schedule RC-B), 4Q25–3Q26, with page references |

**Reproduce:** from the repo root, run `python supplement/lcr/lcr.py` (a few seconds). Before computing anything new, the script checks that it reproduces USB's logged LCR exactly, and that every model quarter's logged LCR falls inside the recomputed range.

---

## The findings in plain words

The LCR (liquidity coverage ratio) asks whether a bank holds enough easy-to-sell assets to survive 30 days of stress. Our model treats it as a hard constraint: at least 100%. We checked how our version is built, against USB's published numbers and the rule text (12 CFR 249).

**1. Our "USB LCR" is an estimate that runs above USB's published one.**
The paper says USB "runs its LCR well above 100% (1.25 on average in dev)". But 1.25 is our proxy for USB. USB's published average over the same quarters is 1.12 in dev and 1.07 in the holdout. Our model's own proxy LCR in dev (1.12) is about the same as USB's *real* one. The comparison of our USB proxy with our model proxy is like for like, and that part is fine. It's statements about USB's *actual* LCR that need the published number.

Why the proxy runs high. These are contributors; we haven't split the gap between them:
- **It mixes two entities.** It counts the bank's (USBNA's) own liquid assets against the group's (U.S. Bancorp's) outflow rates. The group figure deliberately leaves out the bank's *excess* liquid assets (disclosure footnote 3; 12 CFR 249.22(b)(3)).
- **A floor at zero.** In 6 of 16 quarters the bank's own pool already exceeded what the group counts. When that happens, `backtest.calibration` floors "liquid assets outside the pool" at zero, and the proxy for USB ends up above its published figure.
- **Timing and scaling.** The proxy uses quarter-end balances; the published LCR is a daily average. Outside-pool liquid assets are scaled by HTM securities.

**2. Our LCR has no cap on Level 2 assets, but the rule does.**
Under 12 CFR 249.21(d), Level 2 assets (such as Fannie Mae and Freddie Mac mortgage bonds) count only up to 0.6667 × Level 1, which is 40% of the total. Our LCR (`alm.lcr` and the LP's LCR row) has no cap, and it counts *all* agency MBS as Level 2A at 85%.

Our model's strategy is lots of MBS and little cash, so the cap matters. If all its MBS are Level 2A, as our code assumes, then with the cap:

| Window | Model's LCR as logged | With the cap |
|---|---|---|
| 2022–2025 | 1.12 on average | about 0.89, below 100% in 9 of 13 quarters |
| Holdout | 1.00 every quarter | about 0.53, below 100% in all 3 |

USB's own book (M0) is barely affected after 2022. In 2015–2022 it would dip below 100% in 3 of 30 quarters.

**3. But Ginnie Mae bonds are Level 1, and most of USB's MBS are Ginnie Mae.**
Ginnie Mae MBS are backed by the full faith and credit of the U.S. government, so they count in full and aren't capped (249.20(a)(4)). From the Call Reports, 64–66% of USBNA's available-for-sale MBS are Ginnie Mae pass-throughs. The share is up to 88% if the agency CMOs are also Ginnie-backed; the Call Report doesn't say.

So our code is wrong in two directions that offset each other:
- **No cap:** this flatters the model's LCR.
- **Ginnie Mae counted at 85%:** this understates the LCR of any book holding Ginnie Mae bonds.

The net effect depends on which MBS the model holds, and the model's MBS bucket has no issuer.
- At USB's observed mix (64% Ginnie Mae), the capped LCR stays above 100% in every quarter, for the model and for USB.
- The model needs a Ginnie Mae share of at least 38% (holdout), 32% (2022–2025) or 26% (2015–2022) to stay above 100%.

**4. Our USB benchmark splits USB's securities differently from the Call Report.**
`backtest.m0_holdings` splits USB's available-for-sale securities using the *whole-portfolio* mortgage share, which includes held-to-maturity securities.
- At 2025Q4, that gives M0 $61bn of MBS. The Call Report shows $38.5bn.
- Everything else, including agency debt, municipals and asset-backed securities (which aren't all Level 1), lands in M0's "Treasuries" bucket at 100%, or in "MBS" at 85%.

This affects M0's LCR and its rate risk. We only have the Call Report breakdown for 4Q25–3Q26.

**What this means for the paper.**
- The LCR result is safe *if* the model's MBS are mostly Ginnie Mae, as USB's are.
- But the code doesn't know that. The honest fixes are:
  - split the MBS bucket into Ginnie Mae (Level 1) and Fannie/Freddie (Level 2A);
  - add the Level 2 cap to the LP. It's linear, so it's easy: 0.85 × Level 2A ≤ 0.6667 × Level 1.
- Then re-run. If Ginnie Mae and Fannie/Freddie yields differ, the model's return may change too.
- Until then, say "LCR computed without the Level 2 cap, with all agency MBS as Level 2A" wherever the LCR result appears.

---

## Claim-by-claim check

### Claim 1: "USB runs its LCR well above 100% (1.25 on average in dev)"; the model "uses the regulatory room USB leaves unused"
*(usb_vs_model_en.md §2.2, lines 154–155 and 172–175)*

**Verdict: partly true.** Above 100%, yes. But 1.25 is our proxy; USB's published averages are 1.12 (dev) and 1.07 (holdout).
**Basis:** `lcr_results.md` tables 1a–1b. The published figures are from `data/raw/usb_lcr_rows.csv`, the file the code already reads.
**Suggested change:** show the published LCR next to the proxy, and reword along the lines of: "on published figures USB ran 106–109% from 2024; the model holds its proxy LCR at the 100% floor."

### Claim 2: The LCR row uses "rule weights" (definitions_and_framework_en.md §2 line 88, §4 line 278, §8 line 427)

**Verdict: incomplete.** The haircuts are right (Level 1 at 100%, Level 2A at 85%). But the Level 2 cap in 249.21(d) is missing, and Ginnie Mae MBS, which are Level 1, are counted as Level 2A.
**Basis:** `lcr_results.md` tables 3a–3b. Rule text: 12 CFR 249.20(a)(4), 249.20(b)(1) and 249.21(a)–(d), in `inputs/regulations/ecfr_12cfr249_2026-12-01.txt` in our workspace (eCFR, 1 Dec 2026).
**Suggested change:** split the MBS bucket by issuer, add the cap to the LP, and re-run. Until then, state the simplification wherever the LCR result appears.

### Claim 3: M0 is "USB's reported cash, AFS securities and secured borrowing" (usb_vs_model_en.md, lines 23–25)

**Verdict: true for the totals.** The split inside AFS doesn't match the Call Report: MBS $61bn vs $38.5bn at 2025Q4.
**Basis:** `lcr_results.md` table 2; `usb_afs_mbs_mix.csv` (Call Report Schedule RC-B items 4.a–4.c, fair value).
**Suggested change:** split M0 using the AFS lines of Schedule RC-B (Treasuries, agency debt, Ginnie Mae, Fannie/Freddie, CMOs, other) rather than the whole-portfolio mortgage share. For a quarterly series, `data/raw/fdic_fin_fields.yaml` lists BankFind fields `SCGTY` (Ginnie Mae residential), `SCFMN` (Fannie/Freddie residential) and `SCCOL` (agency CMOs). Check whether they cover AFS only or AFS and HTM combined before using them.

## What this does and doesn't say

- The capped figures are **upper bounds**. The rule subtracts the larger of two excess amounts, and we only compute one (the "unadjusted excess"; the "adjusted" one involves unwinding short-term secured transactions). We also count liquid assets outside the pool as Level 1, which is the most favourable case.
- Pledged securities aren't logged by bucket, so for the model we take the worse of two extremes: all pledges from Level 1, or all from MBS. In these results the two give the same averages to two decimals.
- USB's Ginnie Mae share is only known for 4Q25–3Q26. Applying it to earlier quarters, or to the model, is an assumption, and it's labelled as one.
- This is our reading of the rule text, not a regulator's opinion.

*AI disclosure: prepared with AI assistance (Claude). Every number comes from `lcr.py` or a cited filing or rule.*
