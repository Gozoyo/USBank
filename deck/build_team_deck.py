"""Edit the team deck (B, Google Slides export) in place: keep its style and story, replace the
architecture / models / risk / evidence parts with v8 content and current numbers.

Run:  python deck/build_team_deck.py "<path to team deck .pptx>"
      -> deck/USB_ALM_team_deck_v8.pptx     (the input file is never overwritten)
Numbers come from deck/deck_data.json (python deck/deck_data.py) and results/.
"""
import copy
import io
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
RES = HERE.parent / "results"
D = json.loads((HERE / "deck_data.json").read_text())
MAIN = "VAR-XGB-MP-CF"
M = D["metrics"]
W3 = [("2015–22", "oos"), ("2022–25", "dev"), ("2025Q4–26Q2", "holdout")]

rgb = RGBColor.from_string
NAVY, TEAL, KICK, INK, MUTED = rgb("142B49"), rgb("008F83"), rgb("00766C"), rgb("1B2533"), rgb("526170")
CARD, BG, WHITE, HILITE = rgb("EDF2F6"), rgb("FBFCFD"), rgb("FFFFFF"), rgb("E3F3EF")
C_M0, C_M0H, C_MOD, ORANGE, RED = rgb("BCC4CC"), rgb("7FB2E0"), rgb("008F83"), rgb("C46A1E"), rgb("C0392B")
FONT = "Arial"

prs = Presentation(sys.argv[1])
ORIG = list(prs.slides)                      # B's slides, 0-based
LAYOUT = prs.slide_layouts[0]


# ------------------------------------------------------------------ primitives (B style)
def text(s, content, x, y, w, h, size=16, color=INK, bold=False, italic=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = content if isinstance(content, list) else [content]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = para if isinstance(para, list) else [(para, {})]
        for t, o in runs:
            r = p.add_run(); r.text = t
            f = r.font
            f.name, f.size, f.bold, f.italic = FONT, Pt(o.get("size", size)), o.get("bold", bold), italic
            f.color.rgb = o.get("color", color)
        if i:
            p.space_before = Pt(6)
    return tb


def bullets(s, items, x, y, w, h, size=15, color=INK, gap=8):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, t in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(Emu(Inches(0.22)))); pPr.set("indent", str(-Emu(Inches(0.22))))
        bu = etree.SubElement(pPr, qn("a:buFont")); bu.set("typeface", "Arial")
        bc = etree.SubElement(pPr, qn("a:buChar")); bc.set("char", "•")
        runs = t if isinstance(t, list) else [(t, {})]
        for tt, o in runs:
            r = p.add_run(); r.text = tt
            r.font.name, r.font.size, r.font.color.rgb = FONT, Pt(size), o.get("color", color)
            r.font.bold = o.get("bold", False)
        p.space_after = Pt(gap)
    return tb


def rect(s, x, y, w, h, fill=CARD, line=None, shape=MSO_SHAPE.RECTANGLE):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line; sh.line.width = Pt(1)
    sh.shadow.inherit = False
    return sh


def card(s, x, y, w, h, accent=TEAL, fill=CARD):
    """B's card: tinted box with a teal rule along the top."""
    rect(s, x, y, w, h, fill=fill)
    ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y + 0.02), Inches(x + w), Inches(y + 0.02))
    ln.line.color.rgb = accent; ln.line.width = Pt(2.5)


def arrow(s, x1, y1, x2, y2, color=TEAL, width=2.25):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color; c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    te = etree.SubElement(ln, qn("a:tailEnd")); te.set("type", "triangle"); te.set("w", "med"); te.set("len", "med")
    return c


def table(s, rows, x, y, col_w, row_h=0.42, size=13, hi_rows=(), bold_col0=True):
    shp = s.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(sum(col_w)), Inches(row_h * len(rows)))
    tbl = shp.table
    tblPr = tbl._tbl.tblPr
    for k in ("bandRow", "firstRow"):
        tblPr.set(k, "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"      # "No style, table grid"
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(cw)
    for i, r in enumerate(rows):
        tbl.rows[i].height = Inches(row_h)
        for j, v in enumerate(r):
            c = tbl.cell(i, j)
            c.fill.solid()
            c.fill.fore_color.rgb = NAVY if i == 0 else (HILITE if i in hi_rows else (WHITE if i % 2 else rgb("F3F6F9")))
            c.margin_left = c.margin_right = Inches(0.1); c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame; tf.word_wrap = True
            p = tf.paragraphs[0]; p.text = ""
            run = p.add_run(); run.text = str(v)
            run.font.name, run.font.size = FONT, Pt(size)
            run.font.bold = i == 0 or (j == 0 and bold_col0)
            run.font.color.rgb = WHITE if i == 0 else INK
            tcPr = c._tc.get_or_add_tcPr()
            for k_, edge in enumerate(("a:lnL", "a:lnR", "a:lnT", "a:lnB")):   # thin light grid, before the fill
                ln = etree.Element(qn(edge)); ln.set("w", "6350"); tcPr.insert(k_, ln)
                sf = etree.SubElement(ln, qn("a:solidFill")); cl = etree.SubElement(sf, qn("a:srgbClr")); cl.set("val", "DDE3EA")
    return tbl


def chart(s, kind, cats, series, x, y, w, h, colors, labels=True, fmt="0.00", ymin=None, ymax=None, yfmt=None,
          title=None, gap=60, legend=True, cat_size=12, skip=None, overlap=None):
    cd = CategoryChartData(); cd.categories = cats
    for nm, vals in series:
        cd.add_series(nm, vals)
    ch = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    ch.font.name, ch.font.size, ch.font.color.rgb = FONT, Pt(12), MUTED
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM; ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(12); ch.legend.font.color.rgb = INK
    ch.has_title = bool(title)
    if title:
        ch.chart_title.text_frame.text = title
        f = ch.chart_title.text_frame.paragraphs[0].runs[0].font
        f.size, f.bold, f.color.rgb, f.name = Pt(14), True, NAVY, FONT
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb("E1E6EC"); va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background(); va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.font.size = Pt(11)
    if yfmt:
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = yfmt, False
    if ymin is not None:
        va.minimum_scale = ymin
    if ymax is not None:
        va.maximum_scale = ymax
    ca.format.line.color.rgb = rgb("C9D1DA"); ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.tick_labels.font.size = Pt(cat_size); ca.tick_labels.font.color.rgb = INK
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    if skip:
        ax = ca._element; nm = ax.find(qn("c:noMultiLvlLbl"))
        for tag in ("c:tickLblSkip", "c:tickMarkSkip"):
            e = etree.Element(qn(tag)); e.set("val", str(skip))
            nm.addprevious(e) if nm is not None else ax.append(e)
    plot = ch.plots[0]
    line = kind == XL_CHART_TYPE.LINE
    if not line:
        plot.gap_width = gap
        plot.overlap = overlap if overlap is not None else (-5 if len(series) > 1 else 0)
    for ser, c in zip(plot.series, colors):
        if line:
            ser.format.line.color.rgb = c; ser.format.line.width = Pt(2.5); ser.smooth = False
            ser.marker.style = XL_MARKER_STYLE.NONE
        else:
            ser.format.fill.solid(); ser.format.fill.fore_color.rgb = c; ser.invert_if_negative = False
    if labels and not line:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked = fmt, False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.size, dl.font.color.rgb, dl.font.bold = Pt(12), INK, True
    return ch


# Equations: rendered with matplotlib mathtext (Computer Modern), placed as transparent PNGs, so
# they display identically in PowerPoint, Keynote, Google Slides and PDF.
plt.rcParams["mathtext.fontset"] = "cm"


def eq(s, tex, x, y, h=None, size=22, color="#142B49", maxw=None):
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0, 0, f"${tex}$", fontsize=size, color=color)
    buf = io.BytesIO()
    fig.savefig(buf, dpi=300, transparent=True, bbox_inches="tight", pad_inches=0.03, format="png")
    plt.close(fig)
    buf.seek(0)
    from PIL import Image
    im = Image.open(buf); wpx, hpx = im.size; buf.seek(0)
    w_in, h_in = wpx / 300 * (size / 22) * 0 + wpx / 300, hpx / 300     # natural size at this font size
    scale = 1.0
    if maxw and w_in > maxw:
        scale = maxw / w_in
    pic = s.shapes.add_picture(buf, Inches(x), Inches(y), width=Inches(w_in * scale), height=Inches(h_in * scale))
    return pic


def new(kicker, title, sub=None, notes=None):
    s = prs.slides.add_slide(LAYOUT)
    for ph in list(s.placeholders):
        ph._element.getparent().remove(ph._element)
    bg = s.background.fill; bg.solid(); bg.fore_color.rgb = BG
    text(s, kicker, 0.89, 0.72, 11.9, 0.26, size=14, bold=True, color=KICK)
    text(s, title, 0.89, 1.07, 11.9, 0.49, size=30, bold=True, color=NAVY)
    if sub:
        text(s, sub, 0.89, 1.68, 11.6, 0.35, size=16, color=MUTED)
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    return s


def foot(s, t):
    text(s, t, 0.89, 6.84, 10.9, 0.3, size=12, color=MUTED)


def pic(s, name, x, y, w):
    return s.shapes.add_picture(str(RES / name), Inches(x), Inches(y), width=Inches(w))


m_oos, m_dev, m_ho = M["oos"], M["dev"], M["holdout"]
B = D["boot"]
NEW = {}       # key -> slide

# ================================================================== 02 SOLUTION · architecture
s = new("02 · SOLUTION", "System Architecture",
        notes=("Read left to right. Public data feed two forecasting models. F1 gives rate scenarios, and each "
               "scenario's rate move is also an input to F2, so deposit stress rises when rates rise. C2 chooses the "
               "book under three hard risk layers. C1 then books the quarter that actually happened and hands the "
               "new balance sheet back to C2 for the next decision. Nothing realised after the decision date enters it."))
data = [("Market data · FRED", "Treasury curve 1m–30y, fed funds, IORB, mortgage rate, VIX, oil, CPI, jobs"),
        ("Peer banks · FDIC", "Call Reports, 318 banks, 2005–2026, 20,636 bank-quarters"),
        ("USB filings", "USBNA Call Report, LCR disclosures, 10-K/10-Q swap notes")]
for i, (t, d) in enumerate(data):
    y = 2.25 + i * 1.3
    card(s, 0.6, y, 2.75, 1.12, accent=MUTED)
    text(s, t, 0.78, y + 0.13, 2.45, 0.3, size=13, bold=True, color=NAVY)
    text(s, d, 0.78, y + 0.45, 2.45, 0.65, size=11, color=INK)
text(s, "DATA", 0.6, 1.95, 2.7, 0.25, size=12, bold=True, color=MUTED)
text(s, "FORECAST", 3.95, 1.95, 2.6, 0.25, size=12, bold=True, color=MUTED)
text(s, "DECIDE  ·  ACCOUNT", 7.15, 1.95, 5.5, 0.25, size=12, bold=True, color=MUTED)
mods = [("F1", "Rate scenarios", "Nelson–Siegel + VAR → 5 curve paths + 6 BCBS shocks", 3.95, 2.25),
        ("F2", "Deposit stress", "Quantile XGBoost on peers → 5% deposit quantile per rate path", 3.95, 4.0)]
for k, t, d, x, y in mods:
    card(s, x, y, 2.55, 1.45)
    text(s, k, x + 0.18, y + 0.14, 0.6, 0.3, size=14, bold=True, color=KICK)
    text(s, t, x + 0.75, y + 0.14, 1.75, 0.3, size=14, bold=True, color=NAVY)
    text(s, d, x + 0.18, y + 0.55, 2.25, 0.85, size=12)
card(s, 7.15, 2.25, 2.6, 3.2)
text(s, "C2", 7.33, 2.39, 0.6, 0.3, size=14, bold=True, color=KICK)
text(s, "Optimiser", 7.9, 2.39, 1.8, 0.3, size=14, bold=True, color=NAVY)
bullets(s, ["Max expected return over 4 quarters", "Layer 1 cash flow", "Layer 2 LCR ≥ 100%", "Layer 3 capital",
            "Execute quarter 1, re-plan"], 7.33, 2.85, 2.35, 2.5, size=12, gap=5)
card(s, 10.35, 2.25, 2.4, 3.2)
text(s, "C1", 10.53, 2.39, 0.6, 0.3, size=14, bold=True, color=KICK)
text(s, "Ledger", 11.1, 2.39, 1.6, 0.3, size=14, bold=True, color=NAVY)
bullets(s, ["Books the realised quarter", "A = L + E every quarter", "NII, AOCI, tax, equity, CET1",
            "Intra-quarter cash path"], 10.53, 2.85, 2.15, 2.5, size=12, gap=5)
arrow(s, 3.35, 2.8, 3.95, 2.9)                        # FRED -> F1
arrow(s, 3.35, 4.1, 3.95, 4.6)                        # FDIC -> F2
arrow(s, 5.22, 3.7, 5.22, 4.0)                        # F1 -> F2 (rate path)
text(s, "rate path", 5.3, 3.7, 1.0, 0.25, size=10, color=MUTED)
arrow(s, 6.5, 2.95, 7.15, 2.95)                       # F1 -> C2
arrow(s, 6.5, 4.7, 7.15, 4.7)                         # F2 -> C2
text(s, "Δy(s)", 6.55, 2.65, 0.6, 0.25, size=10, color=MUTED)
text(s, "D(s)", 6.6, 4.4, 0.6, 0.25, size=10, color=MUTED)
arrow(s, 9.75, 3.35, 10.35, 3.35)                     # C2 -> C1 decision
arrow(s, 10.35, 4.35, 9.75, 4.35)                     # C1 -> C2 state
text(s, "book", 9.8, 3.05, 0.6, 0.25, size=10, color=MUTED)
text(s, "state", 9.8, 4.42, 0.6, 0.25, size=10, color=MUTED)
c = s.shapes.add_connector(MSO_CONNECTOR.ELBOW, Inches(3.35), Inches(5.45), Inches(8.45), Inches(5.45))
c.line.color.rgb = rgb("9AA6B2"); c.line.width = Pt(1.5); c.line.dash_style = 4
text(s, "USB's book, LCR rates, swap notionals → C1/C2 calibration and benchmarks", 3.5, 5.52, 6.5, 0.3, size=11, color=MUTED)
rect(s, 0.6, 6.0, 12.15, 0.6, fill=NAVY)
text(s, "Information clock: decide at the end of quarter t with market data to t, USB's book at t, peers and LCR to t−1 "
        "→ C1 books quarter t+1 → re-plan", 0.8, 6.0, 11.8, 0.6, size=13, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
NEW["arch"] = s

# ================================================================== DATA 1 · sources
s = new("02 · DATA", "Data: What Goes In",
        "All public, all quarterly or finer; every series enters only after its publication date",
        notes=("Three blocks. Market data from FRED drive F1 and the pricing in C1. The FDIC panel of 318 banks trains "
               "F2: USB alone has about 80 quarters and never had a run. USB's own Call Report, LCR disclosures and "
               "10-K swap notes set the starting book, the LCR calibration and the two USB benchmarks."))
rows = [["Source", "What we take", "Frequency", "Coverage", "Used in"],
        ["FRED Treasury curve", "1m–30y constant-maturity yields → Nelson–Siegel factors", "daily → month-end", "1962–2026", "F1, C1 prices"],
        ["FRED macro", "Fed funds, IORB, 30y mortgage, VIX, Brent, CPI, unemployment", "daily–monthly", "1954–2026", "F1, F2, C1 carry"],
        ["FDIC Call Reports", "318 banks: deposits, deposit mix, assets, capital, borrowing", "quarterly", "2005Q1–2026Q3", "F2 training"],
        ["USBNA Call Report", "Balance sheet, AFS by type, Ginnie share, pledged, CET1, RWA", "quarterly", "87 quarters", "C1, C2, USB book"],
        ["USB LCR disclosures", "HQLA, Level 2, net cash outflow and its components", "quarterly", "2022Q3–2026Q2", "Layer 2"],
        ["USB 10-K / 10-Q", "Pay-fixed fair-value-hedge swap notionals", "annual → quarterly", "2014–2026", "USB + hedges"]]
table(s, rows, 0.6, 2.2, [2.25, 4.9, 1.75, 1.6, 1.65], row_h=0.5, size=12)
card(s, 0.6, 5.85, 12.15, 0.85, accent=ORANGE)
text(s, [[("Known gaps  ", {"bold": True, "color": ORANGE}),
          ("LCR before 2022Q3: 2022Q3 rates held fixed · LCR 2023Q3 missing: carried forward · CET1 before 2014: "
           "not needed · 2023Q2 Union Bank merger quarter dropped from F2 · swap year-ends interpolated", {})]],
     0.8, 5.97, 11.8, 0.7, size=12)
NEW["data1"] = s

# ================================================================== DATA 2 · coverage and clock
s = new("02 · DATA", "Data Coverage, Gaps and the Information Clock",
        notes=("Grey and green bars are coverage; red hatching marks data that do not exist. The bottom band is the "
               "evaluation design. Before 2015 data only train the models. The dashed line is where the models "
               "were frozen. Ten automated tests check that no decision uses information from after its date."))
pic(s, "fig_timeline.png", 0.75, 1.7, 11.8)
NEW["data2"] = s

# ================================================================== F1 · how it works
s = new("03 · MODELS · F1", "F1: Where Could Rates Go Next Quarter?",
        "Summarise the curve in three numbers, forecast them, and turn forecast errors into scenarios",
        notes=("Step 1: every month-end the Treasury curve is fitted by Nelson–Siegel; L is the level, S the slope, C "
               "the curvature. Step 2: forecast the factors three months ahead; VAR is our main model, with the "
               "forward curve, random walk, AR, ACM-adjusted forwards and XGBoost as competitors. Step 3: shrink the "
               "VAR forecast toward no change with a weight learned in real time. Step 4: the scenario fan is the "
               "centre plus the 5th and 95th percentiles of past errors, plus the six regulatory IRRBB shocks."))
steps = [("1  Curve → 3 factors", r"y_t(\tau)=L_t+S_t\,\frac{1-e^{-\lambda\tau}}{\lambda\tau}+C_t\left(\frac{1-e^{-\lambda\tau}}{\lambda\tau}-e^{-\lambda\tau}\right)",
          "Nelson–Siegel, λ = 0.0609; level, slope, curvature"),
         ("2  Forecast the factors", r"f_{t+1}=c+A\,f_t+\varepsilon_t,\qquad f_t=(L_t,S_t,C_t)",
          "VAR(1), expanding window; rivals: forward curve, random walk, AR, ACM forwards, XGBoost"),
         ("3  Shrink toward no change", r"\tilde f_{k,t+h}=f_{k,t}+\lambda_{k,t}\,(\hat f^{\,VAR}_{k,t+h}-f_{k,t}),\quad \lambda_{k,t}\in[0,1]",
          "λ estimated in real time from past forecasts only"),
         ("4  Scenarios", r"s\in\{\tilde f,\ \tilde f\pm q^{L}_{5\%,95\%},\ \tilde f\pm q^{S}_{5\%,95\%}\}\ \cup\ \{6\ \mathrm{BCBS\ shocks}\}",
          "11 rate scenarios per quarter → C2, and their rate moves → F2")]
for i, (t, tex, d) in enumerate(steps):
    y = 2.2 + i * 1.15
    card(s, 0.6, y, 12.15, 1.02)
    text(s, t, 0.8, y + 0.15, 3.0, 0.35, size=15, bold=True, color=NAVY)
    text(s, d, 0.8, y + 0.52, 3.2, 0.5, size=11, color=MUTED)
    eq(s, tex, 4.2, y + 0.16, size=19, maxw=8.3)
NEW["f1a"] = s

# ================================================================== F1 · evidence
lm = D["lam"]; mv = D["mlv"]
s = new("03 · MODELS · F1", "F1: Nobody Beats the Forward Curve, So No Rate Bets",
        notes=("No model beats the forward curve, and the forward curve does not significantly beat no change "
               "either (DM t = −0.38). The real-time weight on VAR's level forecast is zero in every quarter, so the "
               "level forecast is simply no change; VAR only tilts the slope. We keep VAR because the scenario set "
               "needs a joint error distribution. With the forward curve as the centre, decisions move but outcomes "
               "do not; the main model was frozen before the holdout, so we keep it."))
f1 = D["f1"]
rows = [["RMSE, 3-month horizon (bp)", "2010–2025", "2026"]] + [
    [lab, f"{f1['dev'][k]:.1f}", f"{f1['holdout'][k]:.1f}"] for lab, k in
    [("Forward curve", "FWD"), ("Random walk (no change)", "RW"), ("F1 VAR (main)", "VAR"), ("F1 XGBoost", "XGB")]]
table(s, rows, 0.6, 1.95, [2.9, 1.25, 1.0], row_h=0.45, size=13, hi_rows=(1,))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Level", "Slope", "Curvature"],
      [(lab, [lm[k][c] for c in "LSC"]) for lab, k in W3], 6.6, 1.85, 6.15, 3.4, [C_M0, C_MOD, C_M0H],
      ymin=0, ymax=1, yfmt="0.0", title="Weight λ on the VAR forecast (0 = no change)", gap=70)
card(s, 0.6, 4.4, 5.75, 2.2)
bullets(s, ["Forward curve beats no change by only 0.6bp: not significant.",
            "λ(level) = 0 in every quarter: the level forecast is no change.",
            "F1's job is the scenario fan, not a rate bet."], 0.8, 4.62, 5.4, 1.95, size=14, gap=6)
rows = [["Same optimiser, centre = …", "2015–22 P&L / vol", "2022–25 P&L / vol"]] + [
    [lab, f"{mv[f'base|oos|{k}']['pnl']:.2f} / {mv[f'base|oos|{k}']['vol']:.2f}",
     f"{mv[f'base|dev|{k}']['pnl']:.2f} / {mv[f'base|dev|{k}']['vol']:.2f}"]
    for lab, k in [("VAR (main)", "VAR-XGB"), ("Forward curve", "FWD-XGB"), ("No change", "RW-XGB")]]
table(s, rows, 6.6, 5.35, [2.35, 1.9, 1.9], row_h=0.32, size=11)
NEW["f1b"] = s

# ================================================================== F2 · how it works
s = new("03 · MODELS · F2", "F2: How Much Could Deposits Fall in a Bad Quarter?",
        "A 5% quantile of next-quarter deposit growth, learned from 318 peer banks, for each rate scenario",
        notes=("Target: log deposit growth next quarter. We model the 5% quantile directly with quantile regression, "
               "linear and XGBoost, trained on large peer banks with USB left out, using only quarters already "
               "published. The rate scenario from F1 enters as the change in the 3-month and 10-year yields, alone "
               "and interacted with uninsured and non-interest-bearing deposit shares. The output is a grid that C2 "
               "reads for any rate scenario."))
card(s, 0.6, 2.2, 6.0, 1.45)
text(s, "Model", 0.8, 2.35, 2.0, 0.3, size=15, bold=True, color=NAVY)
eq(s, r"Q_{0.05}\left(g_{i,t+1}\ \middle|\ Z_{i,t},\ \Delta y^{3m}_{t+1}(s),\ \Delta y^{10y}_{t+1}(s)\right)", 0.8, 2.8, size=19, maxw=5.6)
card(s, 0.6, 3.8, 6.0, 1.3)
text(s, "Estimated by minimising the pinball loss", 0.8, 3.95, 5.6, 0.3, size=15, bold=True, color=NAVY)
eq(s, r"\min\ \sum_{i,t}\rho_{\tau}(g_{i,t+1}-\hat q_{i,t}),\qquad \rho_\tau(u)=u\,(\tau-\mathbf{1}\{u<0\})", 0.8, 4.4, size=17, maxw=5.6)
card(s, 0.6, 5.25, 6.0, 1.4)
text(s, "Output", 0.8, 5.4, 2.0, 0.3, size=15, bold=True, color=NAVY)
eq(s, r"D_{dep}(s)=\max\left(0,\,-Q_{0.05}(s)\right)\times \mathrm{Deposits}_t", 0.8, 5.85, size=18, maxw=5.6)
rows = [["Ingredient", "Choice"],
        ["Target g", "log deposit growth, t → t+1 (%)"],
        ["Training banks", "large peers (≥ $100bn), USB left out"],
        ["Bank drivers Z", "last growth, uninsured share, uninsured × fed funds, non-interest-bearing × hikes, size, equity, VIX"],
        ["Rate path", "Δ3m, Δ10y of scenario s, × deposit shares"],
        ["Estimators", "linear quantile regression; quantile XGBoost (main), fixed hyper-parameters"],
        ["No look-ahead", "trains on targets ≤ t−1; refit yearly"]]
table(s, rows, 6.85, 2.2, [1.75, 4.15], row_h=0.635, size=12)
NEW["f2a"] = s

# ================================================================== F2 · evidence
fo = D["f2_own"]; ef = D["energy_f2"]; fb = D["f2_breach"]
s = new("03 · MODELS · F2", "F2: Peers Show USB What Its Tail Looks Like",
        notes=("USB's own history has about 80 quarters and no run, so an empirical 5% quantile cannot reach a tail it "
               "never saw: it is breached 11.4% of the time against a 5% target. F2 is slightly conservative, 2.3%. "
               "In the 2022–23 rate-shock quarters, own history said −1.5%, peers said −3.9% and −4.7%. And F2 "
               "deepens the stress as rates rise; own history is one number for every scenario."))
for i, (big, lab, hi) in enumerate([(f"{fb['F2 (peer-trained, rate-conditional)']:.1f}%", "F2 (peer banks)", True),
                                   ("5%", "Target", False), (f"{fb['USB own history']:.1f}%", "USB's own history", False)]):
    y = 2.0 + i * 1.05
    rect(s, 0.6, y, 3.3, 0.92, fill=HILITE if hi else CARD)
    rect(s, 0.6, y, 0.07, 0.92, fill=TEAL if hi else NAVY)
    text(s, big, 0.85, y + 0.05, 2.9, 0.5, size=28, bold=True, color=TEAL if hi else NAVY)
    text(s, lab, 0.85, y + 0.57, 2.9, 0.3, size=13, bold=True)
text(s, "How often deposits fell below the 5% floor, 2015–2025", 0.6, 5.2, 3.3, 0.6, size=12, color=MUTED)
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["2022Q4", "2023Q1"],
      [("Realised", [fo[f"{q}|GX"]["y"] for q in ["2022Q4", "2023Q1"]]),
       ("USB own history", [fo[f"{q}|U1"]["q05"] for q in ["2022Q4", "2023Q1"]]),
       ("F2 peers", [fo[f"{q}|GX"]["q05"] for q in ["2022Q4", "2023Q1"]])],
      4.2, 1.85, 4.3, 4.4, [NAVY, C_M0, C_MOD], fmt="0.0", ymin=-6, ymax=0, yfmt="0", gap=60,
      title="Rate-shock quarters, %")
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["No change", "2026 move", "Fed +1pp"],
      [("USB own history", [r["USB_own_history_q05_pct"] for r in ef[:3]]),
       ("F2 peers", [r["F2_XGB_q05_pct"] for r in ef[:3]])],
      8.7, 1.85, 4.05, 4.4, [C_M0, C_MOD], fmt="0.0", ymin=-4, ymax=0, yfmt="0.0", gap=60,
      title="5% quantile by rate scenario, %")
foot(s, "Own history: short, no run, one number for every scenario. Peers: banks that went through 2022–23, and a tail that deepens as rates rise.")
NEW["f2b"] = s

# ================================================================== C1 · scope
s = new("03 · MODELS · C1", "C1: The Balance Sheet We Model",
        "U.S. Bank N.A., 2026Q2 Call Report, $bn: what the optimiser decides, what is given, what evolves",
        notes=("C2 decides only the liquidity pool, reserves plus AFS securities, plus secured borrowing and swaps. "
               "Loans, HTM, other assets and liabilities are read from each quarter's Call Report. Deposits are "
               "exogenous but stressed by F2. Equity starts at USB's equity and accumulates the strategy's own P&L. "
               "Because A = L + E, the pool must equal net funding plus borrowing plus equity."))
pic(s, "fig_balance_sheet_scope.png", 0.6, 2.05, 8.6)
card(s, 9.45, 2.2, 3.3, 4.35)
text(s, "Pool identity", 9.65, 2.38, 2.9, 0.3, size=15, bold=True, color=NAVY)
eq(s, r"x_{res}+\sum_{i}x_i=NF_t+b_t+E_t", 9.65, 2.85, size=18, maxw=2.95)
text(s, "with exogenous net funding", 9.65, 3.55, 2.9, 0.3, size=12, color=MUTED)
eq(s, r"NF_t=Dep_t+OL_t-HTM_t-Loans_t-OA_t", 9.65, 3.9, size=18, maxw=2.95)
bullets(s, ["Pool 2026Q2 = $154bn", "NF = $56bn", "Whatever deposits and loans do, the pool absorbs it"],
        9.65, 4.6, 2.95, 1.9, size=13, gap=5)
NEW["c1a"] = s

# ================================================================== C1 · state equations
s = new("03 · MODELS · C1", "C1: How the Balance Sheet Moves Each Quarter",
        "Every cash flow lands in reserves; securities change only by trades and price; the identity is checked every quarter",
        notes=("Securities are marked to market with duration and convexity; MBS convexity is negative. Cash collects "
               "every flow: coupons and reserve interest, funding cost, line fee, swap interest and variation margin, "
               "tax and net deposit flows. Equity grows with after-tax P&L. AOCI tracks unrealised price changes and is "
               "realised when securities are sold. CET1 excludes AOCI, as for a Category III bank. Run on USB's own "
               "book, the ledger reproduces USB's reported AOCI with correlation 0.84 in 2015–22."))
blocks = [("Securities", r"x_{i,t+1}=x_{i,t}+Buy_{i,t}-Sell_{i,t}+\Delta MV_{i,t},\qquad \Delta MV_{i,t}=-\left(D_i\,\Delta y_i-\frac{1}{2}C_i\,\Delta y_i^{2}\right)x_{i,t}"),
          ("Cash", r"C_{t+1}=C_t+Sales-Purch+\Delta b-TC+\frac{y_0\cdot x_t}{4}-\frac{(ff+s^b)\,b_t}{4}+\frac{(ff-y^{5y})\,h_t}{4}+v^{sw}h_t-Tax_t+\Delta NF_t"),
          ("Liabilities", r"b_{t+1}=b_t+NewBorrow_t-Repay_t+\Delta b^{exec}_t,\qquad Dep_{t+1},\ OL_{t+1}\ \mathrm{from\ the\ Call\ Report}"),
          ("Equity, AOCI", r"E_{t+1}=E_t+(1-\tau)\,\Pi_t,\qquad \Pi_t=NII_t+\sum_i\Delta MV_{i,t}+v^{sw}h_t-TC_t,\qquad A_{i,t+1}=A_{i,t}(1-sold_i)+\Delta MV_{i,t}")]
for i, (t, tex) in enumerate(blocks):
    y = 2.2 + i * 0.93
    card(s, 0.6, y, 12.15, 0.82)
    text(s, t, 0.8, y + 0.25, 1.9, 0.35, size=15, bold=True, color=NAVY)
    eq(s, tex, 2.75, y + 0.17, size=17, maxw=9.85)
rect(s, 0.6, 5.98, 12.15, 0.72, fill=NAVY)
text(s, "Check", 0.8, 5.98, 1.2, 0.72, size=15, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
eq(s, r"\sum_i x_{i,t+1}-b_{t+1}=NF_{t+1}+E_{t+1}\qquad (A=L+E,\ \mathrm{to}\ 10^{-6})", 2.75, 6.1, size=18, color="#FFFFFF", maxw=9.8)
NEW["c1b"] = s

# ================================================================== C2 · optimisation model
s = new("04 · OPTIMIZATION & RISK", "C2: The Optimisation Model",
        "A linear program, solved every quarter: plan four quarters, execute the first, re-plan with new data",
        notes=("The objective is expected economic return: interest plus expected price change plus swap carry, minus "
               "funding, line fee and trading cost, on the F1 centre path. Decision variables are the five holdings, "
               "trades, pledged securities, secured borrowing, the committed line and the swap notional. Every "
               "constraint holds at every planned stage. It is an LP because the regulatory rules are linear: the "
               "optimum is global and shadow prices show which limit binds."))
card(s, 0.6, 2.2, 12.15, 1.85)
text(s, "Maximise", 0.8, 2.35, 2.0, 0.3, size=15, bold=True, color=TEAL)
eq(s, r"\max\ \sum_{\tau=0}^{3}\ \mathbb{E}\left[\Pi_\tau\right]", 0.8, 2.75, size=24)
eq(s, r"\Pi_\tau=\sum_i\left(\frac{y_i}{4}-\ell_i(\bar s)\right)x_{i,\tau}+\left(\frac{ff-y^{5y}}{4}+v^{sw}(\bar s)\right)h_\tau-\frac{ff+s^b}{4}\,b_\tau-\frac{f^k}{4}\,k_\tau-TC_\tau",
   3.3, 2.75, size=18, maxw=9.25)
text(s, "interest + expected price change + swap carry − funding − line fee − trading cost, on the F1 centre path s̄",
     3.3, 3.55, 9.2, 0.3, size=12, color=MUTED)
card(s, 0.6, 4.2, 5.9, 2.45)
text(s, "Choosing, each quarter τ", 0.8, 4.35, 5.5, 0.3, size=15, bold=True, color=NAVY)
bullets(s, ["x: reserves, T-bills, 2y, 5y, agency MBS", "e: securities pledged as collateral",
            "b: secured borrowing (FHLB, repo);  k: committed line", "h: 5-year pay-fixed swap notional"],
        0.8, 4.8, 5.5, 1.8, size=13, gap=4)
card(s, 6.85, 4.2, 5.9, 2.45)
text(s, "Subject to, at every stage", 7.05, 4.35, 5.5, 0.3, size=15, bold=True, color=NAVY)
bullets(s, [[("Accounting: ", {"bold": True}), ("pool identity, trades, e ≤ x, collateral", {})],
            [("Layer 1 Cash flow: ", {"bold": True, "color": TEAL}), ("S(s) − D(s) ≥ C_min, all s, days 1–90; reserves ≥ 3.6% Dep", {})],
            [("Layer 2 Regulatory: ", {"bold": True, "color": TEAL}), ("LCR ≥ 100%, Level 2 ≤ 40%", {})],
            [("Layer 3 Capital: ", {"bold": True, "color": TEAL}), ("shock loss ≤ cap, CET1 ≥ 4.5%", {})],
            [("Operational: ", {"bold": True}), ("turnover ≤ 25%, swaps ≤ 50% of MBS + 5y", {})]],
        7.05, 4.8, 5.55, 1.85, size=13, gap=3)
NEW["c2"] = s

# ================================================================== risk · three layers overview
s = new("04 · OPTIMIZATION & RISK", "Three Risk Layers: Each Risk Has Its Own Buffer",
        "Cash pays cash needs; capital absorbs losses. A $20bn cash shortfall cannot be paid with $50bn of equity",
        notes=("This is the core of the risk design. Layer 1 is our own cash-flow stress over 90 days with payment "
               "dates. Layer 2 is the regulator's 30-day LCR. Layer 3 protects capital against rate shocks. All three "
               "are hard constraints in the optimiser: the return is maximised only inside them."))
lay = [("1", "Cash flow", "Deposit run and other outflows", "F2: 5% quantile → stressed outflow D(s)",
        "Reserves, bills, Treasuries, committed line, secured borrowing", "Pay D(s) by day 1, 7, 30 and 90 in every scenario"),
       ("2", "Regulatory liquidity", "30-day prescribed stress", "LCR (12 CFR 249)",
        "HQLA: Level 1 + Fannie/Freddie MBS at 85%, Level 2 ≤ 40%", "LCR ≥ 100%"),
       ("3", "Capital defence", "Rate and spread losses on bonds", "6 BCBS IRRBB shocks + 54bp MBS spread",
        "CET1 capital, pay-fixed swaps", "Loss ≤ USB's own budget; post-stress CET1 ≥ 4.5%")]
for i, (n, t, r, m, c, k) in enumerate(lay):
    x = 0.6 + i * 4.1
    card(s, x, 2.2, 3.85, 4.45)
    text(s, n, x + 0.2, 2.35, 0.4, 0.45, size=26, bold=True, color=TEAL)
    text(s, t, x + 0.65, 2.42, 3.1, 0.4, size=17, bold=True, color=NAVY)
    for j, (lab, v) in enumerate([("RISK", r), ("MEASURED BY", m), ("COVERED BY", c), ("HARD CONSTRAINT", k)]):
        text(s, lab, x + 0.2, 3.0 + j * 0.9, 3.5, 0.25, size=11, bold=True, color=KICK)
        text(s, v, x + 0.2, 3.25 + j * 0.9, 3.5, 0.6, size=13)
NEW["layers"] = s

# ================================================================== layer 1 · cash flow
s = new("04 · OPTIMIZATION & RISK · LAYER 1", "Layer 1: Liquidity Supply Must Cover Liquidity Demand",
        "90-day stress, every scenario s; example: the 2026Q3 decision, binding scenario +200bp",
        notes=("Demand: F2's deposit run-off plus non-deposit outflows from USB's LCR disclosure (derivatives, collateral "
               "calls, committed lines, maturing debt; 7.9% of deposits), plus margin calls and swap variation margin. "
               "Supply: unencumbered holdings after the scenario's price loss and a fire-sale haircut, plus the committed "
               "line. Payment nodes: by day 1, 7 and 30, 20, 40 and 70% of demand is due, and only cash obtainable by "
               "then counts: reserves same day, Treasuries T+1, MBS about a month. That is the bond-dedication idea."))
card(s, 0.6, 2.2, 7.3, 1.25)
text(s, "Total liquidity demand", 0.8, 2.33, 4, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"D(s)=\max(0,-Q_{0.05}(s))\,Dep+\rho^{nd}Dep+\mathrm{margin}(s)+\mathrm{VM}^{sw}(s)", 0.8, 2.75, size=18, maxw=6.9)
card(s, 0.6, 3.6, 7.3, 1.25)
text(s, "Liquidity supply", 0.8, 3.73, 4, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"S(s)=\sum_i (x_i-e_i)\left(1-\ell_i(s)-h^{sale}_i\right)+k", 0.8, 4.15, size=18, maxw=6.9)
card(s, 0.6, 5.0, 7.3, 1.65)
text(s, "Constraints", 0.8, 5.13, 4, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"S(s)-D(s)\geq C_{min}=1\%\,Dep\quad\forall s", 0.8, 5.5, size=18, maxw=6.9)
eq(s, r"S_n(s)-\phi_n D(s)\geq 0,\quad (n,\phi_n)\in\{(1,20\%),(7,40\%),(30,70\%)\}", 0.8, 6.05, size=16, maxw=6.9)
chart(s, XL_CHART_TYPE.COLUMN_STACKED, ["Demand 58.7", "Supply 112.5"],
      [("Deposit run-off (F2, 2.94%)", [15.9, None]), ("Other outflows (7.9%)", [42.8, None]),
       ("Cash + securities after haircuts", [None, 112.5])],
      8.2, 2.1, 4.55, 4.0, [C_M0H, C_M0, C_MOD], labels=False, yfmt="0", gap=60, overlap=100,
      title="2026Q3 book, $bn", cat_size=13)
text(s, "Margin 53.8 ≥ C_min 5.4", 8.4, 6.2, 4.2, 0.35, size=14, bold=True, color=TEAL, align=PP_ALIGN.CENTER)
foot(s, "Also hard: reserves ≥ 3.6% of deposits, and the committed line k counts only from day 30, so days 1 and 7 rest on reserves and Treasuries.")
NEW["l1"] = s

# ================================================================== layer 2 · LCR
s = new("04 · OPTIMIZATION & RISK · LAYER 2", "Layer 2: The Regulator's 30-Day Test, With the Level 2 Cap",
        notes=("HQLA is Level 1 (reserves, Treasuries, Ginnie Mae MBS) plus Level 2A (Fannie and Freddie MBS at an 85% "
               "weight), and Level 2 may be at most 40% of HQLA. The cap is non-linear but equals two linear rows. Net "
               "cash outflow uses USB's disclosed outflow rate from the previous quarter, because the disclosure is "
               "published after the quarter ends. Enforcing the cap cut 2015–22 P&L from 3.96 to 3.79 and left the "
               "risk result unchanged."))
card(s, 0.6, 2.0, 6.6, 2.15)
text(s, "Rule (12 CFR 249)", 0.8, 2.15, 4, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"LCR=\frac{HQLA}{NCO}\geq 100\%,\qquad HQLA=L_1+\min\left(L_2,\ \frac{2}{3}L_1\right)", 0.8, 2.6, size=19, maxw=6.2)
text(s, "L1: reserves, Treasuries, Ginnie Mae MBS · L2A: Fannie/Freddie MBS × 85%", 0.8, 3.6, 6.2, 0.45, size=12, color=MUTED)
card(s, 0.6, 4.3, 6.6, 1.7)
text(s, "As two linear rows in the LP", 0.8, 4.45, 5, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"L_1+L_2\geq NCO\qquad\mathrm{and}\qquad \frac{5}{3}\,L_1\geq NCO", 0.8, 4.95, size=20, maxw=6.2)
text(s, "NCO = USB's disclosed outflow rate (t−1) × deposits", 0.8, 5.6, 6.2, 0.3, size=12, color=MUTED)
for i, (big, lab) in enumerate([("64–88%", "Ginnie Mae share of USB's AFS MBS: counted as Level 1"),
                                ("−$0.17bn", "what enforcing the cap cost in 2015–22 cumulative P&L (3.96 → 3.79 when added); risk result unchanged"),
                                ("100%", "the model's lowest LCR in every window: the floor binds, never breached")]):
    y = 2.0 + i * 1.35
    rect(s, 7.5, y, 5.25, 1.2, fill=HILITE if i == 2 else CARD)
    rect(s, 7.5, y, 0.07, 1.2, fill=TEAL)
    text(s, big, 7.75, y + 0.1, 4.8, 0.5, size=26, bold=True, color=TEAL if i == 2 else NAVY)
    text(s, lab, 7.75, y + 0.65, 4.85, 0.5, size=12)
foot(s, "LCR run-off rates and HQLA outside the pool come from USB's LCR disclosure of the previous quarter (publication lag).")
NEW["l2"] = s

# ================================================================== layer 3 · capital
s = new("04 · OPTIMIZATION & RISK · LAYER 3", "Layer 3: Protect Capital Against Rate Shocks",
        notes=("Six standard BCBS IRRBB shocks: parallel ±200bp, short-rate ±300bp, steepener and flattener, plus a 54bp "
               "MBS spread widening that swaps cannot hedge. The after-tax loss in the worst shock must stay within "
               "the budget USB itself carried on day one, and capital after the shock must stay at least 4.5% of RWA "
               "in every planned quarter. Pay-fixed swaps reduce the loss; they also need variation margin when rates "
               "fall, which Layer 1 counts."))
card(s, 0.6, 2.0, 7.0, 1.55)
text(s, "Loss budget, each shock j", 0.8, 2.15, 5, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"(1-t)\left[\ell_j(x)\cdot x-v^{sw}_j\,h\right]\leq \kappa\cdot RWA,\qquad \kappa=\mathrm{USB's\ own\ day\ one\ exposure}", 0.8, 2.6, size=17, maxw=6.6)
card(s, 0.6, 3.7, 7.0, 1.55)
text(s, "Post-stress capital floor, every stage τ", 0.8, 3.85, 5.5, 0.3, size=14, bold=True, color=NAVY)
eq(s, r"CET1_t+(E_\tau-E_t)-(1-t)\,\mathrm{loss}_j(x_\tau,h_\tau)\geq 4.5\%\cdot RWA_\tau", 0.8, 4.3, size=17, maxw=6.6)
card(s, 0.6, 5.4, 7.0, 1.25)
text(s, "Shocks j", 0.8, 5.55, 2, 0.3, size=14, bold=True, color=NAVY)
text(s, "parallel ±200bp · short rate ±300bp · steepener · flattener, each + 54bp MBS spread widening",
     0.8, 5.95, 6.6, 0.6, size=13)
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["2015–22", "2022–25", "2025Q4–26Q2"],
      [("USB reported (M0)", [M[k]["M0"]["max_cet1_hit_bp"] for _, k in W3]),
       ("USB + hedges (M0-H)", [M[k]["M0-H"]["max_cet1_hit_bp"] for _, k in W3]),
       ("Model", [M[k][MAIN]["max_cet1_hit_bp"] for _, k in W3])],
      7.85, 1.9, 4.9, 4.75, [C_M0, C_M0H, C_MOD], fmt="0", ymin=0, yfmt="0", gap=55,
      title="Worst shock loss, bp of RWA", cat_size=11)
NEW["l3"] = s

# ================================================================== execution
fw = D["forward"]; di = D["dedimm"]
s = new("04 · OPTIMIZATION & RISK", "Execution: From the Optimal Book to Trades and Cash",
        "Left: the 2026Q3 trade ticket from USB's actual book, $bn. Right: if cash runs short inside the quarter",
        notes=("The optimiser's output is a target book; the ticket is the difference from today's book, within the 25% "
               "turnover limit. Inside the quarter we assume every outflow comes before any inflow. If cash would go "
               "below zero the treasury follows a fixed ladder, fastest and cheapest first. Anything still missing would "
               "need the discount window and is reported. It never happened, even with repo markets shut."))
u, m = fw["M0"], fw[MAIN]
rows = [["Instrument", "USB now", "Target", "Ticket"]]
for lab, k in [("Reserves", "x_res"), ("2y Treasuries", "x_n2y"), ("5y Treasuries", "x_n5y"), ("Agency MBS", "x_mbs"),
               ("Secured borrowing", "borrow"), ("5y pay-fixed swaps", "swap_notional")]:
    d = m[k] - u[k]
    rows.append([lab, f"{u[k]:.1f}", f"{m[k]:.1f}", "–" if abs(d) < 0.05 else f"{d:+.1f}"])
table(s, rows, 0.6, 2.2, [2.4, 1.15, 1.15, 1.15], row_h=0.46, size=13, hi_rows=(2, 6))
for i, (t, d) in enumerate([("Draw the committed line", "same day"), ("Sell T-bills", "T+1"),
                            ("Repo / FHLB against collateral", "same day"), ("Sell 2y, then 5y Treasuries", "T+1"),
                            ("Sell agency MBS (TBA)", "~1 month")]):
    y = 2.2 + i * 0.66
    rect(s, 6.85, y, 0.5, 0.5, fill=TEAL if i < 3 else ORANGE, shape=MSO_SHAPE.OVAL)
    text(s, str(i + 1), 6.85, y, 0.5, 0.5, size=16, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(s, t, 7.55, y, 3.6, 0.5, size=15, bold=True, color=NAVY, anchor=MSO_ANCHOR.MIDDLE)
    text(s, d, 11.2, y, 1.5, 0.5, size=13, color=MUTED, anchor=MSO_ANCHOR.MIDDLE)
for i, (lab, k) in enumerate(W3):
    e = di[k][MAIN]
    x = 0.6 + i * 4.1
    card(s, x, 5.65, 3.85, 1.0)
    text(s, [[(lab + "  ", {"bold": True, "color": NAVY}), (f"{e['exec_q']} quarter{'s' if e['exec_q'] != 1 else ''} needed it", {})],
             f"${e['raised']:.1f}bn raised · ${e['exec_mn']:.0f}mn cost · 0 unresolved"], x + 0.2, 5.8, 3.5, 0.8, size=13)
NEW["exec"] = s

# ================================================================== EVIDENCE · how we test
s = new("05 · EVIDENCE", "How We Test: Same Market, Two USB Benchmarks",
        notes=("Every strategy faces exactly the same rates, deposit flows and prices, through the same ledger. We "
               "compare with USB's reported book and with that book plus the swaps USB disclosed. Models are refitted "
               "each quarter using only what was known then. The three historical windows have all been looked at "
               "during development, so the only clean test is the forward decision recorded for 2026Q3."))
rows = [["Window (decision quarters)", "Role", "Length"],
        ["2015Q1–2022Q2", "Test A: primary evaluation window", "30 quarters"],
        ["2022Q3–2025Q3", "Validation: design choices made here", "13 quarters"],
        ["2025Q4–2026Q2", "Test B: holdout, models frozen end-2025, includes the oil shock", "3 quarters, descriptive"],
        ["2026Q3", "Forward test: decision recorded before any outcome", "scored ~end of Jan 2027"]]
table(s, rows, 0.6, 2.0, [2.9, 5.4, 3.85], row_h=0.5, size=14, hi_rows=(1,))
for i, (t, d) in enumerate([("USB reported book (M0)", "USB's actual securities and liquidity book each quarter, run through our pricing and ledger"),
                            ("USB + disclosed hedges (M0-H)", "M0 plus the pay-fixed swaps in USB's 10-K / 10-Q, priced like the model's swaps"),
                            ("Model (VAR-XGB-MP-CF)", "Starts from USB's book in 2015Q1, then follows its own decisions")]):
    x = 0.6 + i * 4.1
    card(s, x, 4.75, 3.85, 1.9, accent=[C_M0, C_M0H, C_MOD][i])
    text(s, t, x + 0.2, 4.92, 3.5, 0.35, size=15, bold=True, color=NAVY)
    text(s, d, x + 0.2, 5.35, 3.5, 1.2, size=13)
NEW["test"] = s

# ================================================================== EVIDENCE · results (risk)
s = new("05 · EVIDENCE", "Results: Less Risk in Every Window",
        notes=("Left: how much the quarterly P&L swings. Right: the worst single quarter. In every window the model "
               "swings less and its worst quarter is smaller than USB's reported book. Against USB with its hedges, the "
               "gap is significant in 2015–22 (−0.73, interval −1.08 to −0.26); after 2022 USB's hedges close it."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [w for w, _ in W3],
      [("USB reported book (M0)", [M[k]["M0"]["pnl_vol"] for _, k in W3]),
       ("USB + disclosed hedges (M0-H)", [M[k]["M0-H"]["pnl_vol"] for _, k in W3]),
       ("Model", [M[k][MAIN]["pnl_vol"] for _, k in W3])],
      0.6, 1.85, 5.3, 4.6, [C_M0, C_M0H, C_MOD], ymin=0, yfmt="0.0", title="Quarterly P&L volatility, $bn", gap=55, cat_size=11)
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [w for w, _ in W3],
      [("USB reported book (M0)", [M[k]["M0"]["worst_q"] for _, k in W3]),
       ("USB + disclosed hedges (M0-H)", [M[k]["M0-H"]["worst_q"] for _, k in W3]),
       ("Model", [M[k][MAIN]["worst_q"] for _, k in W3])],
      6.0, 1.85, 4.3, 4.6, [C_M0, C_M0H, C_MOD], fmt="0.0", yfmt="0", title="Worst single quarter, $bn", gap=55, cat_size=11, legend=False)
bo = B["oos"]["M0-H"]
rect(s, 10.5, 1.95, 2.25, 4.4, fill=HILITE); rect(s, 10.5, 1.95, 0.07, 4.4, fill=TEAL)
text(s, f"{bo['vol_diff']:+.2f}".replace("-", "−"), 10.72, 2.1, 1.9, 0.6, size=30, bold=True, color=TEAL)
text(s, f"[{bo['vol_lo90']:.2f}, {bo['vol_hi90']:.2f}]".replace("-", "−"), 10.72, 2.75, 1.95, 0.35, size=14, bold=True)
text(s, "model minus USB-with-hedges volatility, 2015–22: significant at 10%", 10.72, 3.15, 1.95, 1.2, size=12)
text(s, f"{B['dev']['M0-H']['vol_diff']:+.2f}".replace("-", "−"), 10.72, 4.4, 1.9, 0.5, size=24, bold=True, color=NAVY)
text(s, "same, 2022–25: not significant, USB hedged too", 10.72, 4.95, 1.95, 1.2, size=12)
foot(s, "$bn. 90% block-bootstrap intervals. Holdout: 3 quarters, descriptive. Hedged comparisons were added after the main test.")
NEW["res"] = s

# ================================================================== EVIDENCE · P&L
q = D["qtrs"]; cum = D["cum"]
s = new("05 · EVIDENCE", "P&L: Similar Return, Less Capital Exposed",
        notes=("Cumulative pool P&L through the same ledger. The model loses less when rates jump in 2022 and keeps "
               "pace otherwise. Return is higher on paper in every window, but the intervals include zero, so we claim "
               "no return advantage. The capital story is clearer: the worst rate shock would have cost 213bp of CET1 "
               "for the model and 468bp for USB's book."))
ch = chart(s, XL_CHART_TYPE.LINE, [t[:4] if t.endswith("Q1") else t for t in q],
           [("USB reported (M0)", cum["M0"]), ("USB + hedges (M0-H)", cum["M0-H"]), ("Model", cum[MAIN])],
           0.6, 1.85, 6.4, 4.75, [C_M0, C_M0H, C_MOD], yfmt="0", skip=4, title="Cumulative pool P&L, $bn, 2015Q1–2026Q2")
rows = [["Window", "M0", "M0-H", "Model", "Model − M0 (90%)"]]
for lab, k in W3:
    b = B.get(k, {}).get("M0")
    ci = f"{b['cum_diff']:+.2f} [{b['cum_lo90']:.2f}, {b['cum_hi90']:+.2f}]" if b else "3 quarters, no test"
    rows.append([lab, f"{M[k]['M0']['cum_pnl']:.2f}", f"{M[k]['M0-H']['cum_pnl']:.2f}", f"{M[k][MAIN]['cum_pnl']:.2f}", ci])
table(s, [[c.replace("-", "−") if i else c for c in r] for i, r in enumerate(rows)], 7.25, 1.95,
      [1.35, 0.75, 0.75, 0.75, 1.9], row_h=0.48, size=12)
rect(s, 7.25, 4.1, 5.5, 1.35, fill=HILITE); rect(s, 7.25, 4.1, 0.07, 1.35, fill=TEAL)
text(s, f"{m_oos[MAIN]['max_cet1_hit_bp']:.0f}bp", 7.5, 4.2, 2.2, 0.6, size=30, bold=True, color=TEAL)
text(s, [[("vs ", {}), (f"{m_oos['M0']['max_cet1_hit_bp']:.0f}bp", {"bold": True}),
          (": worst modelled CET1 hit from a rate shock, 2015–22", {})]], 7.5, 4.85, 5.1, 0.55, size=13)
text(s, "Higher on paper in every window, but both intervals include zero, so we claim no return advantage.",
     7.25, 5.65, 5.5, 0.9, size=14, bold=True)
NEW["pnl"] = s

# ================================================================== EVIDENCE · portfolio composition
dv = M["dev"]
s = new("05 · EVIDENCE", "Portfolio Composition: More Hedged MBS, Less Idle Cash",
        notes=("What the model does differently. It holds more agency MBS because they pay the most, and uses pay-fixed "
               "swaps to strip out much of their rate risk. It keeps less idle cash and borrows less. The net effect "
               "is a shorter net duration than USB's book in 2015–22; after 2022 USB's own hedges bring it to about "
               "the same level."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, ["Agency MBS", "Pay-fixed swaps", "Cash + T-bills", "Secured borrowing"],
      [("USB", [dv["M0"]["avg_mbs"], dv["M0-H"]["avg_swaps"], dv["M0"]["avg_cash_bills"], dv["M0"]["avg_borrow"]]),
       ("Model", [dv[MAIN]["avg_mbs"], dv[MAIN]["avg_swaps"], dv[MAIN]["avg_cash_bills"], dv[MAIN]["avg_borrow"]])],
      0.6, 1.85, 7.0, 4.75, [C_M0H, C_MOD], fmt="0", ymin=0, yfmt="0", gap=60,
      title="Average holdings, 2022Q3–2025Q3, $bn")
o = M["oos"]
rows = [["2015–22 average", "USB", "Model"],
        ["Agency MBS, $bn", f"{o['M0']['avg_mbs']:.1f}", f"{o[MAIN]['avg_mbs']:.1f}"],
        ["Pay-fixed swaps, $bn", f"{o['M0-H']['avg_swaps']:.1f}", f"{o[MAIN]['avg_swaps']:.1f}"],
        ["Cash + T-bills, $bn", f"{o['M0']['avg_cash_bills']:.1f}", f"{o[MAIN]['avg_cash_bills']:.1f}"],
        ["Secured borrowing, $bn", f"{o['M0']['avg_borrow']:.1f}", f"{o[MAIN]['avg_borrow']:.1f}"],
        ["Net duration, years", f"{o['M0-H']['avg_duration_net_of_swaps']:.1f}", f"{o[MAIN]['avg_duration_net_of_swaps']:.1f}"]]
table(s, rows, 7.85, 1.95, [2.6, 1.15, 1.15], row_h=0.48, size=13, hi_rows=(5,))
text(s, "Swaps are notional, not balance-sheet assets. USB's swaps and net duration include its disclosed hedges.",
     7.85, 5.0, 4.9, 0.8, size=12, color=MUTED)
text(s, "Hedged carry: the model earns the MBS yield and swaps away much of the rate risk.", 7.85, 5.75, 4.9, 0.8,
     size=14, bold=True)
NEW["comp"] = s

# ================================================================== EVIDENCE · LCR (liquidity risk side)
s = new("05 · EVIDENCE", "Liquidity Risk: Headroom Spent, Floor Never Breached",
        notes=("USB keeps a buffer above the 100% LCR minimum; the model runs at the floor because headroom earns "
               "nothing. The floor binds but is never breached, and Layer 1's 90-day stress test holds in every quarter. "
               "A management buffer is cheap: forcing 110% or 120% costs at most $0.09bn per window. Our LCR estimate "
               "for USB runs higher than USB's published figure, so compare model and estimate like for like."))
chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [w for w, _ in W3],
      [("USB (our estimate)", [M[k]["M0"]["avg_lcr"] for _, k in W3]), ("Model", [M[k][MAIN]["avg_lcr"] for _, k in W3])],
      0.6, 1.85, 6.2, 4.75, [C_M0H, C_MOD], fmt="0%", ymin=0.8, ymax=1.4, yfmt="0%", gap=55, title="Average LCR")
for i, (big, lab, hi) in enumerate([("100%", "lowest LCR, every window: the floor binds, never breached", True),
                                    ("≤ $0.09bn", "cost of a 110% or 120% buffer, per window", False),
                                    (f"${D['dedimm']['oos'][MAIN]['surv']:.0f}bn", "lowest 90-day stress margin, 2015–22 (Layer 1, all quarters positive)", False),
                                    ("112% · 107%", "USB's published LCR, 2022–25 and 2025–26 (our estimate 125% · 111%)", False)]):
    y = 1.95 + i * 1.18
    rect(s, 7.1, y, 5.65, 1.05, fill=HILITE if hi else CARD); rect(s, 7.1, y, 0.07, 1.05, fill=TEAL if hi else NAVY)
    text(s, big, 7.35, y + 0.08, 5.2, 0.45, size=22, bold=True, color=TEAL if hi else NAVY)
    text(s, lab, 7.35, y + 0.57, 5.3, 0.45, size=12)
NEW["lcr"] = s

# ================================================================== EVIDENCE · oil shock
eqd = {(r["outcome_qtr"], r["strategy"]): r for r in D["energy_q"]}
s = new("05 · EVIDENCE", "2026 Oil Shock: The Frozen Model Never Lost Money",
        notes=("Models were frozen at the end of 2025, before the strike on February 28. Over the three holdout "
               "quarters the model never lost money; USB's book lost $1.27bn in 2026Q3, $0.35bn with its hedges. The "
               "model's MBS carry was hedged, so its market-value loss was smaller, and its liquidity stayed above every "
               "floor. F2 raised the deposit stress as rates rose. The forward decision will be scored when the 2026Q4 "
               "Call Report is out."))
pic(s, "fig_energy_case.png", 0.6, 1.75, 12.15)
nm = {"Model": MAIN, "USB actual": "M0", "USB + its swaps": "M0-H"}
rows = [["Holdout 2026Q1–Q3", "Model", "USB (M0)", "USB + hedges"],
        ["Cumulative P&L, $bn"] + [f"{m_ho[nm[k]]['cum_pnl']:.2f}" for k in nm],
        ["Lowest LCR · worst CET1 shock hit"] + [f"{m_ho[nm[k]]['min_lcr']:.0%} · {m_ho[nm[k]]['max_cet1_hit_bp']:.0f}bp" for k in nm]]
table(s, [[c.replace("-", "−") for c in r] for r in rows], 0.6, 5.6, [3.4, 1.6, 1.6, 1.75], row_h=0.36, size=12)
card(s, 9.2, 5.6, 3.55, 1.08)
text(s, [[("F2 under the shock: ", {"bold": True}), (f"5% deposit floor {ef[0]['F2_XGB_q05_pct']:.1f}% → {ef[1]['F2_XGB_q05_pct']:.1f}%; own history stays {ef[0]['USB_own_history_q05_pct']:.2f}%", {})]],
     9.35, 5.7, 3.3, 0.95, size=12)
NEW["oil"] = s

# ================================================================== EVIDENCE · does ML help
s = new("05 · EVIDENCE", "Does Machine Learning Help? Insurance, Not Return",
        notes=("We held the optimiser and ledger fixed and swapped only the forecasts. Changing the rate model moves "
               "the book but not the outcome: every version is within about $0.6bn of cumulative P&L. The deposit model only "
               "matters when its constraint binds, which happens when collateral is scarce. Then USB's own history "
               "under-reserves and fails the common stress test, while the peer-trained model passes."))
for i, (t, d) in enumerate([("Rate model (F1)", "VAR, XGBoost, forward curve or no change: the book moves by up to $34bn, cumulative P&L by about $0.6bn or less"),
                            ("Deposit model (F2), normal collateral", "Identical decisions: the LCR binds, the 90-day stress never does"),
                            ("Deposit model (F2), scarce collateral", "USB's own history fails the stress test (−$4.7bn); peer-trained F2 passes (+$2.2bn)")]):
    y = 2.0 + i * 1.5
    card(s, 0.6, y, 6.3, 1.35)
    text(s, t, 0.8, y + 0.15, 6.0, 0.35, size=15, bold=True, color=NAVY)
    text(s, d, 0.8, y + 0.55, 5.9, 0.8, size=13)
k3 = [("USB own history", "VAR-U1"), ("F2 peers (main)", "VAR-XGB"), ("Peer linear", "VAR-LIN")]
ch = chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, [a for a, _ in k3], [("Lowest stress margin", [mv[f"scarce|dev|{b}"]["surv"] for _, b in k3])],
           7.2, 1.85, 5.55, 4.8, [C_MOD], fmt="0.0", yfmt="0", gap=70, title="Scarce collateral, 2022–25: lowest 90-day margin, $bn")
ser = ch.plots[0].series[0]
pt = ser.points[0]; pt.format.fill.solid(); pt.format.fill.fore_color.rgb = RED
dpt = ser._element.get_or_add_dPt_for_point(0)
inv = etree.Element(qn("c:invertIfNegative")); inv.set("val", "0"); dpt.find(qn("c:idx")).addnext(inv)
foot(s, "Peer linear has the widest margin but breaches the 90-day test once and earns less (22.33 vs 23.16, $bn); XGBoost is the main choice.")
NEW["ml"] = s


# ------------------------------------------------------------------ edit kept B slides
def set_text(slide, old, new_):
    for sh in slide.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if old in r.text:
                        r.text = r.text.replace(old, new_)
        if sh.has_table:
            for row in sh.table.rows:
                for c in row.cells:
                    for p in c.text_frame.paragraphs:
                        for r in p.runs:
                            if old in r.text:
                                r.text = r.text.replace(old, new_)


reg = M["oos"]
d_r = reg[MAIN]["pnl_rising_rates"] - reg["M0"]["pnl_rising_rates"]
d_f = reg[MAIN]["pnl_flat_rates"] - reg["M0"]["pnl_flat_rates"]
d_d = reg[MAIN]["pnl_falling_rates"] - reg["M0"]["pnl_falling_rates"]
S12 = ORIG[11]
set_text(S12, "+11.1", f"{d_r:+.1f}")
set_text(S12, "−5.0", f"{d_d:+.1f}".replace("-", "−"))
for sh in S12.shapes:                                   # "0.0" flat label
    if sh.has_text_frame and sh.text_frame.text.strip() == "0.0":
        sh.text_frame.paragraphs[0].runs[0].text = f"{d_f:+.1f}".replace("-", "−")
for k, t in [("04 · EVIDENCE", "05 · EVIDENCE")]:
    set_text(S12, k, t)
# appendix A8: current bootstrap
S23 = ORIG[22]
set_text(S23, "−0.71 [−1.07, −0.26]", f"{bo['vol_diff']:.2f} [{bo['vol_lo90']:.2f}, {bo['vol_hi90']:.2f}]".replace("-", "−"))
bd = B["dev"]["M0-H"]
set_text(S23, "−0.11 [−0.26, +0.08]", f"{bd['vol_diff']:+.2f} [{bd['vol_lo90']:.2f}, {bd['vol_hi90']:+.2f}]".replace("-", "−"))
tbl = [sh for sh in S23.shapes if sh.has_table][0].table
tbl._tbl.remove(tbl._tbl.tr_lst[3])                    # drop the stale third row (no current run)
# appendix A9: current figure
S24 = ORIG[23]
for sh in list(S24.shapes):
    if sh.shape_type == 13:
        x, y, w, h = sh.left, sh.top, sh.width, sh.height
        sh._element.getparent().remove(sh._element)
        S24.shapes.add_picture(str(RES / "fig_usb_vs_model.png"), x, y, height=h)
# appendix A10: model LCR now with the Level 2 cap
S26 = ORIG[25]
for sh in S26.shapes:
    if sh.has_table:
        t = sh.table
        t.cell(1, 3).text_frame.paragraphs[0].runs[0].text = f"{m_dev[MAIN]['avg_lcr']:.0%}"
        t.cell(2, 3).text_frame.paragraphs[0].runs[0].text = f"{m_ho[MAIN]['avg_lcr']:.0%}"
        t.cell(1, 2).text_frame.paragraphs[0].runs[0].text = f"{m_dev['M0']['avg_lcr']:.0%}"
        t.cell(2, 2).text_frame.paragraphs[0].runs[0].text = f"{m_ho['M0']['avg_lcr']:.0%}"
set_text(S26, "our LCR proxy, without the Level 2 cap", "our LCR proxy (model with the Level 2 cap)")
# takeaway kicker unchanged; section kickers on kept slides
set_text(ORIG[5], "~60 quarters", "~80 quarters")
for sh in S12.shapes:                                   # widen the flat-regime label so "−0.2" fits on one line
    if sh.has_text_frame and sh.text_frame.text.strip().startswith(("−0", "+0")):
        sh.left = sh.left - Inches(0.4); sh.width = sh.width + Inches(0.4)

# ------------------------------------------------------------------ order, delete, renumber
order = ([ORIG[0], ORIG[1], ORIG[2], NEW["arch"], NEW["data1"], NEW["data2"], ORIG[5],
          NEW["f1a"], NEW["f1b"], NEW["f2a"], NEW["f2b"], NEW["c1a"], NEW["c1b"],
          NEW["c2"], NEW["layers"], NEW["l1"], NEW["l2"], NEW["l3"], NEW["exec"],
          NEW["test"], NEW["res"], NEW["pnl"], NEW["comp"], NEW["lcr"], S12, NEW["oil"], NEW["ml"],
          ORIG[14]] + [ORIG[i] for i in (17, 18, 20, 21, 22, 23, 25)])
drop = [ORIG[i] for i in (3, 4, 6, 7, 8, 9, 10, 12, 13, 15, 16, 19, 24)]
sldIdLst = prs.slides._sldIdLst
ids = {sl.slide_id: el for el in sldIdLst for sl in prs.slides if sl.slide_id == int(el.get("id"))}
for sl in drop:
    el = ids[sl.slide_id]
    prs.part.drop_rel(el.get(qn("r:id")))
    sldIdLst.remove(el)
for sl in order:
    el = ids[sl.slide_id]
    sldIdLst.remove(el); sldIdLst.append(el)

# appendix labels A1..A9 in order, page numbers rewritten
app = order[order.index(ORIG[14]) + 1:]
for i, sl in enumerate(app, 1):
    for sh in sl.shapes:
        if sh.has_text_frame and sh.text_frame.text.startswith("APPENDIX A"):
            r = sh.text_frame.paragraphs[0].runs[0]; r.text = f"APPENDIX A{i}"
for n, sl in enumerate(order, 1):
    for sh in list(sl.shapes):
        if sh.has_text_frame and sh.text_frame.text.strip().isdigit() and sh.top > Inches(6.6) and sh.left > Inches(11):
            sh._element.getparent().remove(sh._element)
    if n not in (1, order.index(ORIG[14]) + 1):
        text(sl, str(n), 12.25, 6.86, 0.5, 0.25, size=12, color=MUTED, align=PP_ALIGN.RIGHT)

out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "USB_ALM_team_deck_v8.pptx"
prs.save(out)
print("written", out, len(order), "slides")
