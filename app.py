import plotly.express as px, streamlit as st
import pandas as pd
import analytics as an, reports

NAVY, BLUE, YELLOW = "#00386B", "#0058A3", "#FFDB00"
st.set_page_config(page_title="B2B Customer Intelligence", layout="wide")
st.markdown(f"""<style>[data-testid="stAppViewContainer"]{{background:#fff;color:#111}}
.bar{{background:{NAVY};color:white;padding:14px 20px;font-size:22px;font-weight:700;border-bottom:5px solid {YELLOW}}}
div[data-testid="stMetric"]{{background:#F5F7FA;border-left:4px solid {BLUE};padding:10px}}
div[data-testid="stMetric"] *{{color:{NAVY}}}</style>""", unsafe_allow_html=True)
st.markdown('<div class="bar">B2B Customer Intelligence</div>', unsafe_allow_html=True)
st.caption("Synthetic data for demonstration. Not actual IKEA results.")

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

PAGES = ["Executive overview", "Sales and revenue", "Customers and RFM", "Retention and churn risk", "Services and opportunities", "Action center and data quality"]
page = st.sidebar.radio("Section", PAGES)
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
d = an.analyse(d, warn, limit)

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

if page == PAGES[0]:
    kpis([("Customers", f"{len(d):,}"), ("Revenue (M MAD)", f"{total / 1e6:,.1f}"), ("Orders", f"{orders:,.0f}"), ("Average order (MAD)", f"{total / orders if orders else 0:,.0f}"), ("Repeat customers", f"{repeat:.0%}")])
    a, b = st.columns(2); bar(seg, "Revenue", "segment", "Revenue by segment", a); bar(status, "Customers", "retention", "Customers by activity", b)
    st.subheader("Business insights")
    for r in findings.itertuples():
        with st.container(border=True):
            st.markdown(f"**{r.Finding}**  \nEvidence: {r.Evidence}  \nImplication: {r.Implication}  \nAction: {r.Action}")
elif page == PAGES[1]:
    kpis([("Units bought", f"{units:,.0f}"), ("Units returned", f"{returned:,.0f}"), ("Return rate", f"{rate:.2%}"), ("Top 10 share", f"{d.total_spent_ttc_mad.nlargest(10).sum() / total if total else 0:.1%}")])
    for t, c, name in [(seg, "segment", "segment"), (city, "city", "city"), (sector, "sector", "business sector"), (cat, "favorite_category", "customers' favorite category"), (chan, "preferred_channel", "preferred channel")]:
        a, b = st.columns(2); bar(t, "Revenue", c, f"Revenue by {name}", a)
        with b: table(t[[c, "Customers", "Average_spend", "Revenue_%", "Return_%"]])
    st.caption("Category and channel are each customer's preference: their whole spend is counted there, not actual sales per category or channel.")
    cols = ["customer_name", "segment", "total_spent_ttc_mad", "total_orders"]
    table(d.nlargest(10, "total_spent_ttc_mad")[cols], "Top 10 customers"); table(d.nsmallest(10, "total_spent_ttc_mad")[cols], "Bottom 10 customers")
elif page == PAGES[2]:
    st.info("R, F and M are scored 1 to 5 by rank (5 is best). New: first order within 365 days of the latest order in the data.")
    a, b = st.columns(2); bar(rfm, "Customers", "rfm_segment", "Customers by group", a); bar(rfm, "Revenue", "rfm_segment", "Revenue by group", b)
    table(pd.DataFrame({"Group": ["Champions", "Loyal Customers", "Potential Loyalists", "New Customers", "At Risk", "Hibernating", "Others"], "What to do": ["Reward and protect", "Offer services and bundles", "Encourage the next order", "Onboard and follow up", "Call before they leave", "Low-cost reactivation", "Review individually"]}))
    table(d[["customer_name", "segment", "R", "F", "M", "rfm_segment", "total_spent_ttc_mad"]], "Customer RFM table")
elif page == PAGES[3]:
    st.info(f"Active: up to {warn} days. At risk: {warn + 1} to {limit}. Inactive: over {limit} or never ordered. These are rules, not churn rates or predictions.")
    n = d.retention.value_counts()
    kpis([("Active", n.get("Active", 0)), ("At risk", n.get("At risk", 0)), ("Inactive", n.get("Inactive", 0)), ("High value not active", int((d.high_value & (d.retention != "Active")).sum()))])
    st.plotly_chart(px.histogram(d, x="days_since_last_order", nbins=30, title="Days since last order", color_discrete_sequence=[BLUE], template="plotly_white"), width="stretch")
    table(pd.crosstab(d.sector, d.retention).reset_index(), "Activity by sector")
    table(listing[listing.retention != "Active"], "Reactivation opportunities")
elif page == PAGES[4]:
    st.info("Suggestions come from simple rules on services used, favorite category, segment and spend. Validate them with the customer.")
    long = adopt.melt("Segment", var_name="Service", value_name="Adoption %")
    st.plotly_chart(px.bar(long, x="Adoption %", y="Segment", color="Service", barmode="group", template="plotly_white"), width="stretch")
    table(adopt, "Adoption by segment (%)")
    table(listing[listing.cross_sell != ""][["customer_name", "segment", "total_spent_ttc_mad", "cross_sell"]], "Cross-selling")
    table(listing[listing.upsell != ""][["customer_name", "segment", "total_spent_ttc_mad", "upsell"]], "Upselling")
else:
    st.info("Priority (0 to 100): 50 points spend rank, 30 points inactivity, 20 points no account manager.")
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
    st.caption("Your file is never modified. Analysis uses a copy with numbers and dates converted and blank labels set to Unknown.")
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
