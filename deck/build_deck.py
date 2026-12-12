"""Build the project deck from deck/deck_data.json, with native (editable) PowerPoint charts.
Run:  python deck/deck_data.py && python deck/build_deck.py   ->  deck/USB_ALM_deck.pptx"""
import json
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
D = json.loads((HERE / "deck_data.json").read_text())
MAIN = "VAR-XGB-MP-CF"

rgb = RGBColor.from_string
INK, NAVY, MUTED, GRID, TINT, WHITE = rgb("1B2A2F"), rgb("0B2E33"), rgb("5B6B70"), rgb("DDE5E4"), rgb("EEF4F3"), rgb("FFFFFF")
PALE = rgb("9FB8B4")
MODEL, USB, USBH, RED = rgb("008F7A"), rgb("6B5BD2"), rgb("B8740F"), rgb("C0392B")   # palette validated (dataviz)
HEAD, BODY = "Cambria", "Calibri"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
N = {"n": 0}


# ------------------------------------------------------------------ primitives
def text(s, content, x, y, w, h, size=14, color=INK, bold=False, italic=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, font=BODY):
    """content: a string, or a list of (text, {color, bold, size}) runs."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    runs = content if isinstance(content, list) else [(content, {})]
    for t, o in runs:
        r = p.add_run()
        r.text = t
        f = r.font
        f.name, f.size = font, Pt(o.get("size", size))
        f.bold, f.italic = o.get("bold", bold), italic
        f.color.rgb = o.get("color", color)
    return tb


def bullets(s, items, x, y, w, h, size=15, color=INK):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, t in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(9)
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(Inches(0.22)))
        pPr.set("indent", str(-Inches(0.22)))
        bf = etree.SubElement(pPr, qn("a:buFont")); bf.set("typeface", "Arial")
        bc = etree.SubElement(pPr, qn("a:buChar")); bc.set("char", "•")
        r = p.add_run(); r.text = t
        r.font.name, r.font.size, r.font.color.rgb = BODY, Pt(size), color
    return tb


def box(s, x, y, w, h, fill=TINT, shape=MSO_SHAPE.ROUNDED_RECTANGLE, line=None):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = 0.05
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line; sh.line.width = Pt(1)
    sh.shadow.inherit = False
    sh.text_frame.text = ""
    return sh


def slide(title, sub=None, notes=None, dark=False):
    s = prs.slides.add_slide(BLANK)
    N["n"] += 1
    if dark:
        bg = s.background.fill; bg.solid(); bg.fore_color.rgb = NAVY
    else:
        text(s, title, 0.6, 0.35, 12.1, 0.75, size=30, bold=True, color=NAVY, font=HEAD, anchor=MSO_ANCHOR.MIDDLE)
        if sub:
            text(s, sub, 0.6, 1.1, 12.1, 0.45, size=16, color=MUTED)
        text(s, "MATH 583 · U.S. Bancorp ALM", 0.6, 7.02, 6, 0.3, size=10, color=MUTED)
        text(s, str(N["n"]), 12.2, 7.02, 0.53, 0.3, size=10, color=MUTED, align=PP_ALIGN.RIGHT)
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    return s


def stat(s, x, y, w, big, label, color=MODEL, h=2.1):
    box(s, x, y, w, h)
    small = h < 1.8
    bh = 0.7 if small else 0.95
    text(s, big, x + 0.3, y + 0.15 if small else y + 0.22, w - 0.6, bh, size=36 if small else 44, bold=True, color=color, font=HEAD)
    ly = y + (0.85 if small else 1.2)
    text(s, label, x + 0.3, ly, w - 0.6, max(h - (ly - y) - 0.1, 0.3), size=13 if small else 14)


def note(s, t, y=6.45):
    text(s, t, 0.6, y, 12.1, 0.45, size=12, color=MUTED, italic=True)


def table(s, rows, x, y, w, col_w, row_h=0.5, size=12, bold_cells=()):
    shp = s.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(row_h * len(rows)))
    tbl = shp.table
    tbl.first_row = True
    tbl.horz_banding = False
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, r in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, v in enumerate(r):
            c = tbl.cell(i, j)
            c.fill.solid(); c.fill.fore_color.rgb = NAVY if i == 0 else (WHITE if i % 2 else TINT)
            c.margin_left = c.margin_right = Inches(0.08)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]; p.text = ""
            run = p.add_run(); run.text = str(v)
            hi = (i, j) in bold_cells
            run.font.name, run.font.size = BODY, Pt(size)
            run.font.bold = i == 0 or hi
            run.font.color.rgb = WHITE if i == 0 else (MODEL if hi else INK)
    return tbl


def chart(s, kind, cats, series, x, y, w, h, colors, labels=False, fmt="0.0", legend=True, ymin=None, ymax=None,
          yfmt=None, title=None, gap=60, skip=None, cat_size=11, reverse=False):
    cd = CategoryChartData()
    cd.categories = cats
    for nm, vals in series:
        cd.add_series(nm, vals)
    ch = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    ch.font.name, ch.font.size, ch.font.color.rgb = BODY, Pt(11), MUTED
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(12)
    ch.has_title = bool(title)
    if title:
        ch.chart_title.text_frame.text = title
        f = ch.chart_title.text_frame.paragraphs[0].runs[0].font
        f.size, f.bold, f.color.rgb, f.name = Pt(12), False, MUTED, BODY
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = GRID
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.font.size = Pt(11)
    if yfmt:
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = yfmt, False
    if ymin is not None:
        va.minimum_scale = ymin
    if ymax is not None:
        va.maximum_scale = ymax
    ca.format.line.color.rgb = GRID
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.tick_labels.font.size = Pt(cat_size)
    ca.has_major_gridlines = False
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW     # labels below the plot, not on the zero line
    if reverse:
        ca.reverse_order = True
    if skip:
        ax = ca._element
        nm = ax.find(qn("c:noMultiLvlLbl"))
        for tag in ("c:tickLblSkip", "c:tickMarkSkip"):
            e = etree.Element(qn(tag)); e.set("val", str(skip))
            nm.addprevious(e) if nm is not None else ax.append(e)
    plot = ch.plots[0]
    is_line = kind in (XL_CHART_TYPE.LINE,)
    if not is_line:
        plot.gap_width = gap
        plot.overlap = -8 if len(series) > 1 else 0
    for ser, c in zip(plot.series, colors):
        if is_line:
            ser.format.line.color.rgb = c
            ser.format.line.width = Pt(2.25)
            ser.smooth = False
            ser.marker.style = XL_MARKER_STYLE.NONE
        else:
            ser.format.fill.solid(); ser.format.fill.fore_color.rgb = c
            ser.invert_if_negative = False
    if labels:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked = fmt, False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.size, dl.font.color.rgb = Pt(11), INK
    return ch


def year_labels(qs):
    return [q[:4] if q.endswith("Q1") else q for q in qs]   # with skip=4 only the Q1 labels show


def badge(s, x, y, d, label, color, size=20):
    box(s, x, y, d, d, fill=color, shape=MSO_SHAPE.OVAL)
    text(s, label, x, y, d, d, size=size, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


# ------------------------------------------------------------------ numbers used in the text
M = D["metrics"]
mo, md, mh = M["oos"], M["dev"], M["holdout"]
B = D["boot"]
q = D["qtrs"]
volcut = round(100 * (1 - mo[MAIN]["pnl_vol"] / mo["M0"]["pnl_vol"]))
dur_gap = mo["M0"]["avg_duration_net_of_swaps"] - mo[MAIN]["avg_duration_net_of_swaps"]
W3 = [("2015–22", "oos"), ("2022–25", "dev"), ("2025–26", "holdout")]
WL = [w[0] for w in W3]
qp = D["qpnl"]
worst = {k: (q[min(range(len(v)), key=lambda i: v[i])], min(v)) for k, v in qp.items()}
i22 = q.index("2022Q1")
fpth = D["f2_path"]
f2_miss = [t for t, y, b in zip(fpth["qtr"], fpth["realised"], fpth["q05"]) if y < b]

# ================================================================== 1 title
s = slide("", dark=True, notes=(
    "One sentence: each quarter the system chooses USB's securities, cash, funding and hedges to maximise expected "
    "return, while cash-flow, regulatory-liquidity and capital constraints hold in every stress scenario. We test it "
    "against what USB actually did, on the same ledger, prices and deposit flows."))
text(s, "A forecast-driven liquidity and capital ALM system for U.S. Bancorp", 0.8, 1.9, 11.7, 1.9, size=40, bold=True,
     color=WHITE, font=HEAD, anchor=MSO_ANCHOR.BOTTOM)
text(s, "F1 rates → F2 deposits → C1 ledger → C2 optimiser  ·  backtest 2015Q1–2026Q2", 0.8, 4.05, 11.7, 0.5, size=20, color=PALE)
text(s, "MATH 583 final project · December 2026", 0.8, 4.6, 11.7, 0.5, size=16, color=PALE)

# ================================================================== 2 executive summary
s = slide("Same bank, less risk: the result in one slide",
          "Model vs USB's actual book, run through the same ledger, prices and deposit flows, 46 quarters",
          notes=("Lead with the risk result; it is the robust one. Return is higher in every window but never "
                 "significant. Be explicit that after 2022 USB's own hedging closes the risk gap."))
stat(s, 0.6, 1.8, 2.85, f"−{volcut}%", "quarterly P&L volatility vs USB, 2015–22 (significant at 95%)")
stat(s, 3.65, 1.8, 2.85, f"+{B['oos']['M0']['cum_diff']:.1f}", "$bn cumulative P&L vs USB, 2015–22 (not significant)", USB)
stat(s, 6.7, 1.8, 2.85, "0", "breaches of the model's own cash-flow, LCR or capital limits")
stat(s, 9.75, 1.8, 2.95, "≈ 0", "risk gap vs USB with its own hedges, 2022–25", USBH)
box(s, 0.6, 4.2, 12.1, 1.75)
bullets(s, [
    "The edge is risk positioning, not forecasting: no rate model beats the forward curve.",
    f"The model runs a shorter net duration than USB, {dur_gap:.1f} years less in 2015–22, partly through pay-fixed swaps on its MBS.",
    "After 2022 USB hedged as well, and the two books carry the same risk; the model had hedged earlier.",
], 0.9, 4.4, 11.5, 1.8, size=16)

# ================================================================== 3 framework
s = slide("Four modules: forecast, then account, then decide", "F1 → F2 → C1 → C2, re-run at the end of every quarter",
          notes=("F1 and F2 are forecasting models; C1 is accounting; C2 is the decision. The information-timing line "
                 "answers the data-leakage question: nothing realised after t enters the decision at t."))
mods = [("F1", "Rate scenarios", "Nelson–Siegel factors + VAR, shrunk toward no change with a real-time weight", "5 curve scenarios + 6 BCBS shocks", MODEL),
        ("F2", "Deposit stress", "Quantile XGBoost on 318 peer banks, conditional on each rate scenario", "5% quantile of deposit growth → outflow D(s)", MODEL),
        ("C1", "Ledger", "Stock-flow accounting: interest, AOCI, swaps, tax, equity and CET1, balanced each quarter", "Realised P&L, capital, cash trough", USB),
        ("C2", "Optimiser", "Rolling 4-quarter LP: maximise expected return under three hard layers", "Securities, cash, borrowing, line, swaps", USBH)]
for i, (k, t, d, o, c) in enumerate(mods):
    x = 0.6 + i * 3.1
    box(s, x, 1.8, 2.8, 4.0)
    badge(s, x + 0.25, 2.0, 0.8, k, c)
    text(s, t, x + 1.2, 2.0, 1.5, 0.8, size=18, bold=True, color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
    text(s, d, x + 0.25, 3.05, 2.35, 1.6, size=14)
    text(s, "Output: " + o, x + 0.25, 4.75, 2.35, 0.9, size=13, color=MUTED, italic=True)
    if i < 3:
        a = s.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Inches(x + 2.84), Inches(3.65), Inches(0.24), Inches(0.24))
        a.rotation = 90; a.fill.solid(); a.fill.fore_color.rgb = PALE; a.line.fill.background(); a.shadow.inherit = False
note(s, "Information at the end of quarter t: market data at t, USB's balance sheet at t, LCR disclosure for t−1, peer "
        "data to t−1. Realised outcomes enter only C1, after the decision.", 6.05)

# ================================================================== 4 resource ↔ risk
s = slide("Each risk is covered by its own resource", "Cash pays cash needs; capital absorbs losses: they are not interchangeable",
          notes=("This answers the comment that normal liquidity management and tail-risk defence were mixed. A $20bn "
                 "cash shortfall cannot be paid with $50bn of equity. F2's quantile is a liquidity-demand stress, not a VaR."))
lay = [("① Cash flow", "Deposit run, funding outflow", "F2: 5% quantile of deposit growth → D(s)",
        "Reserves, bills, Treasuries, committed line, secured borrowing", "Pay D(s) by day 1, 7, 30 and 90 in every scenario", MODEL),
       ("② Regulatory liquidity", "30-day prescribed stress", "LCR (12 CFR 249)",
        "HQLA: Level 1 + Fannie/Freddie MBS at 85%, Level 2 ≤ 40%", "LCR ≥ 100%", USB),
       ("③ Capital defence", "Rate and spread losses", "Six BCBS IRRBB shocks + 54bp MBS spread widening",
        "CET1 capital and pay-fixed swaps", "Loss ≤ USB's own budget; post-stress CET1 ≥ 4.5%", USBH)]
for i, (t, r, m, c, k, col) in enumerate(lay):
    x = 0.6 + i * 4.1
    box(s, x, 1.75, 3.8, 4.55)
    text(s, t, x + 0.3, 1.9, 3.2, 0.5, size=20, bold=True, color=col)
    for j, (lab, v) in enumerate([("RISK", r), ("MEASURED BY", m), ("COVERED BY", c), ("CONSTRAINT", k)]):
        text(s, lab, x + 0.3, 2.55 + j * 0.92, 3.2, 0.25, size=10, bold=True, color=MUTED)
        text(s, v, x + 0.3, 2.8 + j * 0.92, 3.25, 0.65, size=14)
note(s, "F2's 5% quantile of deposit growth measures liquidity demand. It is not a VaR (95% quantile of loss), which "
        "capital defends. Equity is a source of funds, not cash.", 6.45)

# ================================================================== 5 data sources
s = slide("Data: public, quarterly, and checked", "Coverage of each source; the backtest runs 2015Q1–2026Q2",
          notes=("Everything is public and re-downloadable with collect_data.py. The only hand-extracted source is USB's "
                 "LCR disclosure tables; they were checked against their own accounting identities."))
y0, y1, X0, XW = 1985, 2027, 5.0, 7.5
xo = lambda yy: X0 + (max(yy, y0) - y0) / (y1 - y0) * XW  # noqa: E731
srcs = [("Treasury curve 1m–30y (FRED, daily)", 1962, "F1, C2 yields", False),
        ("Fed funds, IORB, CPI, VIX, oil (FRED)", 1990, "F1/F2 features, funding costs", False),
        ("30y mortgage rate (FRED, weekly)", 1971, "MBS yield", False),
        ("Call Reports, 318 banks ≥ $10bn (FDIC)", 2005, "F2 peer panel: 20,636 bank-quarters", True),
        ("USB bank: collateral, RWA, CET1, MBS split (FDIC)", 2005, "C1/C2 inputs, 87 of 87 quarters", True),
        ("USB LCR disclosures (PDF tables)", 2022, "Layers ① and ②: 16 of 17 quarters", True)]
win = box(s, xo(2015), 1.75, xo(2026.5) - xo(2015), 4.2, fill=rgb("F6EBD9"), shape=MSO_SHAPE.RECTANGLE)
for i, (nm, st, use, own) in enumerate(srcs):
    yy = 1.9 + i * 0.68
    text(s, nm, 0.6, yy, 4.3, 0.3, size=14, bold=True)
    text(s, use, 0.6, yy + 0.3, 4.3, 0.3, size=12, color=MUTED)
    box(s, xo(st), yy + 0.08, xo(2026.9) - xo(st), 0.38, fill=MODEL if own else PALE)
    text(s, f"{st}→" if st < y0 else f"{st}", xo(st) + 0.1, yy + 0.08, 1.2, 0.38, size=12,
         color=WHITE if own else INK, anchor=MSO_ANCHOR.MIDDLE)
text(s, "backtest 2015–26", xo(2015), 6.0, 2.4, 0.3, size=12, bold=True, color=USBH)
for yy in (1990, 2000, 2010):
    text(s, str(yy), xo(yy) - 0.3, 6.0, 0.6, 0.3, size=12, color=MUTED, align=PP_ALIGN.CENTER)
note(s, "Dollar amounts in $bn. Stocks at quarter-end, conditions as quarter averages, flows as differences; "
        "publication lags applied before use.", 6.45)

# ================================================================== 6 data audit
s = slide("Data audit: 12 findings, none changes the conclusions",
          "Every input checked for coverage, identities, units and look-ahead (docs/data_audit_en.md)",
          notes=("Three issues were found in review and fixed; two were tested with sensitivity runs; the rest are handled "
                 "or disclosed. Our LCR proxy measures the bank at quarter-end; USB's disclosure is the holding company's "
                 "quarterly average, so a level gap is expected."))
stat(s, 0.6, 1.75, 2.6, "3", "fixed: LCR gap look-ahead, Level 2 cap, USB's hedges", h=1.45)
stat(s, 0.6, 3.3, 2.6, "2", "tested: LCR level bias, pre-2022 LCR rates", USB, h=1.45)
stat(s, 0.6, 4.85, 2.6, "7", "handled in code or disclosed", MUTED, h=1.45)
rows = [["Finding", "Size", "Outcome"],
        ["2023Q3 LCR disclosure missing; interpolation used 2024Q1 data", "2 decisions", "Fixed: carried forward; P&L unchanged"],
        ["LCR lacked the 40% Level 2 cap; Ginnie Mae MBS not Level 1", "all quarters", "Fixed: 2015–22 P&L 3.96 → 3.79"],
        ["USB's hedges are not in the Call Report", "benchmark", "Fixed: M0-H from 10-K / 10-Q"],
        ["Our LCR of USB's book is 0.13 above its disclosure (2022–25)", "level bias", "Tested: LCR ≥ 110% or 120% costs ≤ $0.09bn"],
        ["No LCR disclosure before 2022Q3", "2015–22", "Tested: rates × 0.8 / × 1.2, risk result unchanged"],
        ["Revised vintages; 1.5% non-agency MBS; Treasury split assumed", "small", "Disclosed"]]
table(s, rows, 3.5, 1.75, 9.2, [4.6, 1.4, 3.2], row_h=0.65, size=13)
note(s, "No realised outcome enters a C2 decision: realised rates, funding and equity are used only by the ledger after the LP is solved.", 6.45)

# ================================================================== 7 F1
s = slide("F1: no rate model beats the forward curve", "Average RMSE across maturities at a 3-month horizon, basis points (lower is better)",
          notes=("The Diebold–Mariano test against the random walk is insignificant for the forward curve and VAR, and "
                 "significantly worse for XGBoost. The honest use of F1 is as a scenario generator."))
labs = ["Forward curve", "No change", "VAR (ours)", "XGBoost"]
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, labs,
      [("Development 2010–25", [D["f1"]["dev"][m] for m in ["FWD", "RW", "VAR", "XGB"]]),
       ("Holdout 2026", [D["f1"]["holdout"][m] for m in ["FWD", "RW", "VAR", "XGB"]])],
      0.6, 1.7, 7.6, 4.65, [MODEL, USB], labels=True, ymin=0, ymax=60, yfmt="0")
box(s, 8.6, 1.8, 4.1, 4.45)
text(s, "How F1 is used", 8.9, 2.0, 3.5, 0.4, size=18, bold=True, color=NAVY)
bullets(s, ["The forward curve is the bank's own baseline and the best centre forecast.",
            "F1's drift is shrunk toward no change, with a weight estimated in real time.",
            "F1 sizes the scenario fan from its real-time errors; it does not bet on rates."], 8.9, 2.55, 3.6, 3.6, size=15)

# ================================================================== 8 F2
s = slide("F2: peer banks show USB what its tail looks like",
          "Share of quarters with USB's deposit growth below the forecast 5% quantile, 2015–25 (target 5%)",
          notes=("Quantile regression targets the tail directly, and making it rate-conditional links F1 to F2. Beyond "
                 "the quantile, peer breaches overshoot by about 6pp on average; layer one adds a cash floor and layer two "
                 "keeps the regulatory run-off for that reason."))
fb = D["f2_breach"]
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["F2: peer-trained", "USB's own history"],
      [("Breach rate", [fb["F2 (peer-trained, rate-conditional)"], fb["USB own history"]])],
      0.6, 1.7, 4.4, 4.65, [MODEL], labels=True, fmt='0.0"%"', ymin=0, ymax=14, yfmt='0"%"', gap=80)
ch = chart(s, XL_CHART_TYPE.LINE, year_labels(fpth["qtr"]),
           [("USB realised deposit growth", fpth["realised"]), ("F2 5% quantile", fpth["q05"])],
           5.3, 1.7, 7.4, 4.65, [USB, MODEL], yfmt='0"%"', skip=4, title="Quarterly growth, %")
note(s, f"USB's own history understates its tail ({fb['USB own history']:.1f}% breaches). F2 is slightly conservative "
        f"({fb['F2 (peer-trained, rate-conditional)']:.1f}%); its one miss is {', '.join(f2_miss)} (−4.1%). The LCR run-off "
        "(−18.5% in 30 days) is never breached: it is a stress, not a forecast.", 6.4)

# ================================================================== 9 C1
ac = D["aoci"]; corr = D["aoci_corr"]
s = slide("C1: the ledger tracks USB's AOCI where USB did not hedge",
          "Quarterly after-tax change in AOCI, $bn: our pricing of USB's book vs USB's reported AOCI",
          notes=("The ledger closes the balance sheet each quarter. The lower correlation after 2022 comes from items the "
                 "ledger does not model: hedge accounting, the AFS-to-HTM transfer and the Union Bank acquisition."))
chart(s, XL_CHART_TYPE.LINE, year_labels(ac["qtr"]), [("USB reported", ac["actual"]), ("Our ledger", ac["model"])],
      0.6, 1.7, 8.4, 4.65, [USB, MODEL], yfmt="0", skip=4)
for i, (w, c, why) in enumerate([("2015–22", corr["oos"], "USB had almost no hedges"),
                                ("2022–25", corr["dev"], "hedges, AFS → HTM, Union Bank"),
                                ("2025–26", corr["holdout"], "three quarters only")]):
    yy = 1.8 + i * 1.5
    box(s, 9.4, yy, 3.3, 1.3)
    text(s, f"{c:.2f}", 9.65, yy + 0.12, 1.3, 0.7, size=32, bold=True, color=MODEL if i == 0 else MUTED, font=HEAD)
    text(s, f"correlation, {w}", 10.95, yy + 0.2, 1.65, 0.6, size=13)
    text(s, why, 9.65, yy + 0.85, 2.95, 0.35, size=12, color=MUTED, italic=True)

# ================================================================== 10 C2
s = slide("C2: maximise return, plan four quarters, keep three layers hard",
          "Rolling-horizon LP solved with HiGHS; only the first quarter is implemented",
          notes=("Why an LP: the regulatory rules are linear, the optimum is global, and shadow prices show which layer binds "
                 "and what it costs. Bond dedication supplies the payment-node time structure; the swaps apply "
                 "immunization partially (notional at most 50% of 5y notes plus MBS)."))
box(s, 0.6, 1.75, 12.1, 1.15)
text(s, "max  Σ τ = 0..3  expected return τ  =  interest + expected price change + swap carry − funding − line fee − trading cost",
     0.9, 1.88, 11.6, 0.45, size=17, bold=True, color=NAVY)
text(s, "Chosen each stage: reserves, T-bills, 2y, 5y, agency MBS, pledged securities, secured borrowing, committed line, pay-fixed swaps",
     0.9, 2.38, 11.6, 0.4, size=14, color=MUTED)
for i, t in enumerate(["τ = 0 · implemented", "τ = 1 · planned", "τ = 2 · planned", "τ = 3 · planned"]):
    x = 0.6 + i * 3.1
    box(s, x, 3.15, 2.8, 0.6, fill=MODEL if i == 0 else TINT, line=None if i == 0 else PALE)
    text(s, t, x, 3.15, 2.8, 0.6, size=15, bold=i == 0, color=WHITE if i == 0 else INK, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
for i, (t, d, c) in enumerate([
        ("① Cash flow", "For each scenario s and day n ∈ {1, 7, 30, 90}: cash obtainable by day n − outflow due by day n ≥ 1% of deposits", MODEL),
        ("② Regulatory liquidity", "L1 + L2 ≥ NCO and (5/3)·L1 ≥ NCO: LCR ≥ 100% with Level 2 ≤ 40% of HQLA", USB),
        ("③ Capital defence", "After-tax loss in each IRRBB shock ≤ USB's own budget; post-stress CET1 ≥ 4.5% of RWA", USBH)]):
    x = 0.6 + i * 4.1
    box(s, x, 4.0, 3.8, 2.2)
    text(s, t, x + 0.3, 4.15, 3.2, 0.45, size=18, bold=True, color=c)
    text(s, d, x + 0.3, 4.65, 3.25, 1.5, size=14)
note(s, "Every stage faces all scenarios and all three layers. Breaches are never hidden: the LP is solved in "
        "lexicographic phases and any shortfall is reported as HARD_BREACH.", 6.4)

# ================================================================== 11 payment nodes
nd = D["nodes_oos"]
s = slide("Payment nodes close a timing gap that the 90-day test hid",
          "Worst cash margin by day n, 2015–22, $bn: cash obtainable minus stressed outflow due (common yardstick)",
          notes=("The yardstick applies USB's worst realised quarter (−4.1%) to every strategy, so it is harsher than the "
                 "model's own F2 quantile in some quarters; that is why the main strategy shows −0.4 on day 7 without "
                 "breaching its own constraint. Outflow due by day 1/7/30/90: 20/40/70/100%. Reserves and the line count "
                 "from day 1, Treasuries T+1, MBS after about 30 days (TBA settlement)."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Day 1", "Day 7", "Day 30", "Day 90"],
      [("USB actual", nd["M0"]), ("Model without nodes", nd["VAR-XGB"]), ("Model with nodes (main)", nd[MAIN])],
      0.6, 1.7, 8.2, 4.65, [USB, PALE, MODEL], labels=True, yfmt="0", gap=50)
box(s, 9.2, 1.8, 3.5, 4.45)
bullets(s, [f"Without nodes most liquidity sat in MBS, which takes ~30 days to become cash: {nd['VAR-XGB'][1]:.1f}bn on day 7.",
            "With nodes the model keeps a committed secured line (~$3.9bn) instead of selling MBS.",
            "Cost: $0.31bn over 30 quarters (multi-period P&L 4.10 → 3.79)."], 9.45, 2.0, 3.1, 4.1, size=15)

# ================================================================== 12 cumulative P&L
s = slide("Cumulative pool P&L: the model loses less when rates jump",
          "Cumulative pre-tax pool P&L, $bn, 2015Q1–2026Q2 (same ledger, rates and deposit flows)",
          notes=(f"The gap opens in 2022Q1, the start of the hiking cycle: model {qp[MAIN][i22]:.1f} vs USB "
                 f"{qp['M0'][i22]:.1f}. The model's worst quarter is {worst[MAIN][0]} ({worst[MAIN][1]:.1f}); USB's is "
                 f"{worst['M0'][0]} ({worst['M0'][1]:.1f})."))
chart(s, XL_CHART_TYPE.LINE, year_labels(q),
      [("Model (VAR-XGB-MP-CF)", D["cum"][MAIN]), ("USB with its hedges (M0-H)", D["cum"]["M0-H"]), ("USB actual (M0)", D["cum"]["M0"])],
      0.6, 1.7, 8.6, 4.65, [MODEL, USBH, USB], yfmt="0", skip=4)
for i, (w, k) in enumerate(W3):
    m = M[k]; yy = 1.8 + i * 1.5
    box(s, 9.6, yy, 3.1, 1.3)
    text(s, w, 9.85, yy + 0.1, 2.7, 0.3, size=13, bold=True, color=MUTED)
    text(s, [(f"{m[MAIN]['cum_pnl']:.2f}", {"color": MODEL, "bold": True}), ("  vs  ", {"color": MUTED}),
             (f"{m['M0']['cum_pnl']:.2f}", {"color": USB, "bold": True}), (" / ", {"color": MUTED}),
             (f"{m['M0-H']['cum_pnl']:.2f}", {"color": USBH, "bold": True})], 9.85, yy + 0.42, 2.8, 0.45, size=19)
    text(s, "model vs USB / USB hedged", 9.85, yy + 0.9, 2.7, 0.3, size=12, color=MUTED, italic=True)

# ================================================================== 13 risk
s = slide("Risk is the robust difference, until USB hedges too", "Quarterly P&L volatility (standard deviation), $bn",
          notes=("2015–22: the reduction is significant against both benchmarks. 2022–25: significant against the unhedged "
                 "benchmark only, and it disappears against USB with its hedges."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("USB actual (M0)", [M[k]["M0"]["pnl_vol"] for _, k in W3]),
       ("USB with its hedges (M0-H)", [M[k]["M0-H"]["pnl_vol"] for _, k in W3]),
       ("Model", [M[k][MAIN]["pnl_vol"] for _, k in W3])],
      0.6, 1.7, 7.3, 4.65, [USB, USBH, MODEL], labels=True, fmt="0.00", ymin=0, yfmt="0.0", gap=50)
fmt = lambda b, k: f"{b[k + '_diff']:+.2f} [{b[k + '_lo90']:.2f}, {b[k + '_hi90']:.2f}]"  # noqa: E731
sig = lambda b, k: b[k + "_hi90"] < 0 or b[k + "_lo90"] > 0  # noqa: E731
spec = [("USB: volatility", "M0", "vol"), ("USB hedged: volatility", "M0-H", "vol"), ("USB: cum. P&L", "M0", "cum")]
rows = [["Model minus …", "2015–22", "2022–25"]] + [[lab, fmt(B["oos"][v], k), fmt(B["dev"][v], k)] for lab, v, k in spec]
bold = {(i + 1, j + 1) for i, (_, v, k) in enumerate(spec) for j, w in enumerate(["oos", "dev"]) if sig(B[w][v], k)}
table(s, rows, 8.2, 1.8, 4.5, [1.6, 1.45, 1.45], row_h=0.62, size=12, bold_cells=bold)
text(s, "Block bootstrap, 90% intervals. Bold teal: interval excludes zero.", 8.2, 4.4, 4.5, 0.5, size=12, color=MUTED, italic=True)
text(s, f"2022–25: with its swaps, USB's net duration is {md['M0-H']['avg_duration_net_of_swaps']:.2f} years vs the model's "
        f"{md[MAIN]['avg_duration_net_of_swaps']:.2f}: the same risk.", 8.2, 5.0, 4.5, 1.1, size=15, bold=True, color=NAVY)

# ================================================================== 14 rate regime
s = slide("Where the difference comes from: rising-rate quarters",
          "Model minus USB, cumulative pool P&L by the 5-year yield move in the quarter, $bn",
          notes=("If rates had fallen steadily, the return comparison would probably reverse; the volatility and capital "
                 "advantages would remain. That is why risk, not return, is the main claim."))
dif = lambda w: [round(M[w][MAIN][f"pnl_{k}_rates"] - M[w]["M0"][f"pnl_{k}_rates"], 2) for k in ("rising", "flat", "falling")]  # noqa: E731
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Rising (> +25bp)", "Flat", "Falling (< −25bp)"],
      [("2015–22", dif("oos")), ("2022–25", dif("dev"))], 0.6, 1.7, 7.6, 4.65, [MODEL, USB], labels=True,
      fmt="+0.0;−0.0", yfmt="0", gap=50)
box(s, 8.6, 1.8, 4.1, 4.45)
bullets(s, [f"Quarters in 2015–22: {mo['M0']['n_rising']:.0f} rising, {mo['M0']['n_flat']:.0f} flat, {mo['M0']['n_falling']:.0f} falling.",
            "A shorter net duration gains when rates rise and gives some back when they fall.",
            "Rates rose on net over the sample, which favours a shorter book.",
            "The model does not out-forecast rates (slide 7)."], 8.9, 2.0, 3.6, 4.1, size=15)

# ================================================================== 15 net duration
s = slide("Hedged carry: more MBS, shorter net duration", "Pool duration net of pay-fixed swaps, years",
          notes=("The model holds more MBS for the spread and swaps out part of the rate duration (notional at most 50% of "
                 "5y notes plus MBS). The remaining risk is the MBS–Treasury basis, stressed at 54bp. USB's pay-fixed "
                 "hedges appear in 2021 and grow from 2023."))
chart(s, XL_CHART_TYPE.LINE, year_labels(q),
      [("Model", D["netdur"][MAIN]), ("USB with its hedges (M0-H)", D["netdur"]["M0-H"]), ("USB actual (M0)", D["netdur"]["M0"])],
      0.6, 1.7, 8.1, 4.65, [MODEL, USBH, USB], yfmt="0.0", ymin=0, skip=4)
rows = [["$bn, average", "USB", "Model"],
        ["Agency MBS, 2022–25", f"{md['M0']['avg_mbs']:.1f}", f"{md[MAIN]['avg_mbs']:.1f}"],
        ["Pay-fixed swaps, 2022–25", f"{md['M0-H']['avg_swaps']:.1f}*", f"{md[MAIN]['avg_swaps']:.1f}"],
        ["Cash + T-bills, 2022–25", f"{md['M0']['avg_cash_bills']:.1f}", f"{md[MAIN]['avg_cash_bills']:.1f}"],
        ["Secured borrowing, 2022–25", f"{md['M0']['avg_borrow']:.1f}", f"{md[MAIN]['avg_borrow']:.1f}"],
        ["Net duration, 2015–22 (years)", f"{mo['M0']['avg_duration_net_of_swaps']:.2f}", f"{mo[MAIN]['avg_duration_net_of_swaps']:.2f}"]]
table(s, rows, 9.0, 1.8, 3.7, [2.0, 0.85, 0.85], row_h=0.58, size=12)
text(s, "* USB's disclosed hedges (M0-H)", 9.0, 5.4, 3.7, 0.3, size=12, color=MUTED, italic=True)

# ================================================================== 16 LCR and capital
s = slide("The model spends liquidity headroom, not capital",
          "Left: average LCR. Right: worst after-tax loss across the six IRRBB shocks, bp of RWA",
          notes=("A real treasury keeps a management buffer above 100%; the sensitivity run shows that buffer is cheap. On "
                 "capital the model is more conservative than USB before 2022."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("USB actual", [M[k]["M0"]["avg_lcr"] for _, k in W3]), ("Model", [M[k][MAIN]["avg_lcr"] for _, k in W3])],
      0.6, 1.7, 5.9, 4.6, [USB, MODEL], labels=True, fmt="0.00", ymin=0.8, ymax=1.5, yfmt="0.0", gap=50, title="Average LCR")
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("USB actual", [M[k]["M0"]["max_cet1_hit_bp"] for _, k in W3]),
       ("USB with its hedges", [M[k]["M0-H"]["max_cet1_hit_bp"] for _, k in W3]),
       ("Model", [M[k][MAIN]["max_cet1_hit_bp"] for _, k in W3])],
      6.8, 1.7, 5.9, 4.6, [USB, USBH, MODEL], labels=True, fmt="0", ymin=0, yfmt="0", gap=50, title="Worst IRRBB loss, bp of RWA")
note(s, f"After 2022 the model runs its LCR close to 100% (headroom earns nothing) but stays feasible at 110% or 120% for "
        f"≤ $0.09bn. Lowest post-stress CET1, 2015–22: model {mo[MAIN]['min_cet1_post_shock']:.1f}%, USB "
        f"{mo['M0']['min_cet1_post_shock']:.1f}% (floor 4.5%).", 6.4)

# ================================================================== 17 robustness
rob = [r for r in D["v5_rob_oos"] if r["check"] not in ("v5 main", "check")]
base5 = next(r for r in D["v5_rob_oos"] if r["check"] == "v5 main")
REN = {"forced-sale discount = full fire-sale haircut": "Full fire-sale discount",
       "repo shut in execution + full fire-sale discount": "Repo shut + fire-sale",
       "MBS yield spread -100bp (lower carry)": "MBS carry −100bp", "operating cash floor 3.6% of deposits": "Cash floor 3.6%",
       "v4 ledger (no execution, no shrinkage)": "v4 ledger, no F1 shrinkage", "collateral: lendable 0.3": "Collateral 30% lendable",
       "no shrinkage (lambda = 1)": "No F1 shrinkage (λ = 1)", "lambda = 0 (no-change forecast)": "No-change forecast (λ = 0)",
       "lambda = 0.5": "λ = 0.5", "MBS duration & convexity x1.25": "MBS duration ×1.25",
       "LCR proxy x0.8 (pre-2022Q3)": "Pre-2022 LCR rates ×0.8", "LCR proxy x1.2 (pre-2022Q3)": "Pre-2022 LCR rates ×1.2",
       "LCR proxy = 2022-25 average": "LCR rates = 2022–25 average", "LCR disclosure lag 2 quarters": "LCR lag 2 quarters",
       "MBS spread shock 0": "No MBS spread shock", "MBS spread shock 100bp": "MBS spread shock 100bp",
       "trading cost x3": "Trading cost ×3", "no swaps": "No swaps"}
rob = sorted(rob, key=lambda r: r["vol_vs_M0"])
s = slide("Robustness: the 2015–22 risk result survives every check",
          "Volatility difference vs USB, 2015–22, $bn per quarter (negative = model less volatile); single-period strategy",
          notes=("The grid varies forecasts, MBS assumptions, execution stress, collateral and the frozen pre-2022 LCR rates. "
                 "Without swaps the model still cuts volatility (−0.89), by holding shorter securities instead. The table "
                 "shows the multi-period main strategy under a higher LCR floor and other planning horizons."))
labs = ["Base case"] + [REN.get(r["check"], r["check"]) for r in rob]
vals = [base5["vol_vs_M0"]] + [r["vol_vs_M0"] for r in rob]
chart(s, XL_CHART_TYPE.BAR_CLUSTERED, labs, [("Volatility difference vs USB", vals)], 0.6, 1.6, 8.2, 4.8, [MODEL],
      labels=True, fmt="0.00", legend=False, yfmt="0.0", gap=35, cat_size=10, reverse=True)
sr = D["sens"]["rows"]
g = lambda c, w: next((f"{r['cum']:.2f}" for r in sr if r["case"] == c and r["w"] == w), "—")  # noqa: E731
rows = [["Main, cum. P&L $bn", "2015–22", "2022–25", "2025–26"],
        ["Base case"] + [f"{D['sens']['base'][w]:.2f}" for w in ("oos", "dev", "holdout")],
        ["LCR ≥ 110%"] + [g("LCR minimum 110%", w) for w in ("oos", "dev", "holdout")],
        ["LCR ≥ 120%"] + [g("LCR minimum 120%", w) for w in ("oos", "dev", "holdout")],
        ["Plan 1 quarter", g("Planning horizon 1 quarter", "oos"), "—", "—"],
        ["Plan 8 quarters", "—", g("Planning horizon 8 quarters", "dev"), "—"]]
table(s, rows, 9.1, 1.8, 3.6, [1.35, 0.75, 0.75, 0.75], row_h=0.55, size=12)
text(s, f"Every bar stays below zero (range {min(vals):.2f} to {max(vals):.2f}).", 9.1, 5.3, 3.6, 0.8, size=15, bold=True, color=NAVY)

# ================================================================== 18 multi-period plan
pl = D["plan"]
s = slide("The multi-period plan gives a forward view, not extra return",
          "Recorded 4-quarter plan behind the 2026Q3 decision, $bn (only the first quarter is implemented)",
          notes=("H = 1 reproduces the single-period LP; H = 8 gives almost the same result as H = 4. The plan's value is "
                 "the path-wise check and an ALCO-style forward view."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [p["quarter"] for p in pl],
      [("Reserves", [p["res"] for p in pl]), ("Agency MBS", [p["mbs"] for p in pl]),
       ("Pay-fixed swaps", [p["swap"] for p in pl]), ("Secured borrowing", [p["borrow"] for p in pl])],
      0.6, 1.7, 8.0, 4.65, [PALE, MODEL, USBH, USB], labels=True, fmt="0", ymin=0, yfmt="0", gap=40)
stat(s, 9.0, 1.8, 3.7, "0.2–3.4", "$mn per quarter: value of planning, i.e. extra P&L over the single-quarter decision")
box(s, 9.0, 4.1, 3.7, 2.15)
bullets(s, ["Each decision is checked along four quarters.",
            "Late stages reach for carry (end-of-horizon effect), so the plan is re-solved every quarter."], 9.25, 4.3, 3.3, 1.9, size=14)

# ================================================================== 19 review fixes
s = slide("What the review changed", "Three issues raised by the team review, each fixed and rerun on every window",
          notes=("These changes made the claims smaller and easier to defend. The 2022–25 risk claim is withdrawn; the "
                 "2015–22 claim survives every benchmark."))
for i, (t, d, r, c) in enumerate([
        ("LCR rules", "Level 2 ≤ 40% of HQLA; Ginnie Mae MBS count as Level 1", "2015–22 P&L 3.96 → 3.79; risk result unchanged", MODEL),
        ("Benchmark hedges", "M0-H adds USB's disclosed pay-fixed swaps (10-K / 10-Q)", "2022–25 risk advantage disappears; 2015–22 holds", USBH),
        ("Look-ahead", "Missing 2023Q3 LCR disclosure carried forward, not interpolated", "LCR of two decisions changes; P&L unchanged", USB)]):
    yy = 1.8 + i * 1.45
    badge(s, 0.6, yy + 0.17, 0.8, str(i + 1), c, size=22)
    box(s, 1.7, yy, 11.0, 1.15)
    text(s, t, 1.95, yy, 2.4, 1.15, size=18, bold=True, color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
    text(s, d, 4.4, yy, 4.4, 1.15, size=15, anchor=MSO_ANCHOR.MIDDLE)
    text(s, r, 8.95, yy, 3.6, 1.15, size=15, bold=True, color=MODEL, anchor=MSO_ANCHOR.MIDDLE)
note(s, "The 2026Q3 forward decision was re-recorded once (Amendment 1) before any outcome existed; its outcome is "
        "published around the end of January 2027.", 6.3)

# ================================================================== 20 claims
s = slide("What we can and cannot claim",
          notes="The only clean evidence left is the forward test; every backtest window has now been looked at.")
for i, (t, c, items) in enumerate([
        ("Supported", MODEL, ["Lower P&L volatility than USB in 2015–22, significant against both benchmarks",
                              "All three layers hold in every quarter of every window",
                              "Robust to LCR buffers, forecasts, MBS assumptions and execution stress"]),
        ("Not supported", RED, ["A return advantage: positive but never significant",
                                "Lower risk than USB after 2022, once USB's hedges are counted",
                                "Forecasting skill: F1 does not beat the forward curve"]),
        ("Caveats", MUTED, ["Design choices after 2022 were made with results in view",
                            "Payment-node profile (20/40/70/100%) and days-to-cash are assumptions",
                            "No deposit-duration model; quarterly data only"])]):
    x = 0.6 + i * 4.1
    box(s, x, 1.4, 3.8, 4.9)
    text(s, t, x + 0.3, 1.55, 3.2, 0.5, size=20, bold=True, color=c)
    bullets(s, items, x + 0.3, 2.2, 3.3, 4.0, size=15)

# ================================================================== 21 close
s = slide("", dark=True, notes="Close on the design, not the return: the system makes explicit which resource defends which risk, and what each constraint costs.")
text(s, "A clear, auditable map from each risk to the resource that covers it", 0.8, 1.6, 11.7, 1.9, size=40, bold=True,
     color=WHITE, font=HEAD, anchor=MSO_ANCHOR.BOTTOM)
bullets(s, ["Value: hard cash-flow, LCR and capital layers in one LP, with a 4-quarter plan and shadow prices",
            "Next: score the 2026Q3 forward test (data due end of January 2027)",
            "Next: a deposit-duration model, so immunization covers the whole bank"], 0.8, 3.9, 11.7, 2.0, size=20, color=PALE)

out = HERE / "USB_ALM_deck.pptx"
prs.save(out)
print("written", out, N["n"], "slides")
