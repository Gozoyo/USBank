"""Build the modelling panel: one row per bank-quarter t, target = deposit growth t -> t+1.

Run:  python src/build_panel.py      (after collect_data.py)
Writes data/processed/panel.csv and data/processed/panel_notes.json

Information set (src/periods.py): the forecast is made at the end of quarter t. Market
series (yields, fed funds, VIX, oil) are quarter-t averages; CPI and unemployment, released
the month after, use months up to the second month of t. Bank features are from the quarter-t
Call Report: for USB this is its own balance sheet; peer rows enter training only once their
target is observable (targets <= t-1, see f2_conditional.py).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)
USB_CERT = 6548
MNA_JUMP = 15.0  # % quarterly deposit growth above which we treat the quarter as M&A
COVID_QTRS = {"2020Q1", "2020Q2"}  # system-wide deposit surge: keep large jumps here
PUB_LAG_1M = {"CPIAUCSL", "UNRATE"}  # monthly releases published in the next month (src/periods.py)


def load_macro() -> pd.DataFrame:
    """Quarterly macro features from the FRED files."""
    def q(sid: str, how: str = "mean") -> pd.Series:
        df = pd.read_csv(RAW / f"fred_{sid}.csv")
        df.columns = ["date", sid]
        df["date"] = pd.to_datetime(df["date"])
        df[sid] = pd.to_numeric(df[sid], errors="coerce")
        s = df.set_index("date")[sid].dropna()
        if sid in PUB_LAG_1M:   # released in the following month: at quarter-end only months 1-2 are out
            s = s.shift(1)
        g = s.groupby(s.index.to_period("Q"))
        return g.mean() if how == "mean" else g.last()

    m = pd.DataFrame({
        "ff": q("FEDFUNDS"), "t3m": q("DGS3MO"), "t2y": q("DGS2"), "t10y": q("DGS10"),
        "vix": q("VIXCLS"), "brent": q("DCOILBRENTEU"), "cpi": q("CPIAUCSL", "last"),
        "unrate": q("UNRATE"),
    })
    m["d_ff"] = m["ff"].diff()
    m["d_t10y"] = m["t10y"].diff()
    m["slope"] = m["t10y"] - m["t2y"]
    m["brent_chg"] = np.log(m["brent"]).diff() * 100
    m["cpi_yoy"] = (m["cpi"] / m["cpi"].shift(4) - 1) * 100
    m["ff_cum4"] = m["ff"] - m["ff"].shift(4)   # tightening over the past year
    m = m.drop(columns=["brent", "cpi"])
    m.index = m.index.astype(str)
    return m


def build() -> None:
    p = pd.read_csv(RAW / "fdic_panel.csv")
    p["date"] = pd.to_datetime(p["REPDTE"].astype(str))
    p["qtr"] = p["date"].dt.to_period("Q").astype(str)
    p = p.sort_values(["CERT", "date"]).drop_duplicates(["CERT", "qtr"])

    # Year-to-date income items -> quarterly flows.
    p["year"] = p["date"].dt.year
    for c in ["EDEPDOM", "EINTEXP", "INTINC"]:
        p[c + "_q"] = p.groupby(["CERT", "year"])[c].diff().fillna(p[c])

    a, d = p["ASSET"], p["DEP"]
    f = pd.DataFrame({"CERT": p["CERT"], "qtr": p["qtr"], "date": p["date"]})
    f["log_assets"] = np.log(a)
    f["unins_sh"] = p["DEPUNINS"] / p["DEPDOM"]
    f["nib_sh"] = p["DEPNIDOM"] / p["DEPDOM"]
    f["brok_sh"] = p["BRO"] / d
    f["time_sh"] = p["NTRTIME"] / d
    f["core_sh"] = p["COREDEP"] / d
    f["cash_ta"] = p["CHBAL"] / a
    f["sec_ta"] = p["SC"] / a
    f["afs_sh"] = p["SCAF"] / p["SC"].replace(0, np.nan)
    f["ust_ta"] = p["SCUST"] / a
    f["mbs_ta"] = p["SCMTGBK"] / a
    f["ltd"] = p["LNLSGR2"] / d
    f["eq_ta"] = p["EQTOT"] / a
    f["t1_ratio"] = p["RBC1RWAJ"]
    f["borr_ta"] = (p["OTHBOR"].fillna(0) + p["FREPP"].fillna(0)) / a
    f["fhlb_ta"] = p["OTHBFHLB"] / a
    f["unused_ta"] = p["UC"] / a
    f["dep_cost"] = p["EDEPDOM_q"] * 4 / p["DEPIDOM"].replace(0, np.nan) * 100  # % annualised
    f["dep"] = d

    # Growth: log change in total deposits, %.
    f["g"] = f.groupby("CERT")["dep"].transform(lambda s: np.log(s).diff() * 100)
    # Only consecutive quarters count (a bank can drop out and come back).
    gap = f.groupby("CERT")["date"].diff().dt.days
    f.loc[gap > 100, "g"] = np.nan
    f["mna"] = (f["g"] > MNA_JUMP) & ~f["qtr"].isin(COVID_QTRS)
    f.loc[f["mna"], "g"] = np.nan          # merger jumps are not deposit behaviour

    f["g_lag1"] = f["g"]                     # growth into t (known at t)
    f["g_lag2"] = f.groupby("CERT")["g"].shift(1)
    f["d_dep_cost"] = f.groupby("CERT")["dep_cost"].diff()
    f["y"] = f.groupby("CERT")["g"].shift(-1)  # target: growth t -> t+1
    f["target_qtr"] = f.groupby("CERT")["qtr"].shift(-1)

    m = load_macro()
    f = f.join(m, on="qtr")
    # Exposure x rate interactions (what the cross-section is for).
    f["unins_x_dff"] = f["unins_sh"] * f["d_ff"]
    f["unins_x_cum"] = f["unins_sh"] * f["ff_cum4"]
    f["nib_x_cum"] = f["nib_sh"] * f["ff_cum4"]
    f["sec_x_dt10"] = f["sec_ta"] * f["d_t10y"]

    f = f.replace([np.inf, -np.inf], np.nan)
    f["is_usb"] = (f["CERT"] == USB_CERT).astype(int)
    f.to_csv(OUT / "panel.csv", index=False)

    notes = {
        "rows": int(len(f)),
        "rows_with_target": int(f["y"].notna().sum()),
        "banks": int(f["CERT"].nunique()),
        "mna_flags": int(f["mna"].sum()),
        "usb_mna_quarters": f.loc[(f.is_usb == 1) & f.mna, "qtr"].tolist(),
        "first_qtr": f["qtr"].min(), "last_qtr": f["qtr"].max(),
    }
    (OUT / "panel_notes.json").write_text(json.dumps(notes, indent=2))
    print(json.dumps(notes, indent=2))


if __name__ == "__main__":
    build()
