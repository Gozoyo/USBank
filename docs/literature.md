# Literature notes: deposit-demand forecasting and borrowing data across banks

First search: 2026-12-10. These notes are based only on the abstracts and pages found.
**Check the full text before citing**: one working paper often exists in several versions,
with different titles and dates.

## A. Deposits and rates: why model liability-side behaviour

- **Drechsler, Savov & Schnabl, "Banking on Deposits: Maturity Transformation without
  Interest Rate Risk"** (NBER w24582; JF 2021). With deposit pricing power, banks raise
  deposit rates by less when policy rates rise. This deposit franchise hedges the duration
  risk of their assets.
  → Our deposit beta, and the non-interest-bearing share × rate interaction.
  https://www.nber.org/papers/w24582
- **Drechsler, Savov, Schnabl & Wang, "Deposit franchise runs"** (several versions,
  2023–2025). Rate hikes raise the likelihood of runs. What matters is low-beta uninsured
  deposits, not "uninsured" as such. Banks cannot hedge interest-rate risk and liquidity risk
  at the same time.
  → Our uninsured share × hike interaction, and the point that tails must be borrowed from
  peers.
  https://pages.stern.nyu.edu/pschnabl/research/DSSW.pdf ; original project
  `inputs/papers/drechsler2023_depositfranchiseruns_w31138.pdf`
- **Argyle, Iverson, Kotter, Nadauld & Palmer, "Sticky Deposits, not Depositors"** (NBER
  conference draft, 2024-12). Using tens of millions of accounts, they find that
  dollar-weighted deposit flows respond only weakly to rates.
  → Explains why USB's deposits fluctuate little in normal times and its forecast intervals
  are narrow.
  https://conference.nber.org/conf_papers/f211737/f211737.pdf
- **Li (ECB money-market conference, 2024): deposit "flightiness".** Estimates the
  sensitivity of bank-level deposit flows to deposit rates with instrumental variables, and
  tracks how it changes over time with rolling windows.
  https://ecb.europa.eu/press/conferences/shared/pdf/20241107_money_markets/Li_paper.pdf

## B. The 2023 runs: what peer tails can teach us

- **Cipriani, Eisenbach & Kovner, "Tracing Bank Runs in Real Time"** (FDIC/NY Fed).
  Payment data identify 22 banks that suffered runs in March 2023, far more than the two that
  actually failed. Banks with low capital ratios and high, concentrated uninsured deposits
  were more likely to be run.
  → Supports using the capital ratio and the uninsured share as features, and using 2023Q1
  as a stress test.
  https://fdic.gov/center-financial-research/tracing-bank-runs-real-time.pdf
- **Cookson et al. (2023)** and an NYU working paper. In the weeks of the 2023 failures,
  large banks' deposits grew faster than small banks' (deposits moved from small to large
  banks).
  → As a large bank, USB may actually *receive* deposits in stress. This is a transfer risk:
  peer tails may not apply to USB.
  https://www.law.nyu.edu/sites/default/files/CDR%20deposits.pdf
- **Giuliana, Panfilo & Peltonen, ESRB WP 153.** How euro-area banks' deposit flows and
  deposit rates responded during the hiking cycle, using a difference-in-differences design.
  https://www.esrb.europa.eu/pub/pdf/wp/esrb.wp153.en.pdf
- **NY Fed Staff Report 1175.** Depositor composition determines how banks respond to
  deposit growth and rate changes.
  https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr1175.pdf
- **Call Report uninsured-deposit disclosure.** Banks with assets above $1bn report
  uninsured deposits quarterly; this is the `DEPUNINS` field we use.

## C. Method: one global model vs a model per series

- **Montero-Manso & Hyndman, "Principles and Algorithms for Forecasting Groups of Time
  Series: Locality and Globality"** (IJF 2021, 37(4)). One model shared by all series
  (global) often beats one model per series (local). A global model's complexity does not
  grow with the number of series, and simple global linear models are very competitive.
  → The most direct methodological basis for borrowing data across banks. Our GL/GX vs
  LOCAL comparison tests exactly this.
  https://arxiv.org/abs/2008.00444
- Follow-up work improves global models with clustering or localisation, corresponding to
  our option C (similarity-weighted banks) and option D (global + local correction).
  https://ar5iv.labs.arxiv.org/html/2012.15059
- Standard reference for quantile regression: Koenker (2005), *Quantile Regression*,
  Cambridge University Press (textbook; not checked in this search).

## D. Related literature already in the original project

The original project's `final_project_risk/inputs/papers/` already contains:

- Drechsler 2018 and 2023;
- Feldberg 2023 (LCR and SVB);
- Granja 2024;
- Hanson 2024 (BPEA);
- Halaj 2013 (ECB, optimisation of bank asset allocation);
- Feinstein 2024;
- Fuster 2026;
- Drehmann 2026 (BIS).

## E. F1 rates: industry and academic practice (added 2026-12-11)

- **BCBS (2016), *Interest rate risk in the banking book* (d368), Annex 2.** Six
  standardised rate shock scenarios (parallel up/down, steepener, flattener, short up/down)
  for ΔEVE and ΔNII. USD shocks: parallel 200bp, short 300bp, long 150bp. The 2023/2024
  revision (d578; EU 2024/856) moved to local calibration per currency, rounded to 25bp.
  → `alm.py::irrbb_scenarios`.
  https://www.bis.org/bcbs/publ/d578.pdf ; https://eur-lex.europa.eu/eli/reg_del/2024/856/oj
- **Adrian, Crump & Moench (2013), "Pricing the Term Structure with Linear Regressions"**,
  *Journal of Financial Economics* 110(1). A five-factor arbitrage-free model estimated by
  three-step linear regressions. The New York Fed publishes daily and monthly term premia and
  risk-neutral yields, widely used in policy analysis.
  → F1's TPF model and the backtest's M5.
  https://www.newyorkfed.org/research/staff_reports/sr340.html ;
  https://libertystreeteconomics.newyorkfed.org/2014/05/treasury-term-premia-1961-present/
- **Christensen, Diebold & Rudebusch (2011), "The affine arbitrage-free class of
  Nelson–Siegel term structure models"**, *Journal of Econometrics* 164(1), 4–20. The AFNS
  model imposes no-arbitrage while keeping the NS loading structure. Not implemented in this
  version; listed as an optional extension.
  https://www.nber.org/papers/w13611
- **Diebold & Li (2006)**, *Journal of Econometrics* 130. A dynamic NS model with an AR(1)
  for each factor.
  → F1's AR model (full text not checked in this search).
- **Fed SEP dot-plot median** (FRED `FEDTARMD`). Only year-end values, updated four times a
  year. Avoiding look-ahead would require ALFRED vintages, so it is not used in this version.
  https://fred.stlouisfed.org/data/FEDTARMD
- **Industry ALM practice.** The baseline curve is the market-implied forward curve, with
  shocks or gradual moves layered on top. Examples: the "baseline + shock" structure in
  Oracle OFSAA documentation; USB 10-K Exhibit 13, Table 20.
  https://docs.oracle.com/en/industries/financial-services/ofs-analytical-applications/analytical-applications-infrastructure/812/cferg/standardized-approach-shocks.html

## F. Deposit channel, bank fragility, hedging and liquidity stress testing (2026-12-11, v4)

- **Drechsler, Savov & Schnabl (2017), "The Deposits Channel of Monetary Policy"**, *QJE*
  132(4), 1819–1876. Higher policy rates widen deposit spreads and deposits flow out.
  Checking and savings deposits respond most, and more strongly in concentrated markets.
  → The theoretical basis of RQ2; `rq2_macro.py` tests it with H.8 data.
  https://www.nber.org/papers/w22152
- **Jiang, Matvos, Piskorski & Seru (2023), "Monetary Tightening and U.S. Bank Fragility in
  2023"**, NBER w31048 (later *JFE* 2024). Rate hikes cut the market value of bank assets by
  about $2.2tn, mostly unhedged. The uninsured-deposits-to-assets ratio determines run risk.
  → F2's uninsured-deposit interaction; C2's AOCI/CET1 constraint.
  https://www.nber.org/papers/w31048
- **McPhail, Schnabl & Tuckman, "Do Banks Hedge Using Interest Rate Swaps?"** NBER w31166.
  Swap positions do little to hedge banks' overall interest-rate risk; banks rely mainly on
  the deposit franchise.
  → C2 caps swaps and adds a basis shock.
  https://www.nber.org/papers/w31166
- **12 CFR 252.35 (Regulation YY).** Liquidity stress tests must cover overnight, 30-day,
  90-day and 1-year horizons; the buffer is sized on the 30-day net stressed cash-flow need.
  → The 90-day survival constraint plus the 30-day LCR.
  https://www.ecfr.gov/current/title-12/chapter-II/subchapter-A/part-252/subpart-D
- **Kusy & Ziemba (1986), "A Bank Asset and Liability Management Model"**, *Operations
  Research* 34(3), 356–376. A multi-period stochastic linear program for bank ALM.
  → C2 is a single-period, rolling, scenario-constrained version of it.
  https://ideas.repec.org/a/inm/oropre/v34y1986i3p356-376.html
- **FDIC Supervisory Insights, "Developing Key Assumptions for Analyzing Interest Rate
  Risk".** Betas and decay rates of non-maturity deposits are the hardest and most important
  assumptions.
  https://fdic.gov/bank-examinations/developing-key-assumptions-analysis-interest-rate-risk
