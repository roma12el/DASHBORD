import io
from datetime import date
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np, pandas as pd, plotly.express as px, streamlit as st
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Image, Spacer

NAVY, BLUE, HEAD, LINE = "#112277", "#2A5DB0", "#EDF2F9", "#B0B7BB"
st.set_page_config(page_title="B2B Customer Dashboard", layout="wide")
st.markdown(f"""<style>
[data-testid="stAppViewContainer"]{{background:#FAFBFE;color:#111}}
div[data-testid="stMetric"]{{background:{HEAD};border:1px solid {LINE};border-top:4px solid {NAVY};padding:10px}}
div[data-testid="stMetric"] *{{color:{NAVY}}}
.bar{{background:{NAVY};color:white;padding:14px;font:bold 22px Arial}}
.sec{{color:{NAVY};font:bold 16px Arial;text-align:center;margin:20px 0 6px}}
table.sas{{border-collapse:collapse;margin:auto;font:13px Arial;background:white;color:#111}}
table.sas th{{background:{HEAD};color:{NAVY};border:1px solid {LINE};padding:5px 10px}}
table.sas td{{border:1px solid {LINE};padding:4px 10px;text-align:right}}
</style>""", unsafe_allow_html=True)
st.markdown('<div class="bar">B2B Customer Dashboard and Report</div>', unsafe_allow_html=True)

src = st.sidebar.file_uploader("Upload customer file (CSV or Excel)", type=["csv", "xlsx"])
if src is None:
    st.info("Upload your customer file in the sidebar."); st.stop()
try:
    d = pd.read_excel(src) if src.name.lower().endswith(".xlsx") else pd.read_csv(src, sep=None, engine="python", encoding="utf-8-sig")
except Exception as e:
    st.error(f"Could not read this file: {e}"); st.stop()
need = ["customer_name", "segment", "city", "total_orders", "total_spent_ttc_mad", "days_since_last_order"]
miss = [c for c in need if c not in d.columns]
if miss:
    st.error("Missing columns: " + ", ".join(miss)); st.stop()

for col, label in [("segment", "Segment"), ("city", "City")]:
    pick = st.sidebar.multiselect(label, sorted(d[col].dropna().astype(str).unique()))
    if pick:
        d = d[d[col].isin(pick)]
limit = st.sidebar.slider("Inactive after (days)", 30, 365, 180, 30)
author = st.sidebar.text_input("Prepared by", "")
if d.empty:
    st.warning("No data for this selection."); st.stop()

# customer status
value, orders, days = d["total_spent_ttc_mad"], d["total_orders"], d["days_since_last_order"]
high, active = value >= value.quantile(.75), days <= limit
d = d.assign(status=np.select(
    [high & active, high & ~active, active & (orders >= orders.median()), active],
    ["1 Key account", "2 High value at risk", "3 Loyal", "4 To develop"], "5 Dormant"))
n, total = len(d), value.sum()

def freq(col, name):
    g = d.groupby(col).agg(Customers=("customer_name", "size"), Revenue=("total_spent_ttc_mad", "sum"))
    g = g.sort_values("Revenue", ascending=False) if col != "status" else g
    g["Percent"] = g["Revenue"] / max(g["Revenue"].sum(), 1) * 100
    g["Cumulative %"] = g["Percent"].cumsum()
    return g.reset_index().rename(columns={col: name, "Revenue": "Revenue (MAD)"})

means = d[["total_spent_ttc_mad", "total_orders", "days_since_last_order"]].describe().T.reset_index()
means.columns = ["Variable", "N", "Mean", "Std Dev", "Min", "Q1", "Median", "Q3", "Max"]
means["Variable"] = ["Spend (MAD)", "Orders", "Days since order"]
cols = ["customer_name", "segment", "city", "total_orders", "total_spent_ttc_mad", "days_since_last_order"]
names = ["Customer", "Segment", "City", "Orders", "Spend (MAD)", "Days since order"]
def listing(x):
    x = x.sort_values("total_spent_ttc_mad", ascending=False)[cols]
    x.columns = names
    return x
top, risk = listing(d).head(10), listing(d[d["status"] == "2 High value at risk"])
seg, city, status = freq("segment", "Segment"), freq("city", "City"), freq("status", "Status")

findings = [f"{n:,} customers spent {total:,.0f} MAD (TTC) in {orders.sum():,.0f} orders.",
            f"{seg.iloc[0, 0]} is the first segment: {seg['Percent'][0]:.1f}% of revenue.",
            f"{city.iloc[0, 0]} is the first city: {city['Percent'][0]:.1f}% of revenue.",
            f"The top 10 customers bring {top['Spend (MAD)'].sum() / max(total, 1):.1%} of revenue."]
actions = [f"Contact high-value inactive customers first: {len(risk)} found (past spend: {risk['Spend (MAD)'].sum():,.0f} MAD).",
           f"Give each of the {int((high & active).sum())} key accounts a named follow-up.",
           f"Make a follow-up offer to the {int((d['status'] == '4 To develop').sum())} customers to develop."]
if "SYNTHETIC" in src.name.upper():
    findings.append("Note: synthetic data, for demonstration only.")

tables = [("Table 1. Summary statistics (MEANS)", means), ("Table 2. Revenue by segment (FREQ)", seg),
          ("Table 3. Revenue by city", city), ("Table 4. Customer status", status),
          ("Table 5. Top 10 customers", top), ("Table 6. High value at risk (first 15)", risk.head(15))]
services = [c for c in d.columns if c.startswith("used_")]
if services:
    rows = [[c[5:].replace("_", " ").title(), int((d[c] == "Yes").sum()), (d[c] == "Yes").mean() * 100] for c in services]
    tables.append(("Table 7. Service adoption", pd.DataFrame(rows, columns=["Service", "Customers", "Percent"]).sort_values("Percent", ascending=False)))

def fmt(t):
    return t.apply(lambda s: s.map(lambda v: "." if pd.isna(v) else f"{v:,.1f}" if isinstance(v, float) else str(v)))

def make_pdf():
    S = getSampleStyleSheet()
    for k in ["Title", "Heading2"]:
        S[k].textColor = colors.HexColor(NAVY)
    cell = S["BodyText"].clone("c", fontSize=7, leading=9)
    head = cell.clone("h", fontName="Helvetica-Bold", textColor=colors.HexColor(NAVY))
    story = [Paragraph("B2B Customer Report", S["Title"]),
             Paragraph(escape(f"{author}  {date.today():%d %B %Y}. Inactive: no order for more than {limit} days."), S["Normal"]),
             Paragraph("Key findings", S["Heading2"])]
    story += [Paragraph(escape(f), S["Normal"], bulletText="•") for f in findings]
    story += [Paragraph("Recommended actions", S["Heading2"])]
    story += [Paragraph(escape(a), S["Normal"], bulletText="•") for a in actions]
    fig, ax = plt.subplots(figsize=(7, 2.8), dpi=170)
    ax.barh(seg["Segment"], seg["Revenue (MAD)"] / 1e6, color=BLUE, edgecolor=NAVY)
    ax.invert_yaxis(); ax.set_title("Revenue by segment (million MAD)", color=NAVY)
    img = io.BytesIO(); fig.tight_layout(); fig.savefig(img, format="png"); plt.close(fig); img.seek(0)
    story += [Spacer(1, 10), Image(img, width=500, height=200)]
    for title, t in tables:
        rows = [[Paragraph(escape(str(c)), head) for c in t.columns]]
        rows += [[Paragraph(escape(v), cell) for v in r] for r in fmt(t).values]
        tb = Table(rows, colWidths=[515 / len(t.columns)] * len(t.columns), repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(HEAD)), ("GRID", (0, 0), (-1, -1), .5, colors.HexColor(LINE))]))
        story += [Paragraph(title, S["Heading2"]), tb]
    buf = io.BytesIO()
    page = lambda c, doc: c.drawRightString(555, 25, f"Page {doc.page}")
    SimpleDocTemplate(buf, leftMargin=40, rightMargin=40).build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()

def show(title, t):
    st.markdown(f'<div class="sec">{title}</div><div style="overflow-x:auto">{fmt(t).to_html(index=False, classes="sas", border=0)}</div>', unsafe_allow_html=True)

st.download_button("Download PDF report", make_pdf(), "b2b_report.pdf", "application/pdf", type="primary")
k = st.columns(4)
k[0].metric("Customers", f"{n:,}")
k[1].metric("Revenue (M MAD)", f"{total / 1e6:,.1f}")
k[2].metric("Average order (MAD)", f"{total / max(orders.sum(), 1):,.0f}")
k[3].metric("High value at risk", len(risk))
t1, t2, t3 = st.tabs(["Dashboard", "SAS tables", "Action plan"])
with t1:
    for f in findings:
        st.write("- " + f)
    a, b = st.columns(2)
    for box, g, c in [(a, seg, "Segment"), (b, city, "City"), (a, status, "Status")]:
        fig = px.bar(g, x="Revenue (MAD)", y=c, orientation="h", title=f"Revenue by {c.lower()}", color_discrete_sequence=[BLUE])
        fig.update_yaxes(autorange="reversed")
        box.plotly_chart(fig, width="stretch")
with t2:
    for title, t in tables:
        show(title, t)
with t3:
    for a in actions:
        st.write("- " + a)
    show("High value at risk: full list", risk)
    st.download_button("Export list (CSV)", risk.to_csv(index=False, sep=";").encode("utf-8-sig"), "to_contact.csv", "text/csv")
