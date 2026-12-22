import plotly.express as px, streamlit as st
import pandas as pd
import analytics as an, reports
import extra

NAVY, BLUE, YELLOW = "#00386B", "#0058A3", "#FFDB00"
st.set_page_config(page_title="B2B Customer Intelligence", layout="wide")
st.markdown(f"""<style>
h1, h2, h3 {{color: {NAVY};}}
[data-testid="stSidebar"] {{border-right: 6px solid {YELLOW};}}
[data-testid="stMetric"] {{border-top: 4px solid {BLUE};}}
.stButton button, .stDownloadButton button {{background: {NAVY}; color: white;}}
</style>""", unsafe_allow_html=True)
st.title("B2B Customer Intelligence · v2")
st.caption("Demo data")
src = st.sidebar.file_uploader("Upload customer file (CSV or Excel)", type=["csv", "xlsx"])
if src is None:
    st.info("Upload your customer file in the sidebar."); st.stop()
try:
    raw = an.load(src.getvalue(), src.name)
except Exception as e:
    st.error(f"Could not read this file: {e}"); st.stop()
miss = [c for c in an.NEED if c not in raw]
if miss:
    st.error("Missing columns: " + ", ".join(miss)); st.stop()

PAGES = ["Dashboard", "Sales & Revenue", "Customer Intelligence", "Retention & Risk", "Services & Opportunities", "Action Center"]
PAGES += extra.PAGES
MENU = PAGES[:2] + [PAGES[2], extra.PAGES[0], PAGES[3], PAGES[4], extra.PAGES[1], extra.PAGES[2], extra.PAGES[3], PAGES[5], extra.PAGES[4]]
page = st.sidebar.radio("Section", MENU)
d = an.prepare(raw)
chosen = []
for col, label in [("segment", "Segment"), ("city", "City"), ("sector", "Sector")]:
    pick = st.sidebar.multiselect(label, sorted(d[col].unique()))
    if pick:
        d = d[d[col].isin(pick)]; chosen.append(f"{label}: {', '.join(pick)}")
limit = st.sidebar.slider("Inactive after (days)", 60, 365, 180, 30)
warn = st.sidebar.slider("At risk after (days)", 30, limit - 30, min(90, limit - 30), 10)
if d.empty:
    st.warning("No data for this selection."); st.stop()
# Scores are computed on the whole file, then filtered
d = an.analyse(an.prepare(raw), warn, limit).loc[d.index]

total, orders = d.total_spent_ttc_mad.sum(), d.total_orders.sum()
units, returned = d.units_bought.sum(), d.units_returned.sum()
rate = returned / units if units else 0
repeat = (d.total_orders >= 2).mean()
findings = an.insights(d, limit)
seg, city, sector, cat, chan, mgr, rfm = [an.group(d, c) for c in ["segment", "city", "sector", "favorite_category", "preferred_channel", "account_manager", "rfm_segment"]]
status = an.group(d, "retention")
listing = d.sort_values("priority", ascending=False)[["customer_name", "segment", "city", "total_spent_ttc_mad", "total_orders", "days_since_last_order", "account_manager", "retention", "rfm_segment", "priority", "next_action", "cross_sell", "upsell"]]
services = [c for c in d if c.startswith("used_")]
adopt = pd.DataFrame([{"Segment": s, **{c[5:].replace("_", " "): round(100 * (g[c] == "Yes").mean(), 1) for c in services}} for s, g in d.groupby("segment")])

def table(t, title=None):
    if title: st.subheader(title)
    st.dataframe(t, hide_index=True, width="stretch")
def bar(t, x, y, title, where=st):
    f = px.bar(t, x=x, y=y, orientation="h", title=title, color_discrete_sequence=[BLUE], template="plotly_white")
    f.update_yaxes(autorange="reversed", title="")
    where.plotly_chart(f, width="stretch")
def kpis(items):
    for c, (label, value) in zip(st.columns(len(items)), items): c.metric(label, value)

if page in extra.PAGES:
    extra.render(page, d, raw, chosen, warn, limit); st.stop()

if page == PAGES[0]:
    dims = {"segment": "Segment", "city": "City", "rfm_segment": "Customer group", "retention": "Activity"}
    def picked(c):
        ev = st.session_state.get("sel_" + c)
        return [p["y"] for p in ev["selection"]["points"]] if ev else []
    def apply(skip=None):
        v = d
        for c in dims:
            if c != skip and picked(c): v = v[v[c].isin(picked(c))]
        return v
    v = apply()
    t, o = v.total_spent_ttc_mad.sum(), v.total_orders.sum()
    cards = [("Revenue (M MAD)", f"{t / 1e6:,.1f}"), ("Customers", f"{len(v):,}"), ("Orders", f"{o:,.0f}"), ("Average order (MAD)", f"{t / o if o else 0:,.0f}"), ("Inactive", int((v.retention == "Inactive").sum()))]
    for c, (label, value) in zip(st.columns(5), cards): c.metric(label, value, border=True)
    cols = st.columns(2) + st.columns(2)
    for box, (c, name) in zip(cols, dims.items()):
        g = an.group(apply(skip=c), c)
        y = "Customers" if c in ("rfm_segment", "retention") else "Revenue"
        f = px.bar(g, x=y, y=c, orientation="h", title=f"{y} by {name.lower()}", text_auto=".3s", color_discrete_sequence=[BLUE])
        f.update_yaxes(categoryorder="total ascending", title="")
        f.update_xaxes(title="", showticklabels=False)
        f.update_layout(height=300, margin=dict(l=0, r=0, t=40, b=0))
        with box.container(border=True):
            st.plotly_chart(f, width="stretch", key="sel_" + c, on_select="rerun", selection_mode="points")
    table(v.nlargest(10, "total_spent_ttc_mad")[["customer_name", "segment", "city", "total_spent_ttc_mad", "retention"]], "Top customers")
    with st.expander("Insights"):
        table(an.insights(v, limit) if len(v) else findings)
elif page == PAGES[1]:
    kpis([("Units bought", f"{units:,.0f}"), ("Units returned", f"{returned:,.0f}"), ("Return rate", f"{rate:.2%}"), ("Top 10 share", f"{d.total_spent_ttc_mad.nlargest(10).sum() / total if total else 0:.1%}")])
    for t, c, name in [(seg, "segment", "segment"), (city, "city", "city"), (sector, "sector", "business sector"), (cat, "favorite_category", "customers' favorite category"), (chan, "preferred_channel", "preferred channel")]:
        a, b = st.columns(2); bar(t, "Revenue", c, f"Revenue by {name}", a)
        with b: table(t[[c, "Customers", "Average_spend", "Revenue_%", "Return_%"]])
    cols = ["customer_name", "segment", "total_spent_ttc_mad", "total_orders"]
    table(d.nlargest(10, "total_spent_ttc_mad")[cols], "Top 10 customers"); table(d.nsmallest(10, "total_spent_ttc_mad")[cols], "Bottom 10 customers")
elif page == PAGES[2]:
    a, b = st.columns(2); bar(rfm, "Customers", "rfm_segment", "Customers by group", a); bar(rfm, "Revenue", "rfm_segment", "Revenue by group", b)
    table(pd.DataFrame({"Group": ["Champions", "Loyal Customers", "Potential Loyalists", "New Customers", "At Risk", "Hibernating", "Others"], "What to do": ["Reward and protect", "Offer services and bundles", "Encourage the next order", "Onboard and follow up", "Call before they leave", "Low-cost reactivation", "Review individually"]}))
    table(d[["customer_name", "segment", "R", "F", "M", "rfm_segment", "total_spent_ttc_mad"]], "Customer RFM table")
elif page == PAGES[3]:
    n = d.retention.value_counts()
    kpis([("Active", n.get("Active", 0)), ("At risk", n.get("At risk", 0)), ("Inactive", n.get("Inactive", 0)), ("High value not active", int((d.high_value & (d.retention != "Active")).sum()))])
    st.plotly_chart(px.histogram(d, x="days_since_last_order", nbins=30, title="Days since last order", color_discrete_sequence=[BLUE], template="plotly_white"), width="stretch")
    table(pd.crosstab(d.sector, d.retention).reset_index(), "Activity by sector")
    table(listing[listing.retention != "Active"], "Reactivation opportunities")
elif page == PAGES[4]:
    long = adopt.melt("Segment", var_name="Service", value_name="Adoption %")
    st.plotly_chart(px.bar(long, x="Adoption %", y="Segment", color="Service", barmode="group", template="plotly_white"), width="stretch")
    table(adopt, "Adoption by segment (%)")
    table(listing[listing.cross_sell != ""][["customer_name", "segment", "total_spent_ttc_mad", "cross_sell"]], "Cross-selling")
    table(listing[listing.upsell != ""][["customer_name", "segment", "total_spent_ttc_mad", "upsell"]], "Upselling")
else:
    table(mgr[["account_manager", "Customers", "Revenue", "Average_spend"]], "Account management")
    views = {"All": listing, "High value at risk": listing[d.loc[listing.index].high_value & (listing.retention != "Active")], "Reactivation": listing[listing.retention == "Inactive"], "No account manager": listing[listing.account_manager != "Yes"], "Cross-selling": listing[listing.cross_sell != ""]}
    pick = st.selectbox("Action list", list(views)); q = st.text_input("Search customer name")
    out = views[pick]
    if q: out = out[out.customer_name.astype(str).str.contains(q, case=False, regex=False)]
    table(out)
    a, b = st.columns(2)
    a.download_button("Export CSV", out.to_csv(index=False, sep=";").encode("utf-8-sig"), "action_list.csv", "text/csv")
    b.download_button("Export Excel", reports.excel({"Actions": out}), "action_list.xlsx")
    q_table = an.quality(raw)
    st.subheader("Data quality (whole uploaded file)")
    if len(q_table): table(q_table)
    else: st.success("No problems detected.")

st.sidebar.divider()
if st.sidebar.button("Prepare reports"):
    summary = f"{len(d):,} customers, {total:,.0f} MAD, {orders:,.0f} orders, {rate:.2%} returns, {repeat:.0%} repeat. Filters: {'; '.join(chosen) or 'none'}. At risk after {warn} days, inactive after {limit}."
    short = listing[["customer_name", "total_spent_ttc_mad", "retention", "priority", "next_action"]]
    cross = listing[listing.cross_sell != ""][["customer_name", "cross_sell"]]
    cols = ["Customers", "Revenue", "Revenue_%"]
    sections = [("Sales by segment", seg[["segment"] + cols]), ("Sales by city", city[["city"] + cols]), ("RFM segments", rfm[["rfm_segment"] + cols]), ("Retention", status[["retention"] + cols]), ("Cross-selling (first 15)", cross.head(15)), ("Upselling (first 10)", listing[listing.upsell != ""][["customer_name", "upsell"]].head(10)), ("Priority customers (top 20)", short.head(20))]
    charts = [("Revenue by segment (MAD)", seg.set_index("segment").Revenue), ("Customers by RFM group", rfm.set_index("rfm_segment").Customers)]
    st.sidebar.download_button("Download PDF", reports.pdf(summary, sections, charts, findings), "b2b_report.pdf", "application/pdf")
    st.sidebar.download_button("Download Excel", reports.excel({"Customers": listing, "Segments": seg, "Cities": city, "RFM": rfm, "Insights": findings}), "b2b_report.xlsx")
