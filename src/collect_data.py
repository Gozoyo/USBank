"""Collect the peer-bank panel (FDIC BankFind API) and macro series (FRED).

Run:  python src/collect_data.py
Writes data/raw/fdic_panel.csv, data/raw/fdic_institutions.csv, data/raw/fred_*.csv

FDIC BankFind (https://api.fdic.gov/banks) serves Call Report items for every
insured bank, quarterly; dollar amounts are in thousands. No key is needed.
"""
from __future__ import annotations

import io
import json
import sys
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

API = "https://api.fdic.gov/banks"
USB_CERT = 6548          # U.S. Bank National Association
SIZE_FLOOR = 10_000_000  # $10bn in thousands: peer universe = banks that ever crossed it
START = "20050331"

# Balance-sheet items (stocks) and year-to-date income items (flows).
FIELDS = [
    "CERT", "REPDTE", "ASSET", "DEP", "DEPDOM", "DEPUNINS", "DEPINS", "DEPNIDOM",
    "DEPIDOM", "BRO", "COREDEP", "NTRTIME", "CHBAL", "SC", "SCAF", "SCHF", "SCUST",
    "SCMTGBK", "LNLSGR2", "EQTOT", "RBC1RWAJ", "FREPP", "OTHBOR", "OTHBFHLB", "UC",
    "EDEPDOM", "EINTEXP", "INTINC", "ACTEVT",
]
MACRO = {  # FRED id -> meaning
    "FEDFUNDS": "fed funds effective (monthly)",
    "DGS3MO": "3m Treasury",
    "DGS2": "2y Treasury",
    "DGS10": "10y Treasury",
    "VIXCLS": "VIX",
    "DCOILBRENTEU": "Brent",
    "CPIAUCSL": "CPI",
    "UNRATE": "unemployment",
}


def get_json(url: str, tries: int = 4) -> dict:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-client"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # network hiccup: back off and retry
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))
    raise RuntimeError("unreachable")


def fdic_query(endpoint: str, filters: str, fields: list[str], page: int = 10000) -> pd.DataFrame:
    rows, offset = [], 0
    while True:
        q = urllib.parse.urlencode({
            "filters": filters, "fields": ",".join(fields), "limit": page,
            "offset": offset, "format": "json", "sort_by": "CERT", "sort_order": "ASC",
        })
        js = get_json(f"{API}/{endpoint}?{q}")
        batch = [d["data"] for d in js["data"]]
        rows += batch
        total = js["meta"]["total"]
        offset += len(batch)
        if not batch or offset >= total:
            break
    return pd.DataFrame(rows)


USB_EXTRA = ["CERT", "REPDTE", "LNRERES", "RWAJT", "RBCT1C", "RBCT1CER", "SCPLEDGE", "SCMTGBK",
             "SCUST", "SCAF", "SC", "EQCCOMPI", "OTHBFHLB", "UC", "SCGNM", "SCFMN", "SCGTY", "SCCOL"]


def collect_usb_extra() -> None:
    """USBNA-only items for C1/C2: collateral (residential loans, pledged securities), securities
    mix (MBS vs Treasury), risk-weighted assets, CET1 capital and AOCI."""
    d = fdic_query("financials", f"CERT:{USB_CERT} AND REPDTE:[{START} TO 99999999]", USB_EXTRA)
    d.sort_values("REPDTE").to_csv(RAW / "usb_extra.csv", index=False)
    print(f"usb_extra.csv: {len(d)} quarters")


def peer_certs() -> list[int]:
    df = fdic_query("financials", f"ASSET:[{SIZE_FLOOR} TO *] AND REPDTE:[{START} TO 99999999]",
                    ["CERT", "REPDTE"])
    certs = sorted(set(df["CERT"].astype(int)) | {USB_CERT})
    return certs


def collect_fdic() -> None:
    certs = peer_certs()
    print(f"peer universe: {len(certs)} banks that ever had assets >= $10bn since {START}")
    frames = []
    for i in range(0, len(certs), 40):
        chunk = certs[i:i + 40]
        filt = "CERT:(" + " OR ".join(map(str, chunk)) + f") AND REPDTE:[{START} TO 99999999]"
        frames.append(fdic_query("financials", filt, FIELDS))
        print(f"  pulled certs {i + 1}-{i + len(chunk)}")
    panel = pd.concat(frames, ignore_index=True)
    panel.to_csv(RAW / "fdic_panel.csv", index=False)
    print(f"fdic_panel.csv: {len(panel)} bank-quarters")

    inst = []
    for i in range(0, len(certs), 80):
        chunk = certs[i:i + 80]
        inst.append(fdic_query("institutions", "CERT:(" + " OR ".join(map(str, chunk)) + ")",
                               ["CERT", "NAME", "STNAME", "ACTIVE", "ENDEFYMD", "INACTIVE", "CHANGEC1"]))
    pd.concat(inst, ignore_index=True).to_csv(RAW / "fdic_institutions.csv", index=False)


def collect_fred() -> None:
    for sid in MACRO:
        # FRED stalls on some client headers; plain curl is reliable.
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
        out = subprocess.run(["curl", "-s", "-m", "120", url], capture_output=True, check=True)
        df = pd.read_csv(io.BytesIO(out.stdout))
        df.to_csv(RAW / f"fred_{sid}.csv", index=False)
        print(f"fred_{sid}.csv: {len(df)} rows, last {df.iloc[-1, 0]}")


if __name__ == "__main__":
    if "usb_extra" in sys.argv:
        collect_usb_extra()
        sys.exit()
    collect_fdic()
    collect_fred()
