import html, io
from datetime import date
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd, plotly.express as px, streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak

st.set_page_config(page_title="Product Analysis Report", layout="wide")
NAVY, BLUE, GRID = "#00386B", "#0766D1", "#C1C9D6"
st.markdown(f"""<style>
[data-testid="stAppViewContainer"]{{background:#F4F6F9}}
html,body,[data-testid="stMarkdownContainer"]{{font-family:Arial,sans-serif}}
div[data-testid="stMetric"]{{background:white;border:1px solid {GRID};border-top:3px solid {NAVY};padding:12px}}
div[data-testid="stMetric"] *{{color:#111}}
.bar{{background:{NAVY};color:white;padding:14px 20px;font-size:20px;font-weight:bold}}
.sec{{border-bottom:2px solid {NAVY};color:{NAVY};font-weight:bold;margin:18px 0 8px}}
</style>""", unsafe_allow_html=True)

@st.cache_data
def load(src):
    if src.name.lower().endswith(".xlsx"):
        d = pd.read_excel(src)
    else:
        d = pd.read_csv(src, sep=None, engine="python", encoding="utf-8-sig")
    miss = [c for c in ["sku", "model_name", "category", "final_price", "rating", "reviews_count"] if c not in d.columns]
    if miss:
        raise ValueError("missing columns: " + ", ".join(miss))
    d["category"] = d["category"].fillna("Unknown").map(lambda x: html.unescape(str(x)))
    for c in ["final_price", "rating", "reviews_count"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    return d

src = st.sidebar.file_uploader("Upload your data (CSV or Excel)", type=["csv", "xlsx"])
if src is None:
    st.info("Upload your product file from the sidebar to start."); st.stop()
try:
    raw = load(src)
except Exception as e:
    st.error(f"Could not read this file: {e}"); st.stop()
rate = st.sidebar.number_input("Exchange rate: 1 USD = ? MAD", 5.0, 20.0, 10.0, 0.05)
cats = st.sidebar.multiselect("Category", sorted(raw["category"].unique()))
author = st.sidebar.text_input("Author (PDF cover)", "")
df = raw[raw["category"].isin(cats)] if cats else raw
df = df.assign(price_mad=df["final_price"] * rate)
n = len(df)
if n == 0:
    st.warning("No data."); st.stop()
priced, rated = df.dropna(subset=["price_mad"]), df.dropna(subset=["rating"])

# ---------- tables ----------
def describe():
    rows = []
    for col, name in [("price_mad", "Price (MAD)"), ("rating", "Rating"), ("reviews_count", "Reviews")]:
        s = df[col].dropna()
        v = [s.mean(), s.std(), s.min(), s.quantile(.25), s.median(), s.quantile(.75), s.max()]
        rows.append([name, len(s), n - len(s)] + ["." if pd.isna(x) else f"{x:,.1f}" for x in v])
    return pd.DataFrame(rows, columns=["Variable", "N", "N Miss", "Mean", "Std Dev", "Min", "Q1", "Median", "Q3", "Max"])

def by_category():
    g = df.groupby("category").agg(Products=("category", "size"), Median_price=("price_mad", "median"), Mean_rating=("rating", "mean"))
    g["Percent"] = g["Products"] / n * 100
    g = g.sort_values("Products", ascending=False).head(10).reset_index()
    g.columns = ["Category", "Products", "Median price (MAD)", "Mean rating", "Percent"]
    return g.round(1).astype(object).fillna(".")

def quality():
    cols = {"final_price": "Price", "rating": "Rating", "model_name": "Product name", "color": "Colour", "size": "Size", "designer": "Designer"}
    return pd.DataFrame([[v, int(df[k].isna().sum()), round(df[k].isna().mean() * 100, 1)] for k, v in cols.items() if k in df], columns=["Variable", "N Miss", "Percent missing"])

def low_rated():
    x = df[df["rating"] < 3.5].sort_values("reviews_count", ascending=False).head(10)
    return x[["sku", "model_name", "category", "rating", "reviews_count", "price_mad"]].round(1).astype(object).fillna(".")

def bands():
    b = pd.cut(priced["price_mad"], [0, 200, 500, 1000, 3000, float("inf")], labels=["<=200", "200-500", "500-1,000", "1,000-3,000", ">3,000"], include_lowest=True)
    return b.value_counts(sort=False).rename_axis("Price band (MAD)").reset_index(name="Products")

def findings():
    top = df["category"].value_counts()
    out = [f"Largest category: {top.index[0]} ({top.iloc[0] / n:.1%} of products). This measures range size, not sales.",
           f"{n - len(priced):,} products ({(n - len(priced)) / n:.1%}) have no price. Complete the price list before any offer."]
    if len(priced):
        out.append(f"Median price is {priced.price_mad.median():,.0f} MAD and mean price is {priced.price_mad.mean():,.0f} MAD.")
    both = df[["price_mad", "rating"]].dropna()
    if len(both) > 2:
        r = both.price_mad.corr(both.rating, method="spearman")
        if pd.notna(r):
            out.append(f"Spearman correlation between price and rating: {r:.2f} (N = {len(both):,}). Correlation is not causation.")
    out.append(f"{int((df.rating < 3.5).sum()):,} products are rated below 3.5: review them first.")
    if "in_stock" in df and not df["in_stock"].astype(str).str.lower().eq("true").any():
        out.append("No product is marked in stock: verify this field before using it.")
    out.append("The file has no customers or orders, so sales and customer behaviour cannot be measured.")
    return out

# ---------- PDF ----------
def chart(labels, values, title):
    fig, ax = plt.subplots(figsize=(7.2, 3.2), dpi=180)
    ax.barh([str(x) for x in labels], values, color=BLUE, edgecolor=NAVY)
    ax.invert_yaxis(); ax.set_title(title, color=NAVY, fontweight="bold"); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True)
    buf = io.BytesIO(); fig.tight_layout(); fig.savefig(buf, format="png"); plt.close(fig); buf.seek(0)
    return Image(buf, width=510, height=227)

def make_pdf():
    S = getSampleStyleSheet()
    for k in ["Title", "Heading2"]:
        S[k].textColor = colors.HexColor(NAVY)
    cell = S["BodyText"].clone("cell", fontSize=7, leading=9)
    head = cell.clone("head", textColor=colors.white, fontName="Helvetica-Bold")
    def table(t, widths=None):
        data = [[Paragraph(escape(str(c)), head) for c in t.columns]] + [[Paragraph(escape(str(v)), cell) for v in r] for r in t.values]
        x = Table(data, colWidths=widths or [515 / len(t.columns)] * len(t.columns), repeatRows=1)
        x.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor(GRID)),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EDF2F9")]), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        return x
    def footer(c, d):
        c.setStrokeColor(colors.HexColor(NAVY)); c.line(40, 40, 555, 40)
        c.setFont("Helvetica", 8); c.drawString(40, 28, "Product Analysis Report"); c.drawRightString(555, 28, f"Page {d.page}")
    story = [Paragraph("Product Analysis Report", S["Title"]),
             Paragraph(escape(f"{author} | {date.today():%d %B %Y} | {n:,} products | 1 USD = {rate:.2f} MAD"), S["Normal"]),
             Paragraph(escape("Filter: " + (", ".join(cats) if cats else "all categories")), S["Normal"]),
             Paragraph("1. Key findings", S["Heading2"])]
    story += [Paragraph(escape(f), S["Normal"], bulletText="•") for f in findings()]
    story += [Paragraph("2. Summary statistics", S["Heading2"]), table(describe()),
              Paragraph("3. Data quality", S["Heading2"]), table(quality()), PageBreak(),
              Paragraph("4. Top categories", S["Heading2"])]
    g = by_category()
    story += [chart(g["Category"], g["Products"], "Number of products"), table(g), Paragraph("5. Price distribution", S["Heading2"])]
    b = bands()
    story += [chart(b.iloc[:, 0], b["Products"], "Products by price band (MAD)")]
    low = low_rated()
    if len(low):
        story += [Paragraph("6. Lowest-rated products with most reviews", S["Heading2"]), table(low)]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=55).build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()

# ---------- screen ----------
def sec(t): st.markdown(f'<div class="sec">{t}</div>', unsafe_allow_html=True)
def show(t): st.dataframe(t, hide_index=True, width="stretch")
def bar(x, y, title):
    fig = px.bar(x=y, y=x, orientation="h", title=title, color_discrete_sequence=[BLUE], labels={"x": "Products", "y": ""})
    fig.update_yaxes(autorange="reversed"); fig.update_layout(paper_bgcolor="white", plot_bgcolor="white", font_color="#111")
    st.plotly_chart(fig, width="stretch", theme=None)

st.markdown('<div class="bar">Product Analysis Report</div>', unsafe_allow_html=True)
st.download_button("Download PDF report", make_pdf(), "product_report.pdf", "application/pdf", type="primary")
k = st.columns(4)
k[0].metric("Products", f"{n:,}")
k[1].metric("Median price (MAD)", f"{priced.price_mad.median():,.0f}" if len(priced) else "n/a")
k[2].metric("Mean rating", f"{rated.rating.mean():.2f}" if len(rated) else "n/a")
k[3].metric("Price coverage", f"{len(priced) / n:.0%}")
t1, t2, t3, t4 = st.tabs(["Summary", "Distributions", "Data quality", "Data"])
with t1:
    sec("Key findings")
    for f in findings(): st.write("- " + f)
    sec("Summary statistics"); show(describe())
with t2:
    g, b = by_category(), bands()
    a, c = st.columns(2)
    with a: bar(g["Category"], g["Products"], "Top categories")
    with c: bar(b.iloc[:, 0].astype(str), b["Products"], "Price bands (MAD)")
    sec("Category table"); show(g)
with t3:
    sec("Missing values"); show(quality())
    st.write(f"Duplicate SKUs: {int(df['sku'].duplicated().sum())}")
    sec("Low-rated products"); show(low_rated())
with t4:
    out = df[["sku", "model_name", "category", "final_price", "price_mad", "rating", "reviews_count"]].rename(columns={"final_price": "price_usd"})
    show(out)
    st.download_button("Export CSV", out.to_csv(index=False, sep=";").encode("utf-8-sig"), "products_mad.csv", "text/csv")
