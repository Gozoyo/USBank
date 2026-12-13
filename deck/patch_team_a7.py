import sys, re
from pathlib import Path
src = Path("deck/build_team_deck.py").read_text(encoding="utf-8")
head = src[:src.index("prs = Presentation(sys.argv[1])")]
helpers = src[src.index("def text("):src.index("def chart(")]
ns = {"__file__": str(Path("deck/build_team_deck.py").resolve())}
exec(head, ns); exec(helpers, ns)
from pptx import Presentation
p = "deck/USB_ALM_team_deck_v8.pptx"
prs = Presentation(p); s = prs.slides[34]
M, MAIN = ns["M"], ns["MAIN"]
for sh in list(s.shapes):
    if sh.has_table:
        sh._element.getparent().remove(sh._element)
pct = lambda v: f"{v:.0%}"
est = {w: M[w]["M0"]["avg_lcr"] for w in ("oos", "dev", "holdout")}
mod = {w: M[w][MAIN]["avg_lcr"] for w in ("oos", "dev", "holdout")}
pub = {"dev": 1.12, "holdout": 1.07}
gap = {w: round(est[w] * 100) - round(pub[w] * 100) for w in pub}
rows = [["Average LCR", "USB published", "Our estimate for USB", "Estimate − published", "Model (our proxy)"],
        ["2015Q1–2022Q2", "not disclosed", pct(est["oos"]), "–", pct(mod["oos"])],
        ["2022Q3–2025Q3", pct(pub["dev"]), pct(est["dev"]), f"+{gap['dev']}pp", pct(mod["dev"])],
        ["2025Q4–2026Q2 (3 quarters)", pct(pub["holdout"]), pct(est["holdout"]), f"+{gap['holdout']}pp", pct(mod["holdout"])]]
ns["table"](s, rows, 0.9, 1.85, [3.3, 2.0, 2.3, 2.1, 1.8], row_h=0.55, size=14, hi_rows=())
T, INK, MUTED = ns["TEAL"], ns["INK"], ns["MUTED"]
for i, (big, lab) in enumerate([
        (f"+{gap['dev']}pp", "our estimate above USB's published LCR, 2022–25: it measures the bank at quarter-end against group outflow rates"),
        (f"{pct(mod['dev'])} vs {pct(est['dev'])}", "model vs our estimate for USB, 2022–25: the like-for-like comparison; the model runs at the 100% floor")]):
    x = 0.9 + i * 5.85
    ns["card"](s, x, 4.25, 5.65, 1.25)
    ns["text"](s, big, x + 0.2, 4.38, 5.2, 0.45, size=24, bold=True, color=T)
    ns["text"](s, lab, x + 0.2, 4.85, 5.25, 0.6, size=13, color=INK)
prs.save(p)
print(rows)
