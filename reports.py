import io
from datetime import date
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Image, PageBreak
NAVY, BLUE = "#00386B", "#0058A3"

def fmt(v):
    return "." if pd.isna(v) else f"{v:,.1f}" if isinstance(v, float) else str(v)

def pdf(summary, sections, charts, findings):
    S = getSampleStyleSheet()
    cell = S["BodyText"].clone("c", fontSize=7, leading=9)
    head = cell.clone("h", textColor=colors.white, fontName="Helvetica-Bold")
    story = [Paragraph("B2B Customer Intelligence Report", S["Title"]), Paragraph(escape(f"{date.today():%d %B %Y}. {summary}"), S["Normal"]), Paragraph("Key findings and actions", S["Heading2"])]
    for r in findings.itertuples():
        story.append(Paragraph(escape(f"{r.Finding}. Evidence: {r.Evidence}. Implication: {r.Implication}. Action: {r.Action}."), S["Normal"], bulletText="•"))
    for title, s in charts:
        fig, ax = plt.subplots(figsize=(7, 2.6), dpi=160)
        ax.barh([str(i) for i in s.index], s.values, color=BLUE); ax.invert_yaxis(); ax.set_title(title, color=NAVY)
        b = io.BytesIO(); fig.tight_layout(); fig.savefig(b, format="png"); plt.close(fig); b.seek(0)
        story.append(Image(b, width=500, height=186))
    story.append(PageBreak())
    for title, t in sections:
        rows = [[Paragraph(escape(str(c)), head) for c in t.columns]] + [[Paragraph(escape(fmt(v)), cell) for v in r] for r in t.values]
        x = Table(rows, colWidths=[515 / len(t.columns)] * len(t.columns), repeatRows=1)
        x.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)), ("GRID", (0, 0), (-1, -1), .4, colors.grey)]))
        story += [Paragraph(title, S["Heading2"]), x]
    buf = io.BytesIO()
    page = lambda c, doc: c.drawRightString(555, 25, f"Synthetic demonstration data. Page {doc.page}")
    SimpleDocTemplate(buf, leftMargin=40, rightMargin=40).build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()

def excel(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, t in sheets.items():
            t.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()
