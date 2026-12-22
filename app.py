import html
from pathlib import Path
import pandas as pd, plotly.express as px, streamlit as st

st.set_page_config(page_title="IKEA Dashboard", page_icon="📊", layout="wide")
B, Y = "#0058A3", "#FFDB00"
COLORS = [B, Y, "#003E72", "#4A90D9", "#F2B705", "#9BC4EA"]
st.markdown(f"""<style>
[data-testid="stAppViewContainer"]{{background:#f0f2f6}}
[data-testid="stSidebar"]{{background:{B}}}
[data-testid="stSidebar"] h3,[data-testid="stSidebar"] label,[data-testid="stSidebar"] p{{color:white!important}}
div[data-testid="stMetric"]{{background:white;border-radius:12px;padding:16px;box-shadow:0 2px 8px rgba(0,0,0,.07);border-top:4px solid {Y}}}
div[data-testid="stMetric"] *{{color:#1e2d3d}}
.section-title{{font-size:16px;font-weight:600;color:#1e2d3d;margin:18px 0 10px;border-left:4px solid {B};padding-left:10px}}
.note{{background:white;border-left:4px solid {Y};border-radius:0 8px 8px 0;padding:10px 14px;margin:5px 0;color:#1e2d3d;font-size:13px}}
@media print{{[data-testid="stSidebar"],header{{display:none}} *{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}}}
</style>""", unsafe_allow_html=True)

def title(t): st.markdown(f'<div class="section-title">{t}</div>', unsafe_allow_html=True)
def note(t): st.markdown(f'<div class="note">{t}</div>', unsafe_allow_html=True)
def show(fig):
    fig.update_layout(height=340, margin=dict(t=45,b=10,l=10,r=10), showlegend=False, paper_bgcolor="white", plot_bgcolor="white", font_color="#1e2d3d")
    st.plotly_chart(fig, width="stretch", theme=None)

@st.cache_data
def load():
    d = pd.read_csv(Path(__file__).parent / "Ikea-dataset-sample.csv")
    d["category"] = d["category"].map(html.unescape)
    return d

raw = load()
with st.sidebar:
    st.markdown("### ⚙️ Settings")
    rate = st.number_input("1 USD = ? MAD", 5.0, 20.0, 10.0, 0.05)
    cats = st.multiselect("Category", sorted(raw["category"].unique()))
    printing = st.toggle("Print view (all sections)")

df = raw[raw["category"].isin(cats)] if cats else raw.copy()
df = df.assign(price_mad=df["final_price"] * rate)
priced, rated, n = df.dropna(subset=["price_mad"]), df.dropna(subset=["rating"]), len(df)

st.markdown(f'<div style="background:{B};padding:18px 24px;border-radius:14px;border-bottom:6px solid {Y};color:white;margin-bottom:18px"><b style="font-size:20px">IKEA — Product Dashboard for B2B Decisions</b><br><span style="font-size:12px">{n:,} products · prices in MAD (1 USD = {rate:.2f} MAD) · no customer or sales data</span></div>', unsafe_allow_html=True)

def quality():
    title("Data quality (read first)")
    c = st.columns(4)
    c[0].metric("Products", f"{n:,}")
    c[1].metric("With price", f"{len(priced)/n:.0%}")
    c[2].metric("With rating", f"{len(rated)/n:.0%}")
    c[3].metric("Duplicate SKUs", int(df["sku"].duplicated().sum()))
    cols = {"final_price":"Price","rating":"Rating","model_name":"Product name","color":"Colour","size":"Size","designer":"Designer"}
    q = pd.DataFrame({"Field": list(cols.values()), "Missing %": [round(df[k].isna().mean()*100,1) for k in cols]})
    show(px.bar(q, x="Missing %", y="Field", orientation="h", text="Missing %", range_x=[0,110], color_discrete_sequence=[B], title="Missing values"))
    if not df["in_stock"].any(): note("⚠️ Every product shows <b>not in stock</b>. This field looks wrong: do not use it.")
    note("⚠️ No customers, orders or payments in this file: the B2B customer situation <b>cannot be measured</b>.")

def overview():
    title("Overview")
    c = st.columns(4)
    money = lambda v: "n/a" if pd.isna(v) else f"{v:,.0f} MAD"
    c[0].metric("Median price", money(priced["price_mad"].median()))
    c[1].metric("Average price", money(priced["price_mad"].mean()))
    c[2].metric("Average rating", "n/a" if rated.empty else f"{rated['rating'].mean():.1f} / 5")
    c[3].metric("Categories", df["category"].nunique())
    a, b = st.columns(2)
    with a:
        top = df["category"].value_counts().head(10).rename_axis("Category").reset_index(name="Products")
        fig = px.bar(top, x="Products", y="Category", orientation="h", text="Products", color_discrete_sequence=[B], title="Top categories by number of products")
        fig.update_yaxes(autorange="reversed"); show(fig)
    with b:
        if priced.empty: st.info("No price for this selection.")
        else:
            bands = pd.cut(priced["price_mad"], [0,200,500,1000,3000,float("inf")], labels=["≤200","200–500","500–1,000","1,000–3,000",">3,000"]).value_counts(sort=False)
            show(px.bar(x=bands.index.astype(str), y=bands.values, text=bands.values, labels={"x":"Price (MAD)","y":"Products"}, color_discrete_sequence=[B], title="Price bands"))

def analysis():
    title("Analysis and actions")
    if n: note(f"Range: <b>{df['category'].value_counts().index[0]}</b> is the largest category. This is range size, not sales.")
    note(f"Price list: <b>{n-len(priced):,}</b> products have no price. Ask for the full list before making a B2B offer.")
    low = rated[rated["rating"] < 3.5].sort_values("reviews_count", ascending=False)
    note(f"Quality: <b>{len(low)}</b> products are rated below 3.5. Check them before offering them to business customers.")
    if len(low): st.dataframe(low[["sku","model_name","category","rating","reviews_count","price_mad"]].head(10).round(1), hide_index=True, width="stretch")
    note("Next step: request customers, orders (date, quantity, amount) and payments for the last 12–24 months.")

def data():
    title("Data")
    out = df[["sku","model_name","category","final_price","price_mad","rating","reviews_count"]].rename(columns={"final_price":"price_usd"})
    st.dataframe(out, hide_index=True, width="stretch", height=420)
    st.download_button("📥 Export CSV", out.to_csv(index=False, sep=";").encode("utf-8-sig"), "ikea_mad.csv", "text/csv")

if printing:
    st.caption("Press Ctrl+P, then Save as PDF.")
    quality(); overview(); analysis()
else:
    for tab, f in zip(st.tabs(["✅ Data quality","📊 Overview","🔍 Analysis","🗂️ Data"]), [quality, overview, analysis, data]):
        with tab: f()
