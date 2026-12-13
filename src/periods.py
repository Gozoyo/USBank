"""One timeline for the whole project: every date range and information cutoff comes from here.

Convention (all modules): the system decides at the END of decision quarter t.
  - Market data (Treasury yields, fed funds, VIX, oil) are known through the last day of t.
  - Monthly releases with a lag (CPI, unemployment) are known through the SECOND month of t.
  - USB's own balance sheet at t is known (it is USB's treasury deciding).
  - Peer-bank Call Reports are known through quarter t-1 (filed about 30 days after quarter end).
  - USB's LCR disclosure is known through quarter t-1 (published with the 10-Q).
  - The deposit-growth target of quarter q (growth from q-1 to q) is observable once the
    quarter-q Call Report is out, so a decision at t trains F2 on targets <= t-1.
F2 forecasts the target quarter t+1, the quarter the decision is held through.

Evaluation periods are named by role, in decision quarters. Each forecast inside them is made
with models refitted on information available at that decision (rolling origin), so every
period is out-of-sample for its own forecasts. The periods differ in how much they influenced
design choices, which `status` states.
See docs/timeline_en.md.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Period:
    key: str        # internal key, used in result file names (bt_log_<key>.csv)
    label: str      # name used in documents, tables and slides
    start: str      # first decision quarter
    end: str        # last decision quarter
    role: str
    status: str

    @property
    def span(self) -> str:
        return f"{self.start}–{self.end}" if self.start != self.end else self.start

    @property
    def n(self) -> int:
        return (pd.Period(self.end, "Q") - pd.Period(self.start, "Q")).n + 1

    @property
    def targets(self) -> tuple[str, str]:
        """Deposit-growth target quarters forecast by F2 in this period (decision + 1)."""
        return next_q(self.start), next_q(self.end)


def next_q(q: str, k: int = 1) -> str:
    return str(pd.Period(q, "Q") + k)


def prev_q(q: str, k: int = 1) -> str:
    return str(pd.Period(q, "Q") - k)


PERIODS = {
    "oos": Period("oos", "Test A (back-test)", "2015Q1", "2022Q2", "test",
                  "Pre-registered as the strict out-of-sample test in v4. Its result motivated the v5 "
                  "changes, so later versions evaluated on it are post-hoc."),
    "dev": Period("dev", "Validation", "2022Q3", "2025Q3", "validation",
                  "Design choices of v5-v7 (execution, payment nodes, multi-period LP, LCR rules) "
                  "were made with these results in view."),
    "holdout": Period("holdout", "Test B (holdout)", "2025Q4", "2026Q2", "test",
                      "F1 and F2 frozen at the end of 2025Q4. First evaluated in v3; later design "
                      "choices were made after it had been seen."),
    "forward": Period("forward", "Forward test", "2026Q3", "2026Q3", "live test",
                      "Decision recorded before its outcome exists; outcome needs the 2026Q4 Call "
                      "Report (about end of January 2027). The only clean test."),
}
ORDER = ["oos", "dev", "holdout", "forward"]
BACKTEST = ["oos", "dev", "holdout"]           # periods with realised outcomes


def label(key: str, years: bool = True) -> str:
    """'Test A (back-test) 2015–22' style label for tables and slides."""
    p = PERIODS[key]
    if not years:
        return p.label
    y0, y1 = p.start[:4], p.end[:4]
    return f"{p.label} {y0}–{y1[2:]}" if y0 != y1 else f"{p.label} {y0}"


# ---- information cutoffs
FREEZE_Q = "2025Q4"                  # decision quarter at whose end the holdout models are frozen
F1_FREEZE_MONTH = str(pd.Period(FREEZE_Q, "Q").asfreq("M", "end"))   # 2025-12


def f2_last_target(decision_q: str) -> str:
    """Last deposit-growth target an F2 model may train on at the end of decision quarter t."""
    return prev_q(decision_q)


F2_FREEZE_TARGET = f2_last_target(FREEZE_Q)        # 2025Q3


def f2_train_cutoff(target_q: str, mode: str = "dev") -> str:
    """Last training target for the F2 model that forecasts `target_q`.
    Dev: refitted once a year, at the first decision of the year (end of Q4 of the previous
    year), so it trains on targets through Q3 of the previous year. Holdout: frozen."""
    if mode == "holdout":
        return F2_FREEZE_TARGET
    return f2_last_target(prev_q(f"{target_q[:4]}Q1"))

# ---- forecast-evaluation windows of F1 and F2 (model selection)
F1_EVAL = ("2010-01", F1_FREEZE_MONTH)            # monthly targets, rolling origins
F1_HOLD_LAST = "2026-11"                          # last month with a realised curve
F2_EVAL = ("2015Q1", PERIODS["dev"].targets[1])   # targets 2015Q1..2025Q4 = decisions 2014Q4..2025Q3
F2_HOLD = PERIODS["holdout"].targets                                # targets 2026Q1..2026Q3

# ---- data coverage (first period of each source as used)
DATA_START = {"fdic": "2005Q1", "usb_lcr": "2022Q3", "cet1": "2014Q1"}
MISSING = {"usb_lcr": ["2023Q3"]}                   # disclosure not available: last one carried forward


if __name__ == "__main__":
    for k in ORDER:
        p = PERIODS[k]
        print(f"{p.label:20s} {p.span:15s} {p.n:3d} decisions  targets {p.targets[0]}..{p.targets[1]}  [{p.role}]")
    print("holdout freeze:", FREEZE_Q, "| F1 data through", F1_FREEZE_MONTH, "| F2 targets through", F2_FREEZE_TARGET)
    print("F1 evaluation", F1_EVAL, "| F2 evaluation", F2_EVAL, "| F2 holdout", F2_HOLD)
