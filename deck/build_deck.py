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
W3 = [("Test A 2015–22", "oos"), ("Validation 2022–25", "dev"), ("Test B 2025–26", "holdout")]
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
stat(s, 0.6, 1.8, 2.85, f"−{volcut}%", "quarterly P&L volatility vs USB, Test A 2015–22 (significant at 95%)")
stat(s, 3.65, 1.8, 2.85, f"+{B['oos']['M0']['cum_diff']:.1f}", "$bn cumulative P&L vs USB, Test A 2015–22 (not significant)", USB)
stat(s, 6.7, 1.8, 2.85, "0", "breaches of the model's own cash-flow, LCR or capital limits")
stat(s, 9.75, 1.8, 2.95, "≈ 0", "risk gap vs USB with its own hedges, Validation 2022–25", USBH)
box(s, 0.6, 4.2, 12.1, 1.75)
bullets(s, [
    "The edge is risk positioning, not forecasting: no rate model beats the forward curve.",
    f"The model runs a shorter net duration than USB, {dur_gap:.1f} years less in Test A 2015–22, partly through pay-fixed swaps on its MBS.",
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

# ================================================================== scope (v8)
s = slide("Balance sheet scope: what C2 decides, what is given",
          "USBNA Call Report, 2026Q2, $bn. The pool absorbs whatever deposits and loans do: Reserves + AFS = NF + b + E",
          notes=("Only the liquidity pool, secured borrowing and swaps are decided. Loans, HTM and other items are read from "
                 "each quarter's Call Report. Deposits are exogenous but stressed by F2. Equity starts at USB's book "
                 "equity and then accumulates the strategy's own P&L."))
s.shapes.add_picture(str(HERE.parent / "results" / "fig_balance_sheet_scope.png"), Inches(1.5), Inches(1.55), width=Inches(10.3))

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

# ================================================================== 5 timeline
s = slide("One clock, four evaluation periods",
          "Known at the end of t: market data to t, CPI and jobs to month 2, USB's book at t, peers and LCR to t−1",
          notes=("Every period is out-of-sample for its own forecasts: models are refitted with only the information "
                 "available at each decision. The periods differ in how much they shaped design choices; only the "
                 "forward test is clean. Data before 2015 train the models and are never scored. F2 trains on deposit-growth "
                 "targets up to t−1. Full rules: docs/timeline_en.md."))
s.shapes.add_picture(str(HERE.parent / "results" / "fig_timeline.png"), Inches(0.85), Inches(1.5), width=Inches(11.6))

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
        ["LCR lacked the 40% Level 2 cap; Ginnie Mae MBS not Level 1", "all quarters", "Fixed: Test A 2015–22 P&L 3.96 → 3.79"],
        ["USB's hedges are not in the Call Report", "benchmark", "Fixed: M0-H from 10-K / 10-Q"],
        ["Our LCR of USB's book is 0.13 above its disclosure (2022–25)", "level bias", "Tested: LCR ≥ 110% or 120% costs ≤ $0.09bn"],
        ["No LCR disclosure before 2022Q3", "Test A", "Tested: rates × 0.8 / × 1.2, risk result unchanged"],
        ["Revised vintages; 1.5% non-agency MBS; Treasury split assumed", "small", "Disclosed"]]
table(s, rows, 3.5, 1.75, 9.2, [4.6, 1.4, 3.2], row_h=0.65, size=13)
note(s, "No realised outcome enters a C2 decision: realised rates, funding and equity are used only by the ledger after the LP is solved.", 6.45)

# ================================================================== 7 F1
s = slide("F1: no rate model beats the forward curve", "Average RMSE across maturities at a 3-month horizon, basis points (lower is better)",
          notes=("The Diebold–Mariano test against the random walk is insignificant for the forward curve and VAR, and "
                 "significantly worse for XGBoost. The honest use of F1 is as a scenario generator."))
labs = ["Forward curve", "No change", "VAR (ours)", "XGBoost"]
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, labs,
      [("Evaluation 2010–25 (model selection)", [D["f1"]["dev"][m] for m in ["FWD", "RW", "VAR", "XGB"]]),
       ("Test B 2026", [D["f1"]["holdout"][m] for m in ["FWD", "RW", "VAR", "XGB"]])],
      0.6, 1.7, 7.6, 4.65, [MODEL, USB], labels=True, ymin=0, ymax=60, yfmt="0")
box(s, 8.6, 1.8, 4.1, 4.45)
text(s, "How F1 is used", 8.9, 2.0, 3.5, 0.4, size=18, bold=True, color=NAVY)
bullets(s, ["The forward curve is the bank's own baseline and the best centre forecast.",
            "F1's drift is shrunk toward no change, with a weight estimated in real time.",
            "F1 sizes the scenario fan from its real-time errors; it does not bet on rates."], 8.9, 2.55, 3.6, 3.6, size=15)

# ================================================================== F1 why VAR (v8)
lm = D["lam"]; mv = D["mlv"]
s = slide("Why the scenarios use VAR, not the forward curve",
          "Real-time shrinkage weight λ on the VAR forecast (0 = no change, 1 = full VAR), average per period",
          notes=("The forward curve's lower RMSE is not significant (DM −0.38). The level factor is shrunk fully to "
                 "no change in every quarter; VAR only informs the slope. VAR is used because a scenario set needs a "
                 "joint error distribution, which VAR provides; the forward curve is one path. With the forward curve as "
                 "the centre (FWD-XGB) decisions differ but outcomes do not, so we keep the pre-registered model."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Level", "Slope", "Curvature"],
      [(lab, [lm[k][c] for c in "LSC"]) for lab, k in W3], 0.6, 1.7, 6.2, 4.6, [PALE, MODEL, USB],
      labels=True, fmt="0.00", ymin=0, ymax=1, yfmt="0.0", gap=60)
rows = [["Single-period C2, cum. P&L / vol, $bn", "Test A", "Validation", "Test B"]]
for lab, k in [("VAR centre (main)", "VAR-XGB"), ("Forward curve centre", "FWD-XGB"), ("No-change centre", "RW-XGB")]:
    rows.append([lab] + [f"{mv[f'base|{w}|{k}']['pnl']:.2f} / {mv[f'base|{w}|{k}']['vol']:.2f}" for w in ["oos", "dev", "holdout"]])
table(s, rows, 7.1, 1.75, 5.6, [2.3, 1.1, 1.1, 1.1], row_h=0.55, size=12)
bullets(s, ["Forward curve beats no change by 0.6bp at 3 months: not significant (DM t = −0.38).",
            "λ(level) = 0 always: the level forecast is no change; VAR only tilts the slope.",
            "A scenario set needs a joint error distribution; VAR's real-time errors size the fan.",
            "Same outcomes with either centre; the main model was frozen and pre-registered."], 7.1, 4.15, 5.6, 2.3, size=14)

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

# ================================================================== F2 why peers (v8)
fo = D["f2_own"]; ef = D["energy_f2"]
s = slide("Why USB's own history understates its deposit tail",
          "Forecast 5% quantile of USB's next-quarter deposit growth vs the realised value, %",
          notes=("USB has about 80 quarters, none of them a run; an empirical quantile cannot fall below what was "
                 "observed and is far milder. The peer panel (318 banks) borrows the cross-section: banks with USB-like "
                 "balance sheets that were hit by the 2022–23 rate shock. Conditioning on the rate scenario widens the "
                 "tail as rates rise. Cost: slightly higher pinball loss in calm quarters (0.27 vs 0.21)."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["2022Q4", "2023Q1"],
      [("Realised", [fo[f"{q}|GX"]["y"] for q in ["2022Q4", "2023Q1"]]),
       ("USB own history", [fo[f"{q}|U1"]["q05"] for q in ["2022Q4", "2023Q1"]]),
       ("Peer-trained XGB", [fo[f"{q}|GX"]["q05"] for q in ["2022Q4", "2023Q1"]])],
      0.6, 1.7, 5.9, 4.6, [INK, USB, MODEL], labels=True, fmt="0.0", ymin=-6, ymax=0, yfmt="0", gap=60,
      title="Rate-shock quarters")
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["No rate change", "Realised 2026 move", "Fed +100bp, 10y +75bp"],
      [("USB own history", [r["USB_own_history_q05_pct"] for r in ef[:3]]),
       ("Peer-trained XGB", [r["F2_XGB_q05_pct"] for r in ef[:3]])],
      6.8, 1.7, 5.9, 4.6, [USB, MODEL], labels=True, fmt="0.0", ymin=-4, ymax=0, yfmt="0.0", gap=60,
      title="Target 2026Q4, by rate scenario")
note(s, "Own history: short, no run, one number for every scenario. Peers: a cross-section that went through the 2022–23 "
        "shock, and a tail that deepens as rates rise. 10% coverage for USB, Validation: own history 14.0%, peers 4.7%.", 6.4)

# ================================================================== supply & demand (v8)
s = slide("Liquidity supply and demand, defined",
          "90-day survival test for every scenario s; worked example: forward decision 2026Q3, binding scenario +200bp",
          notes=("Demand: F2's deposit run-off plus the non-deposit outflow rate from USB's latest LCR disclosure, plus "
                 "margin calls on pledged collateral and swap variation margin in s. Supply: unencumbered holdings after "
                 "the scenario's price loss and a fire-sale haircut, plus the committed line. C_min = 1% of deposits."))
box(s, 0.6, 1.7, 6.4, 1.55)
text(s, "Total Liquidity Demand", 0.85, 1.8, 6.0, 0.4, size=17, bold=True, color=USB)
text(s, "D(s) = max(0, −Q₀.₀₅(s)) · Dep  +  ρⁿᵈ · Dep  +  margin calls(s)  +  swap VM(s)", 0.85, 2.25, 6.0, 0.4, size=14, bold=True)
text(s, "F2 deposit run-off · non-deposit outflows (LCR) · pledged collateral · pay-fixed swaps", 0.85, 2.7, 6.0, 0.45, size=12, color=MUTED)
box(s, 0.6, 3.45, 6.4, 1.55)
text(s, "Liquidity Supply", 0.85, 3.55, 6.0, 0.4, size=17, bold=True, color=MODEL)
text(s, "S(s) = Σᵢ (xᵢ − eᵢ)(1 − lossᵢ(s) − haircutᵢ)  +  k", 0.85, 4.0, 6.0, 0.4, size=14, bold=True)
text(s, "unencumbered holdings after price loss and fire-sale haircut · committed line", 0.85, 4.45, 6.0, 0.45, size=12, color=MUTED)
box(s, 0.6, 5.2, 6.4, 1.05, fill=NAVY)
text(s, "Hard:  S(s) − D(s) ≥ 1% of deposits for all s;  LCR ≥ 100%;  margins ≥ 0 on day 1, 7, 30",
     0.85, 5.2, 6.0, 1.05, size=15, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
ch = chart(s, XL_CHART_TYPE.COLUMN_STACKED, ["Demand D(s) = 58.7", "Supply S(s) = 112.5"],
           [("Deposit run-off (F2, 2.94%)", [15.9, None]), ("Non-deposit outflows (7.9%)", [42.8, None]),
            ("Cash + securities after haircuts", [None, 112.5])],
           7.3, 1.7, 5.4, 4.6, [USB, PALE, MODEL], yfmt="0", gap=70, title="Forward book 2026Q3, $bn", cat_size=12)
ch.plots[0].overlap = 100
note(s, "Margin S − D = 53.8 ≥ C_min = 5.4. On the common yardstick (USB's worst outflow, −4.08%) the margin after C_min is 42.2.", 6.45)

# ================================================================== 9 C1
ac = D["aoci"]; corr = D["aoci_corr"]
s = slide("C1: the ledger tracks USB's AOCI where USB did not hedge",
          "Quarterly after-tax change in AOCI, $bn: our pricing of USB's book vs USB's reported AOCI",
          notes=("The ledger closes the balance sheet each quarter. The lower correlation after 2022 comes from items the "
                 "ledger does not model: hedge accounting, the AFS-to-HTM transfer and the Union Bank acquisition."))
chart(s, XL_CHART_TYPE.LINE, year_labels(ac["qtr"]), [("USB reported", ac["actual"]), ("Our ledger", ac["model"])],
      0.6, 1.7, 8.4, 4.65, [USB, MODEL], yfmt="0", skip=4)
for i, (w, c, why) in enumerate([("Test A 2015–22", corr["oos"], "USB had almost no hedges"),
                                ("Validation 2022–25", corr["dev"], "hedges, AFS → HTM, Union Bank"),
                                ("Test B 2025–26", corr["holdout"], "three quarters only")]):
    yy = 1.8 + i * 1.5
    box(s, 9.4, yy, 3.3, 1.3)
    text(s, f"{c:.2f}", 9.65, yy + 0.12, 1.3, 0.7, size=32, bold=True, color=MODEL if i == 0 else MUTED, font=HEAD)
    text(s, f"correlation, {w}", 10.95, yy + 0.2, 1.65, 0.6, size=13)
    text(s, why, 9.65, yy + 0.85, 2.95, 0.35, size=12, color=MUTED, italic=True)

# ================================================================== C1 equations (v8)
s = slide("C1: state equations of the balance sheet",
          "One quarter, $bn. Every cash flow lands in reserves; securities change only by trades and price",
          notes=("State: holdings x (5 buckets), pledged e, borrowing b, line k, swaps h, equity E, AOCI A. D and C are "
                 "duration and convexity (MBS convexity negative). The identity is asserted to 1e-6 after every quarter "
                 "and unit-tested; run on USB's own book the ledger reproduces USB's reported AOCI in unhedged years."))
eqs = [("Securities", MODEL, "xᵢ,t+1 = xᵢ,t + Buyᵢ − Sellᵢ + ΔMVᵢ", "ΔMVᵢ = −(Dᵢ·Δyᵢ − ½·Cᵢ·Δyᵢ²)·xᵢ,t"),
       ("Cash (reserves)", MODEL, "Ct+1 = Ct + Sales − Purchases + Δb − TC + coupons − funding − fee",
        "      + swap interest + swap margin − tax + ΔNF + other equity flows"),
       ("Liabilities", USB, "bt+1 = bt + new borrowing − repayment + execution borrowing",
        "Deposits, other liabilities: from the Call Report (exogenous)"),
       ("Equity, AOCI, capital", USBH, "Et+1 = Et + (1 − τ)·Πt + ΔE_other,   Πt = NII + ΣΔMV + swap MV − TC",
        "Aᵢ,t+1 = Aᵢ,t(1 − sold shareᵢ) + ΔMVᵢ;   CET1 = CET1_USB + Σ after-tax earnings gap")]
for i, (t, c, e1, e2) in enumerate(eqs):
    x = 0.6 + (i % 2) * 6.15; y = 1.7 + (i // 2) * 2.0
    box(s, x, y, 5.95, 1.8)
    text(s, t, x + 0.3, y + 0.15, 5.4, 0.4, size=17, bold=True, color=c)
    text(s, e1, x + 0.3, y + 0.65, 5.45, 0.5, size=14, bold=True)
    text(s, e2, x + 0.3, y + 1.15, 5.45, 0.5, size=13, color=MUTED)
box(s, 0.6, 5.8, 12.1, 0.65, fill=NAVY)
text(s, "Identity, checked every quarter:   Σᵢ xᵢ,t+1 − bt+1  =  NFt+1 + Et+1      (A = L + E)", 0.9, 5.8, 11.6, 0.65,
     size=17, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)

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
          "Worst cash margin by day n, Test A 2015–22, $bn: cash obtainable minus stressed outflow due (common yardstick)",
          notes=("The yardstick applies USB's worst realised quarter (−4.1%) to every strategy, so it is harsher than the "
                 "model's own F2 quantile in some quarters; that is why the main strategy shows −0.4 on day 7 without "
                 "breaching its own constraint. Outflow due by day 1/7/30/90: 20/40/70/100%. Reserves count "
                 "from day 0, Treasuries T+1, the committed line from day 30, MBS after about 30 days (TBA settlement)."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Day 1", "Day 7", "Day 30", "Day 90"],
      [("USB actual", nd["M0"]), ("Model without nodes", nd["VAR-XGB"]), ("Model with nodes (main)", nd[MAIN])],
      0.6, 1.7, 8.2, 4.65, [USB, PALE, MODEL], labels=True, yfmt="0", gap=50)
box(s, 9.2, 1.8, 3.5, 4.45)
bullets(s, [f"Without nodes most liquidity sat in MBS, which takes ~30 days to become cash: {nd['VAR-XGB'][1]:.1f}bn on day 7.",
            "Since the liquidity fix (PR #3): reserves ≥ 3.6% of deposits, and the committed line counts only from day 30.",
            "Cost: $0.23bn over 30 quarters (multi-period P&L 4.06 → 3.83)."], 9.45, 2.0, 3.1, 4.1, size=15)

# ================================================================== execution (v8)
fw = D["forward"]; di = D["dedimm"]
s = slide("Execution: from the optimal book to trades and cash",
          "Left: the 2026Q3 ticket from USB's actual book, $bn. Right: the intra-quarter funding ladder",
          notes=("C2 outputs target holdings; the ticket is the difference from the current book, within the 25% "
                 "turnover limit. Inside the quarter every outflow is assumed to arrive before any inflow; if cash would "
                 "go negative the treasury follows the ladder. Unresolved shortfalls would need the discount window and "
                 "are reported, never netted away; there were none."))
u, m = fw["M0"], fw[MAIN]
rows = [["Instrument", "USB now", "Target", "Ticket"]]
for lab, k in [("Reserves", "x_res"), ("2y notes", "x_n2y"), ("5y notes", "x_n5y"), ("Agency MBS", "x_mbs"),
               ("Secured borrowing", "borrow"), ("5y pay-fixed swaps", "swap_notional")]:
    d = m[k] - u[k]
    rows.append([lab, f"{u[k]:.1f}", f"{m[k]:.1f}", "–" if abs(d) < 0.05 else f"{d:+.1f}"])
table(s, rows, 0.6, 1.7, 5.6, [2.3, 1.1, 1.1, 1.1], row_h=0.5, size=13, bold_cells=((2, 3), (6, 3)))
for i, (t, d) in enumerate([("Draw committed line", "same day"), ("Sell T-bills", "T+1"),
                            ("Repo / FHLB within collateral", "same day"), ("Sell 2y, then 5y notes", "T+1"),
                            ("Sell agency MBS (TBA)", "~1 month")]):
    y = 1.75 + i * 0.72
    badge(s, 6.7, y, 0.52, str(i + 1), MODEL if i < 3 else USBH, size=16)
    text(s, t, 7.4, y, 3.6, 0.52, size=15, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, d, 11.0, y, 1.7, 0.52, size=13, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)
for i, (lab, k) in enumerate(W3):
    e = di[k][MAIN]
    x = 0.6 + i * 4.1
    box(s, x, 5.45, 3.8, 0.9)
    text(s, f"{lab}: {e['exec_q']} quarters, ${e['raised']:.1f}bn raised, ${e['exec_mn']:.0f}mn cost, 0 unresolved",
         x + 0.2, 5.45, 3.45, 0.9, size=13, anchor=MSO_ANCHOR.MIDDLE)
note(s, "Ticket: buy $19.9bn of 2y notes funded from reserves, enter $8.5bn of pay-fixed swaps. Repo-shut stress: gaps "
        "closed by note and MBS sales, still 0 unresolved.", 6.45)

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
          notes=("Test A 2015–22: the reduction is significant against both benchmarks. Validation 2022–25: significant against the unhedged "
                 "benchmark only, and it disappears against USB with its hedges."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("USB actual (M0)", [M[k]["M0"]["pnl_vol"] for _, k in W3]),
       ("USB with its hedges (M0-H)", [M[k]["M0-H"]["pnl_vol"] for _, k in W3]),
       ("Model", [M[k][MAIN]["pnl_vol"] for _, k in W3])],
      0.6, 1.7, 7.3, 4.65, [USB, USBH, MODEL], labels=True, fmt="0.00", ymin=0, yfmt="0.0", gap=50)
fmt = lambda b, k: f"{b[k + '_diff']:+.2f} [{b[k + '_lo90']:.2f}, {b[k + '_hi90']:.2f}]"  # noqa: E731
sig = lambda b, k: b[k + "_hi90"] < 0 or b[k + "_lo90"] > 0  # noqa: E731
spec = [("USB: volatility", "M0", "vol"), ("USB hedged: volatility", "M0-H", "vol"), ("USB: cum. P&L", "M0", "cum")]
rows = [["Model minus …", "Test A", "Validation"]] + [[lab, fmt(B["oos"][v], k), fmt(B["dev"][v], k)] for lab, v, k in spec]
bold = {(i + 1, j + 1) for i, (_, v, k) in enumerate(spec) for j, w in enumerate(["oos", "dev"]) if sig(B[w][v], k)}
table(s, rows, 8.2, 1.8, 4.5, [1.6, 1.45, 1.45], row_h=0.62, size=12, bold_cells=bold)
text(s, "Block bootstrap, 90% intervals. Bold teal: interval excludes zero.", 8.2, 4.4, 4.5, 0.5, size=12, color=MUTED, italic=True)
text(s, f"Validation 2022–25: with its swaps, USB's net duration is {md['M0-H']['avg_duration_net_of_swaps']:.2f} years vs the model's "
        f"{md[MAIN]['avg_duration_net_of_swaps']:.2f}: the same risk.", 8.2, 5.0, 4.5, 1.1, size=15, bold=True, color=NAVY)

# ================================================================== 14 rate regime
s = slide("Where the difference comes from: rising-rate quarters",
          "Model minus USB, cumulative pool P&L by the 5-year yield move in the quarter, $bn",
          notes=("If rates had fallen steadily, the return comparison would probably reverse; the volatility and capital "
                 "advantages would remain. That is why risk, not return, is the main claim."))
dif = lambda w: [round(M[w][MAIN][f"pnl_{k}_rates"] - M[w]["M0"][f"pnl_{k}_rates"], 2) for k in ("rising", "flat", "falling")]  # noqa: E731
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Rising (> +25bp)", "Flat", "Falling (< −25bp)"],
      [("Test A 2015–22", dif("oos")), ("Validation 2022–25", dif("dev"))], 0.6, 1.7, 7.6, 4.65, [MODEL, USB], labels=True,
      fmt="+0.0;−0.0", yfmt="0", gap=50)
box(s, 8.6, 1.8, 4.1, 4.45)
bullets(s, [f"Quarters in Test A 2015–22: {mo['M0']['n_rising']:.0f} rising, {mo['M0']['n_flat']:.0f} flat, {mo['M0']['n_falling']:.0f} falling.",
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
rows = [["Validation avg, $bn", "USB", "Model"],
        ["Agency MBS", f"{md['M0']['avg_mbs']:.1f}", f"{md[MAIN]['avg_mbs']:.1f}"],
        ["Pay-fixed swaps", f"{md['M0-H']['avg_swaps']:.1f}*", f"{md[MAIN]['avg_swaps']:.1f}"],
        ["Cash + T-bills", f"{md['M0']['avg_cash_bills']:.1f}", f"{md[MAIN]['avg_cash_bills']:.1f}"],
        ["Secured borrowing", f"{md['M0']['avg_borrow']:.1f}", f"{md[MAIN]['avg_borrow']:.1f}"],
        ["Net duration, Test A (yrs)", f"{mo['M0']['avg_duration_net_of_swaps']:.2f}", f"{mo[MAIN]['avg_duration_net_of_swaps']:.2f}"]]
table(s, rows, 9.0, 1.8, 3.7, [2.0, 0.85, 0.85], row_h=0.58, size=12)
text(s, "* USB's disclosed hedges (M0-H)", 9.0, 5.4, 3.7, 0.3, size=12, color=MUTED, italic=True)

# ================================================================== composition (v8)
dv = D["metrics"]["dev"]
s = slide("Model vs USB: more hedged MBS, less idle cash, less borrowing",
          "Average holdings, Validation 2022Q3–2025Q3, $bn (swaps are notional, not balance-sheet assets)",
          notes=("USB's swap figure is its disclosed pay-fixed fair-value-hedge notional (10-K/10-Q). The model buys "
                 "carry in agency MBS and hedges much of its rate risk with swaps, keeps less idle cash, and repays "
                 "secured borrowing."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Agency MBS", "Pay-fixed swaps", "Cash + T-bills", "Secured borrowing"],
      [("USB", [dv["M0"]["avg_mbs"], dv["M0-H"]["avg_swaps"], dv["M0"]["avg_cash_bills"], dv["M0"]["avg_borrow"]]),
       ("Model", [dv[MAIN]["avg_mbs"], dv[MAIN]["avg_swaps"], dv[MAIN]["avg_cash_bills"], dv[MAIN]["avg_borrow"]])],
      0.6, 1.7, 8.2, 4.65, [USB, MODEL], labels=True, fmt="0", ymin=0, yfmt="0", gap=60)
for i, (big, lab) in enumerate([(f"+{dv[MAIN]['avg_mbs'] - dv['M0']['avg_mbs']:.0f}", "$bn more agency MBS for carry"),
                                (f"+{dv[MAIN]['avg_swaps'] - dv['M0-H']['avg_swaps']:.0f}", "$bn more pay-fixed swaps to hedge it"),
                                (f"−{dv['M0']['avg_borrow'] - dv[MAIN]['avg_borrow']:.0f}", "$bn less secured borrowing")]):
    stat(s, 9.2, 1.75 + i * 1.55, 3.5, big, lab, h=1.4)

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
        f"≤ $0.09bn. Lowest post-stress CET1, Test A 2015–22: model {mo[MAIN]['min_cet1_post_shock']:.1f}%, USB "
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
s = slide("Robustness: the Test A risk result survives every check",
          "Volatility difference vs USB, Test A 2015–22, $bn per quarter (negative = model less volatile); single-period strategy",
          notes=("The grid varies forecasts, MBS assumptions, execution stress, collateral and the frozen pre-2022 LCR rates. "
                 "Without swaps the model still cuts volatility (−0.89), by holding shorter securities instead. The table "
                 "shows the multi-period main strategy under a higher LCR floor and other planning horizons."))
labs = ["Base case"] + [REN.get(r["check"], r["check"]) for r in rob]
vals = [base5["vol_vs_M0"]] + [r["vol_vs_M0"] for r in rob]
chart(s, XL_CHART_TYPE.BAR_CLUSTERED, labs, [("Volatility difference vs USB", vals)], 0.6, 1.6, 8.2, 4.8, [MODEL],
      labels=True, fmt="0.00", legend=False, yfmt="0.0", gap=35, cat_size=10, reverse=True)
sr = D["sens"]["rows"]
g = lambda c, w: next((f"{r['cum']:.2f}" for r in sr if r["case"] == c and r["w"] == w), "—")  # noqa: E731
rows = [["Main, cum. P&L $bn", "Test A", "Valid.", "Test B"],
        ["Base case"] + [f"{D['sens']['base'][w]:.2f}" for w in ("oos", "dev", "holdout")],
        ["LCR ≥ 110%"] + [g("LCR minimum 110%", w) for w in ("oos", "dev", "holdout")],
        ["LCR ≥ 120%"] + [g("LCR minimum 120%", w) for w in ("oos", "dev", "holdout")],
        ["Plan 1 quarter", g("Planning horizon 1 quarter", "oos"), "—", "—"],
        ["Plan 8 quarters", "—", g("Planning horizon 8 quarters", "dev"), "—"]]
table(s, rows, 9.1, 1.8, 3.6, [1.35, 0.75, 0.75, 0.75], row_h=0.55, size=12)
text(s, f"Every bar stays below zero (range {min(vals):.2f} to {max(vals):.2f}).", 9.1, 5.3, 3.6, 0.8, size=15, bold=True, color=NAVY)

# ================================================================== dedication vs immunization (v8)
s = slide("Bond dedication protects timing; immunization protects value",
          "Same LP, same data; DED pays the stressed outflow from cash and bills, IMM sets net duration to zero",
          notes=("Dedication buys timing safety cheaply: about the same P&L and two to three times the survival margin; "
                 "we adopt its time structure as the payment-node layer. Immunization wins when rates rise and gives up "
                 "carry otherwise; immunizing only the securities book leaves the bank exposed through deposit duration."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("Main model", [di[k][MAIN]["vol"] for _, k in W3]), ("Dedication", [di[k]["DED"]["vol"] for _, k in W3]),
       ("Immunization", [di[k]["IMM"]["vol"] for _, k in W3])],
      0.6, 1.7, 4.0, 4.3, [MODEL, PALE, USBH], labels=True, fmt="0.00", ymin=0, yfmt="0.0", gap=50,
      title="P&L volatility, $bn", cat_size=10)
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, WL,
      [("Main model", [di[k][MAIN]["surv"] for _, k in W3]), ("Dedication", [di[k]["DED"]["surv"] for _, k in W3]),
       ("Immunization", [di[k]["IMM"]["surv"] for _, k in W3])],
      4.75, 1.7, 4.0, 4.3, [MODEL, PALE, USBH], labels=True, fmt="0", ymin=0, yfmt="0", gap=50,
      title="Min survival margin, $bn", cat_size=10)
rows = [["Cum. P&L, $bn", "Main", "DED", "IMM"]] + [
    [lab.split()[0] + " " + lab.split()[1], f"{di[k][MAIN]['pnl']:.2f}", f"{di[k]['DED']['pnl']:.2f}", f"{di[k]['IMM']['pnl']:.2f}"]
    for lab, k in W3]
table(s, rows, 8.95, 1.75, 3.75, [1.35, 0.8, 0.8, 0.8], row_h=0.5, size=12)
bullets(s, ["DED: same return, 2–3× the survival margin → adopted as payment nodes.",
            "IMM: near-zero risk; −$4.7bn carry when rates fell.",
            "Assets-only immunization ignores deposit duration."], 8.95, 3.95, 3.75, 2.3, size=13)
note(s, "Worst IRRBB capital hit: main 213bp, IMM 11bp (Test A). Dedication needs $12–33bn more borrowing to keep MBS carry.", 6.4)

# ================================================================== ML decision value (v8)
s = slide("Machine learning buys insurance, not return",
          "Same C1/C2, only the forecasts swapped (src/ml_value.py). Survival constraint binds only when collateral is scarce",
          notes=("Base setting: the LCR binds and the 90-day survival constraint never does, so the three F2 models give "
                 "identical decisions (removing the LCR does not change that). Scarce setting: lendable loans 10%, survival "
                 "floor 5% of deposits. There USB's own history under-reserves and fails the common stress; the peer "
                 "XGB tail passes; the linear tail is more conservative and costs $0.9bn of P&L. F1 centres change "
                 "allocations by up to $34bn but outcomes by about $0.6bn or less."))
k3 = [("USB own history", "VAR-U1"), ("Peer XGB (main)", "VAR-XGB"), ("Peer linear QR", "VAR-LIN")]
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [a for a, _ in k3],
      [("Min survival margin", [mv[f"scarce|dev|{b}"]["surv"] for _, b in k3])],
      0.6, 1.7, 5.4, 4.6, [MODEL], labels=True, fmt="0.0", yfmt="0", gap=70,
      title="F2 tail choice · scarce collateral · Validation · $bn")
ser = s.shapes[-1].chart.plots[0].series[0]
pt = ser.points[0]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb = RED
dpt = ser._element.get_or_add_dPt_for_point(0)
inv = etree.Element(qn("c:invertIfNegative")); inv.set("val", "0"); dpt.find(qn("c:idx")).addnext(inv)
rows = [["Allocation moved vs main, $bn", "Test A", "Valid.", "Test B"]]
for lab, k in [("F1 → forward curve", "FWD-XGB"), ("F1 → no change", "RW-XGB"), ("F1 → XGBoost", "XGB-XGB"),
               ("F2 → linear QR", "VAR-LIN"), ("F2 → own history", "VAR-U1")]:
    rows.append([lab] + [f"{D['mla'][f'base|{w}|{k}']:.1f}" for w in ["oos", "dev", "holdout"]])
table(s, rows, 6.4, 1.75, 6.3, [2.9, 1.1, 1.1, 1.2], row_h=0.48, size=12)
bullets(s, ["F1 moves the book but not the outcome: every centre within about $0.6bn of cum. P&L.",
            "F2 matters only when its constraint binds; then own history fails the stress (−$4.7bn)."],
        6.4, 4.85, 6.3, 1.4, size=14)

# ================================================================== energy case (v8)
eq = {(r["outcome_qtr"], r["strategy"]): r for r in D["energy_q"]}
s = slide("Case study: the 2026 energy shock hit a frozen model",
          "Brent $63 → $117 → $124, CPI 2.4% → 4.2%, 2y yield +130bp. Models frozen at the end of 2025Q4",
          notes=("No refitting. The model's MBS carry was hedged (swaps $23bn → $51bn), so its 2026Q3 market-value loss was "
                 "$1.1bn against $2.75bn for USB's book. F2 raises USB's deposit stress as rates rise. The forward test "
                 "outcome is pending; the price-only mark to 9 Dec 2026 excludes carry and is not the pre-registered score."))
s.shapes.add_picture(str(HERE.parent / "results" / "fig_energy_case.png"), Inches(0.6), Inches(1.55), width=Inches(12.1))
tot = {nm: sum(eq[(q_, nm)]["pnl_bn"] for q_ in ["2026Q1", "2026Q2", "2026Q3"]) for nm in ["Model", "USB actual", "USB + its swaps"]}
for i, (big, lab, c) in enumerate([
        (f"{tot['Model']:+.2f}", f"$bn model, 3 quarters (USB {tot['USB actual']:+.2f}, with swaps {tot['USB + its swaps']:+.2f})", MODEL),
        (f"{D['energy_f2'][1]['F2_XGB_q05_pct']:.1f}%", f"F2 5% deposit quantile under the 2026 move (own history stuck at {D['energy_f2'][1]['USB_own_history_q05_pct']:.2f}%)", USB),
        (f"{D['energy_fwd'][0]['total_mv_bn']:+.2f}", f"$bn price-only mark of the forward book to 9 Dec (USB {D['energy_fwd'][1]['total_mv_bn']:+.2f}); not the official score", USBH)]):
    stat(s, 0.6 + i * 4.1, 5.4, 3.8, big, lab, color=c, h=1.45)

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
          notes=("These changes made the claims smaller and easier to defend. The Validation 2022–25 risk claim is withdrawn; the "
                 "Test A 2015–22 claim survives every benchmark."))
for i, (t, d, r, c) in enumerate([
        ("LCR rules", "Level 2 ≤ 40% of HQLA; Ginnie Mae MBS count as Level 1", "Test A 2015–22 P&L 3.96 → 3.79; risk result unchanged", MODEL),
        ("Benchmark hedges", "M0-H adds USB's disclosed pay-fixed swaps (10-K / 10-Q)", "Validation 2022–25 risk advantage disappears; Test A 2015–22 holds", USBH),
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
        ("Supported", MODEL, ["Lower P&L volatility than USB in Test A 2015–22, significant against both benchmarks",
                              "All three layers hold in every quarter of every window",
                              "Robust to LCR buffers, forecasts, MBS assumptions and execution stress"]),
        ("Not supported", RED, ["A return advantage: positive but never significant",
                                "Lower risk than USB after 2022, once USB's hedges are counted",
                                "Forecasting skill: F1 does not beat the forward curve",
                                "A return gain from ML: its value is a better tail when collateral is scarce"]),
        ("Caveats", MUTED, ["Every historical period had been seen before the final design; only the forward test is clean",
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
