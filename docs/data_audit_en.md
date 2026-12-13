# Data audit

Date: 2026-12-12. Every raw input of the system was checked for coverage, gaps, identities,
units and look-ahead. Each finding has an outcome: **fixed**, **tested** (sensitivity run) or
**disclosed** (caveat only).

## 1. What is used

| Source | File | Coverage | Used in |
|---|---|---|---|
| FDIC BankFind (Call Reports), 318 banks that ever had assets ≥ $10bn | `fdic_panel.csv` | 2005Q1–2026Q3, 20,636 bank-quarters, no duplicates | F2 peer panel, C1 |
| FDIC, USB National Association only (CERT 6548) | `usb_extra.csv` | 2005Q1–2026Q3, 87 quarters, complete | C1/C2: collateral, RWA, CET1, AOCI, MBS issuer split |
| USB public LCR disclosures (holding company, quarterly averages) | `usb_lcr_rows.csv` | 2022Q3–2026Q3, 16 of 17 quarters (2023Q3 missing) | C2 layers ① and ② |
| FRED: Treasury curve 1m–30y, fed funds, IOER/IORB, 30y mortgage rate, CPI, unemployment, VIX, Brent | `fred_*.csv` | from 1954–2008 to Dec 2026 | F1, F2 features, C2 yields and funding |
| FRED H.8 deposits, monetary base, BAA spread, GDP | `fred_*.csv` | 1973– | v4 long-history test only |
| NY Fed ACM term premium | `acm_term_premium.xls` | 1961– | F1 comparator |

## 2. Checks that passed

| Check | Result |
|---|---|
| USB quarters in the panel | 87 of 87, no duplicates |
| Units | FDIC in $ thousands, converted to $bn once in `usb_sheet` |
| Securities | AFS ≤ total securities in every quarter; pledged ≤ total securities |
| MBS issuer split | Ginnie Mae + Fannie/Freddie = agency pass-throughs exactly (max error 0) |
| LCR disclosure identities | HQLA = L1 + L2A + L2B (±$1mn); total outflow = rows 5+9+13+14+17+18 (±$2mn); NCO = 85% × row 32 (±$1mn); LCR = HQLA / NCO (±0.09pp) |
| LCR deposit base vs Call Report deposits | ratio 0.91–1.08, hence rates per $ of deposits rather than dollars |
| Earlier PDF extraction vs current file | identical on every overlapping quarter (max difference 0) |
| FRED gaps | only weekends and holidays (≤ 3 days); IOER ends 2021-07-28, IORB starts 2021-07-29 |
| CET1 | missing before 2014 only; every backtest window starts 2015Q1 or later |
| Information timing in C2 | realised rates, net funding and equity enter only the ledger after the LP is solved (`backtest.py`) |

## 3. Findings

| # | Finding | Size | Outcome |
|---|---|---|---|
| 1 | 2023Q3 LCR disclosure missing; linear interpolation used the 2024Q1 disclosure (published May 2024) in the 2023Q4 and 2024Q1 decisions | 2 decisions | **Fixed**: carried forward from 2023Q2; 2023Q4 added from the PDF. P&L unchanged |
| 2 | LCR omitted the Level 2 cap and treated Ginnie Mae MBS as Level 2A | all quarters | **Fixed** (2026-12-12): 2015–22 P&L 3.96 → 3.79 |
| 3 | Our LCR for USB's own book (bank, quarter-end) is above USB's disclosed LCR (holding company, quarterly average): mean +0.13, correlation 0.43, 2022Q3–2025Q3 | level bias | **Tested**: with LCR_min = 110% or 120% the main strategy stays feasible in every quarter and P&L changes by at most −$0.09bn |
| 4 | Before 2022Q3 there is no disclosure; the 2022Q3 rates are used (parameter look-ahead) | 2015–22 | **Tested** in v5: rates × 0.8 / × 1.2 / 2022–25 average change 2015–22 P&L by −0.05 to +0.17, volatility difference unchanged |
| 5 | USB's hedges are not in the Call Report | M0 understates USB's hedging | **Fixed** by the M0-H benchmark (10-K/10-Q notionals) |
| 6 | USB's HTM book is zero 2019Q4–2020Q4 (reclassified to AFS) | 5 quarters | handled: no HQLA outside the pool in those quarters |
| 7 | The MBS bucket includes non-agency MBS (total MBS minus agency pass-throughs and CMOs) | 1.5% of MBS on average since 2015, at most 14.8% (pre-2015) | **Disclosed**: small; the LCR calibration absorbs it at t−1 |
| 8 | USB's Treasury holdings are split 1/3 2y, 2/3 5y | assumption | **Disclosed** |
| 9 | Data are today's revised vintages, not as first published | Call Report amendments, CPI revisions | **Disclosed**: Treasury yields are not revised |
| 10 | Peer panel has zero-deposit, negative-equity or negative-securities rows (247 / 6 / 3) | < 1.5% of rows | handled in F2 (targets ≤ −80% dropped; only large peers used for fitting) |
| 11 | Deposit jumps from mergers (USB 2008Q4, 2023Q2 Union Bank +16.4%) | 1,251 flagged bank-quarters | growth set to missing in `build_panel.py` (not deposit behaviour); in C1 they are exogenous funding |
| 12 | The yardstick "worst USB quarter" (−4.08%, 2022Q4) is used for 2015–22 node margins | evaluation only | **Disclosed**: not a decision input |

## 4. Follow-up (2026-12-13): one clock

The F2 model-comparison script used a different information clock from the rest of the system
(forecast issued a month into the next quarter). It now uses the system's end-of-quarter clock:
training targets ≤ t−1, and CPI and unemployment lagged one month. Periods, cutoffs and missing
data are documented in [timeline_en.md](timeline_en.md) and tested by `tests/test_timeline.py`.

## 5. Bottom line

No realised outcome enters a C2 decision. The remaining issues are parameter-level (frozen
pre-2022 LCR rates, LCR proxy level, data vintages) and were either tested or disclosed. None
changes the conclusions.

Sensitivity runs for finding 3: `results/runs/bt_log_{oos,dev,holdout}_lcr_min1.1.csv` and
`..._lcr_min1.2.csv`.
