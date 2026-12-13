"""Update 'Forecast-Driven ALM for U.S. Bancorp.pptx': latest numbers, unified format, same layout."""
import copy, sys
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn

SRC, TEAM, OUT, FIG = sys.argv[1:5]
E = 914400
prs = Presentation(SRC)
team = Presentation(TEAM)
S = lambda n: prs.slides[n - 1]
log = []


def runs(slide):
    for sh in slide.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    yield sh, r
        if sh.has_table:
            for row in sh.table.rows:
                for c in row.cells:
                    for p in c.text_frame.paragraphs:
                        for r in p.runs:
                            yield sh, r


def rep(n, old, new, exact=False):
    hits = [(sh, r) for sh, r in runs(S(n)) if (r.text == old if exact else old in r.text)]
    assert len(hits) == 1, (n, old, len(hits))
    sh, r = hits[0]
    r.text = new if exact else r.text.replace(old, new)
    log.append(f"s{n}: {old!r} -> {new!r}")
    return sh


def note(n, old, new):
    tf = S(n).notes_slide.notes_text_frame
    hit = [r for p in tf.paragraphs for r in p.runs if old in r.text]
    assert len(hit) == 1, (n, old)
    hit[0].text = hit[0].text.replace(old, new)
    log.append(f"s{n} notes: {old!r} -> {new!r}")


def shape(n, sid):
    return next(sh for sh in S(n).shapes if sh.shape_id == sid)


# ---------------------------------------------------------------- numbers
note(6, "about sixty quarters", "about 80 quarters")

# s14 Results: bars drawn as shapes, scale = longest bar / its value
vol_k = shape(14, 343).width / 2.70
wq_k = shape(14, 365).width / 10.12
for sid, old, new, val, k in [(345, "2.54", "2.55", 2.55, vol_k), (352, "1.47", "1.35", 1.35, vol_k),
                              (359, "0.73", "0.72", 0.72, vol_k), (361, "0.65", "0.64", 0.64, vol_k),
                              (374, "−0.63", "−0.47", 0.47, wq_k), (381, "−0.36", "−0.35", 0.35, wq_k),
                              (383, "+0.50", "+0.51", None, None)]:
    lab = rep(14, old, new, exact=True)
    if val is not None:
        bar = shape(14, sid)
        d = int(val * k) - bar.width
        bar.width = int(val * k)
        lab.left = lab.left + d
rep(14, "−0.71", "−0.73", exact=True)
rep(14, "[−1.07, −0.26]", "[−1.08, −0.26]")
rep(14, "In 2022–25, against USB with hedges, the gap is significant only when the model gets the same "
        "tighter capital budget that USB's hedges imply (1.18 vs 1.47).",
    "In 2022–25 the model and USB with hedges swing about the same (1.36 vs 1.35; +0.01 "
    "[−0.11, +0.15], not significant).")
note(14, "volatility is 0.71 billion lower", "volatility is 0.73 billion lower")

# s15 figure: current results/fig_usb_vs_model.png (period names in its title)
pic = next(sh for sh in S(15).shapes if sh.shape_type == 13)
img_part = pic.part.related_part(pic._element.blipFill.blip.rEmbed)
img_part._blob = open(FIG, "rb").read()
log.append("s15: figure replaced with results/fig_usb_vs_model.png")

# s16 cumulative P&L table
for old, new in [("−0.10", "−0.26"), ("3.96", "3.83"), ("+5.97 [−6.52, +18.07]", "+5.83 [−6.70, +17.96]"),
                 ("21.29", "21.32"), ("22.57", "22.56"), ("+1.23 [−1.99, +4.12]", "+1.22 [−2.00, +4.07]"),
                 ("1.27", "1.26"), ("2.64", "2.65")]:
    rep(16, old, new, exact=True)

# s17 regimes
rise, fall = shape(17, 419), shape(17, 426)
lab = rep(17, "+11.1", "+11.0", exact=True)
w = int(rise.width * 11.0 / 11.1); lab.left += w - rise.width; rise.width = w
lab = rep(17, "−5.0", "−5.1", exact=True)
right = fall.left + fall.width
w = int(fall.width * 5.1 / 5.0); fall.left = right - w; lab.left -= w - fall.width; fall.width = w
rep(17, "0.0", "−0.1", exact=True)

# ---------------------------------------------------------------- charts: native, from the team deck
# team slide -> new slide; charts matched left to right onto the rasterised pictures
MAP = [(9, 21), (11, 22), (16, 24), (18, 26), (23, 27), (24, 28)]
for ts, ns_ in MAP:
    tch = sorted([sh for sh in team.slides[ts - 1].shapes if sh.has_chart], key=lambda s: s.left)
    pics = sorted([sh for sh in S(ns_).shapes if sh.shape_type == 13 and sh.width > 3 * E and sh.height > 3 * E],
                  key=lambda s: s.left)
    assert len(tch) == len(pics), (ts, ns_, len(tch), len(pics))
    for src, pic in zip(tch, pics):
        c = src.chart
        cd = CategoryChartData()
        cd.categories = list(c.plots[0].categories)
        for se in c.plots[0].series:
            cd.add_series(se.name, list(se.values))
        gf = S(ns_).shapes.add_chart(c.chart_type, pic.left, pic.top, pic.width, pic.height, cd)
        part = gf.chart.part
        new_cs = copy.deepcopy(c.part._element)
        ext = new_cs.find(qn("c:externalData"))
        old_ext = part._element.find(qn("c:externalData"))
        if ext is not None and old_ext is not None:
            ext.set(qn("r:id"), old_ext.get(qn("r:id")))
        part._element = new_cs
        gf.name = pic.name
        pic._element.addprevious(gf._element)      # keep z-order
        pic._element.getparent().remove(pic._element)
        log.append(f"s{ns_}: picture -> native chart from team slide {ts} ({c.chart_title.text_frame.text if c.has_title else ''})")

# ---------------------------------------------------------------- format
TITLE_C, KICK_C, SUB_C = RGBColor(0x14, 0x2B, 0x49), RGBColor(0x00, 0x76, 0x6C), RGBColor(0x52, 0x61, 0x70)
for i, s in enumerate(prs.slides, 1):
    for sh in list(s.shapes):
        if not sh.has_text_frame:
            continue
        t = sh.text_frame.text.strip()
        top = sh.top / E
        # stray leftover box on appendix 5
        if t == "A" and abs(top - 0.72) < 0.02:
            sh._element.getparent().remove(sh._element); log.append(f"s{i}: removed stray 'A' box"); continue
        # stray (wrong) page numbers
        if t.isdigit() and top > 6.5:
            sh._element.getparent().remove(sh._element); log.append(f"s{i}: removed page number {t}"); continue
        if i in (1, 19):
            continue
        if abs(top - 1.07) < 0.02 and sh.width / E > 11:            # slide title
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(30); r.font.name = "Arial"; r.font.bold = True; r.font.color.rgb = TITLE_C
            if sh.height / E < 0.8:
                sh.height = Emu(int(0.52 * E))
        elif t.startswith("APPENDIX") and abs(top - 0.72) < 0.02:   # kicker
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(15); r.font.name = "Arial"; r.font.bold = True; r.font.color.rgb = KICK_C
# subtitles that drifted (size 17, dark, lower)
for n, top in [(17, None), (29, 1.68)]:
    sh = next(x for x in S(n).shapes if x.has_text_frame and x.text_frame.text.strip()
              and 1.7 < x.top / E < 2.3 and x.width / E > 7)
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            r.font.size = Pt(16); r.font.color.rgb = SUB_C; r.font.bold = False
    if top:
        sh.top = Emu(int(top * E))
    log.append(f"s{n}: subtitle -> 16pt grey")
# every run without an explicit font -> Arial (deck font)
for s in prs.slides:
    for sh, r in runs(s):
        if r.font.name is None:
            r.font.name = "Arial"

# page numbers, same style as the old ones, on every slide but the two dark ones
for i, s in enumerate(prs.slides, 1):
    if i in (1, 19):
        continue
    tb = s.shapes.add_textbox(Emu(int(12.25 * E)), Emu(int(6.86 * E)), Emu(int(0.5 * E)), Emu(int(0.2 * E)))
    tf = tb.text_frame; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]; p.alignment = 3
    r = p.add_run(); r.text = str(i); r.font.size = Pt(12); r.font.name = "Arial"; r.font.color.rgb = SUB_C
    tb.name = f"Slide number {i}"
log.append("page numbers 2-18, 20-31")

prs.save(OUT)
print("\n".join(log))

# ---------------------------------------------------------------- touch-ups after the first render
prs = Presentation(OUT)
lab = next(sh for sh, r in runs(prs.slides[16]) if r.text == "−0.1")
right = lab.left + lab.width; lab.width = Emu(int(0.75 * E)); lab.left = right - lab.width
lam = next(sh for sh in prs.slides[20].shapes if sh.has_chart).chart
lam.value_axis.major_unit = 0.2
from lxml import etree
plot_dls = lam.plots[0]._element.find(qn("c:dLbls"))
for se in lam.plots[0].series:                      # no "0.00" labels on the all-zero Level bars
    dls = copy.deepcopy(plot_dls)
    dl = etree.Element(qn("c:dLbl")); dls.insert(0, dl)
    etree.SubElement(dl, qn("c:idx")).set("val", "0"); etree.SubElement(dl, qn("c:delete")).set("val", "1")
    se._element.find(qn("c:cat")).addprevious(dls)
prs.save(OUT)
print("touch-ups done")
