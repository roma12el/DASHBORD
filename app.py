import io
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd, plotly.express as px, streamlit as st
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Image

NAVY, BLUE = "#00386B", "#0766D1"
NEED = ["customer_id", "customer_name", "segment", "city", "total_orders", "total_spent_ttc_mad",
        "units_bought", "units_returned", "days_since_last_order"]

def read(src):
    src.seek(0)
    st.session_state["file_name"] = src.name
    try:
        if src.name.lower().endswith(".xlsx"):
            return pd.read_excel(src)
        return pd.read_csv(src, sep=None, engine="python", encoding="utf-8-sig")
    except Exception as e:
        st.error(f"Could not read this file: {e}"); st.stop()

def is_customer_file(d):
    return set(NEED) <= set(d.columns)

def group(d, col):
    g = d.groupby(col).agg(Customers=("customer_id", "size"), Orders=("total_orders", "sum"), Revenue=("total_spent_ttc_mad", "sum"))
    g["Share %"] = (g["Revenue"] / max(g["Revenue"].sum(), 1) * 100).round(1)
    return g.sort_values("Revenue", ascending=False).round(0 if col is None else 1).reset_index()

def make_pdf(findings, tables, seg):
    S = getSampleStyleSheet()
    cell = S["BodyText"].clone("cell", fontSize=7, leading=9)
    head = cell.clone("head", textColor=colors.white, fontName="Helvetica-Bold")
    story = [Paragraph("B2B Customer Report", S["Title"])]
    story += [Paragraph(escape(f), S["Normal"], bulletText="•") for f in findings]
    fig, ax = plt.subplots(figsize=(7, 3), dpi=180)
    ax.barh(seg["segment"], seg["Revenue"] / 1e6, color=BLUE)
    ax.invert_yaxis(); ax.set_title("Revenue by segment (million MAD)", color=NAVY)
    img = io.BytesIO(); fig.tight_layout(); fig.savefig(img, format="png"); plt.close(fig); img.seek(0)
    story.append(Image(img, width=500, height=214))
    for title, t in tables:
        rows = [[Paragraph(escape(str(c)), head) for c in t.columns]]
        rows += [[Paragraph(escape(f"{v:,.0f}" if isinstance(v, float) and v >= 1000 else str(v)), cell) for v in r]
                 for r in t.itertuples(index=False)]
        tb = Table(rows, colWidths=[515 / len(t.columns)] * len(t.columns), repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)), ("GRID", (0, 0), (-1, -1), .4, colors.grey)]))
        story += [Paragraph(title, S["Heading2"]), tb]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, leftMargin=40, rightMargin=40).build(story)
    return buf.getvalue()

def render(d):
    st.markdown('<div class="bar">B2B Customer Report</div>', unsafe_allow_html=True)
    for c, label in [("segment", "Segment"), ("city", "City")]:
        pick = st.sidebar.multiselect(label, sorted(d[c].dropna().unique()))
        if pick:
            d = d[d[c].isin(pick)]
    limit = st.sidebar.slider("Inactive after (days)", 30, 365, 180, 30)
    if d.empty:
        st.warning("No data."); st.stop()
    n, total, orders = len(d), d["total_spent_ttc_mad"].sum(), d["total_orders"].sum()
    top = d.nlargest(10, "total_spent_ttc_mad")[["customer_name", "segment", "city", "total_orders", "total_spent_ttc_mad"]]
    late = d[d["days_since_last_order"] > limit].sort_values("total_spent_ttc_mad", ascending=False)
    late = late[["customer_name", "city", "days_since_last_order", "total_spent_ttc_mad"]]
    seg, city = group(d, "segment"), group(d, "city")
    never = int((d["total_orders"] == 0).sum())
    returns = d["units_returned"].sum() / max(d["units_bought"].sum(), 1)
    findings = [f"{n:,} customers, {orders:,.0f} orders, {total:,.0f} MAD spent (TTC).",
                f"Top segment: {seg.segment[0]} ({seg['Share %'][0]}% of revenue).",
                f"The 10 largest customers bring {top.total_spent_ttc_mad.sum() / max(total, 1):.1%} of revenue.",
                f"{len(late):,} customers have not ordered for more than {limit} days. {never} never ordered.",
                f"Return rate: {returns:.2%} of units."]
    if "SYNTHETIC" in st.session_state.get("file_name", ""):
        findings.append("Synthetic data: for demonstration only, not real customers.")
    k = st.columns(4)
    k[0].metric("Customers", f"{n:,}")
    k[1].metric("Revenue (M MAD)", f"{total / 1e6:,.1f}")
    k[2].metric("Average order (MAD)", f"{total / max(orders, 1):,.0f}")
    k[3].metric("Inactive", f"{len(late):,}")
    for f in findings:
        st.write("- " + f)
    a, b = st.columns(2)
    for box, g, c in [(a, seg, "segment"), (b, city, "city")]:
        fig = px.bar(g, x="Revenue", y=c, orientation="h", title=f"Revenue by {c}", color_discrete_sequence=[BLUE])
        fig.update_yaxes(autorange="reversed")
        box.plotly_chart(fig, width="stretch")
    tables = [("Segments", seg), ("Cities", city), ("Top 10 customers", top), ("Inactive customers (top 15)", late.head(15))]
    for title, t in tables:
        st.markdown(f'<div class="sec">{title}</div>', unsafe_allow_html=True)
        st.dataframe(t, hide_index=True, width="stretch")
    st.download_button("Download PDF report", make_pdf(findings, tables, seg), "customer_report.pdf", "application/pdf", type="primary")
    st.download_button("Export inactive customers", late.to_csv(index=False, sep=";").encode("utf-8-sig"), "inactive.csv", "text/csv")
