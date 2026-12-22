"""Customer 360, alerts, Pareto, comparison, watchlist and custom reports."""
import io, sqlite3
from datetime import date
from xml.sax.saxutils import escape
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd, plotly.graph_objects as go, streamlit as st
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Image

NAVY, BLUE, YELLOW = "#00386B", "#0058A3", "#FFDB00"
PAGES = ["Customer 360 and comparison", "Business Alerts", "Revenue concentration", "Customer Watchlist", "Custom Reports"]
DB = "watchlist.db"
STATUSES = ["Pending", "Contacted", "Follow-up required", "Resolved"]
RETURN_LIMIT = 0.02

def enrich(d):
    d = d.copy()
    d["key"] = (d.customer_id if "customer_id" in d else d.customer_name).astype(str)
    d["status"] = d.retention.mask(d.total_orders <= 0, "Never purchased")
    d["return_rate"] = d.units_returned / d.units_bought.where(d.units_bought > 0)
    lost = d.status.isin(["At risk", "Inactive"])
    d["level"] = "Low"
    d.loc[lost | (d.account_manager != "Yes"), "level"] = "Medium"
    d.loc[lost & d.high_value, "level"] = "High"
    return d

def reasons(r, warn, limit):
    """Observed facts first, then rule-based interpretation."""
    facts = [f"Past revenue {r.total_spent_ttc_mad:,.0f} MAD over {r.total_orders:,.0f} orders"]
    facts.append("No purchase recorded" if r.total_orders <= 0 else
                 "Last order date unknown" if pd.isna(r.days_since_last_order) else
                 f"{r.days_since_last_order:.0f} days since last order (at risk after {warn}, inactive after {limit})")
    facts.append(f"Account manager assigned: {r.account_manager}")
    why = []
    if r.high_value: why.append("High value: revenue in the top quarter of all customers")
    if r.level == "High": why.append("High priority: high value and no longer active")
    if r.status in ("At risk", "Inactive"): why.append(f"{r.status}: recency exceeds the chosen threshold")
    if r.cross_sell: why.append("Potential cross-selling (not a confirmed need): " + r.cross_sell)
    if r.upsell: why.append("Potential upselling (not a confirmed need): " + r.upsell)
    return facts, why

def alerts(d):
    """One alert per customer, so a situation is not repeated."""
    rows = []
    for r in d.itertuples():
        why = []
        if r.status in ("At risk", "Inactive"): why.append(("High-value customer not active" if r.high_value else "Inactivity threshold exceeded", "High" if r.high_value else "Medium"))
        if r.return_rate > RETURN_LIMIT: why.append((f"Return rate {r.return_rate:.1%}", "Medium"))
        if r.account_manager != "Yes": why.append(("No account manager", "Medium" if r.high_value else "Low"))
        if r.cross_sell: why.append(("Potential cross-selling", "Low"))
        if r.upsell: why.append(("Potential upselling", "Low"))
        if why:
            why.sort(key=lambda x: ["High", "Medium", "Low"].index(x[1]))
            rows.append([why[0][1], why[0][0], r.customer_name, r.key, "; ".join(w for w, _ in why), r.next_action, r.priority])
    t = pd.DataFrame(rows, columns=["Severity", "Alert", "Customer", "ID", "Reason", "Action", "Score"])
    order = t.Severity.map({"High": 0, "Medium": 1, "Low": 2})
    return t.assign(o=order).sort_values(["o", "Score"], ascending=[True, False]).drop(columns=["o", "Score"])

def pareto(d):
    p = d.sort_values("total_spent_ttc_mad", ascending=False)[["customer_name", "key", "total_spent_ttc_mad", "status"]].copy()
    total = p.total_spent_ttc_mad.sum()
    p["share_%"] = (100 * p.total_spent_ttc_mad / total if total else 0)
    p["cumulative_%"] = p["share_%"].cumsum()
    n = max(1, round(len(p) * .2))
    top = p["share_%"].head(n).sum()
    note = f"Top 20% ({n} customers) generate {top:.1f}% of revenue: " + ("concentrated." if top >= 60 else "moderately concentrated." if top >= 40 else "fairly spread out.")
    return p, note

def watch(sql, args=()):
    con = sqlite3.connect(DB)
    with con:
        con.execute("CREATE TABLE IF NOT EXISTS w(id TEXT PRIMARY KEY, reason TEXT, status TEXT, note TEXT)")
        out = con.execute(sql, args).fetchall()
    con.close()
    return out

# ---------- reports ----------
SECTIONS = ["KPIs", "Segments", "Cities and sectors", "RFM", "Retention", "Top and bottom customers", "Concentration", "Returns", "Opportunities", "Action plan", "Data quality"]
PRESETS = {"Executive Performance": ["KPIs", "Segments", "Concentration"],
           "Customer Portfolio": ["Segments", "RFM", "Top and bottom customers"],
           "Retention and Risk": ["Retention"],
           "Sales and Revenue": ["KPIs", "Segments", "Cities and sectors", "Top and bottom customers", "Concentration", "Returns"],
           "Cross-selling and Upselling": ["Opportunities"],
           "Customer Action Plan": ["Action plan"],
           "Data Quality": ["Data quality"]}
def advise(name, d):
    lost = d[d.status.isin(["At risk", "Inactive"])]
    hv = lost[lost.high_value]
    p = pareto(d)[0]
    text = {"Retention": f"Call the {len(hv)} high-value customers who are not active first ({hv.total_spent_ttc_mad.sum():,.0f} MAD past revenue).",
            "Concentration": f"Review the top 10 accounts regularly: they hold {p['share_%'].head(10).sum():.1f}% of revenue.",
            "Returns": f"Ask the {(d.return_rate > RETURN_LIMIT).sum()} customers above {RETURN_LIMIT:.0%} returns for their reasons.",
            "Opportunities": f"Validate the need with {((d.cross_sell != '') | (d.upsell != '')).sum()} customers before making offers.",
            "Action plan": f"Start with the {(d.level == 'High').sum()} High priority customers."}
    return text.get(name)

def build(name, d, q):
    """Return (title, table, chart series or None)."""
    def by(c): return d.groupby(c).agg(Customers=("key", "size"), Revenue=("total_spent_ttc_mad", "sum")).sort_values("Revenue", ascending=False).reset_index()
    cols = ["key", "customer_name", "total_spent_ttc_mad", "status"]
    if name == "KPIs":
        o = d.total_orders.sum()
        return [("Key indicators", pd.DataFrame({"KPI": ["Revenue (MAD)", "Customers", "Orders", "Average order (MAD)"], "Value": [f"{d.total_spent_ttc_mad.sum():,.0f}", len(d), f"{o:,.0f}", f"{d.total_spent_ttc_mad.sum() / o if o else 0:,.0f}"]}), None),
                ("Key insights", __import__("analytics").insights(d, 180)[["Finding", "Evidence", "Action"]], None)]
    if name == "Retention":
        lost = d[d.status.isin(["At risk", "Inactive"])].sort_values("priority", ascending=False)
        c = ["key", "customer_name", "total_spent_ttc_mad", "status", "next_action", "account_manager"]
        return [("Customers by status", by("status"), by("status").set_index("status").Customers),
                ("High-value customers not active", lost[lost.high_value][c], None), ("Other at-risk or inactive customers", lost[~lost.high_value][c], None)]
    if name in ("Segments", "Cities and sectors", "RFM"):
        keys = {"Segments": ["segment"], "Cities and sectors": ["city", "sector"], "RFM": ["rfm_segment"]}[name]
        return [(f"By {c}", by(c), by(c).set_index(c)["Customers" if c == "rfm_segment" else "Revenue"]) for c in keys]
    s = d.sort_values("total_spent_ttc_mad", ascending=False)
    if name == "Top and bottom customers": return [("Top customers", s[cols], None), ("Bottom customers", s[cols].iloc[::-1], None)]
    if name == "Concentration":
        p, note = pareto(d); return [(note, p.drop(columns="status"), None)]
    if name == "Returns": return [("Highest return rates", d[d.return_rate > 0].sort_values("return_rate", ascending=False)[["key", "customer_name", "units_bought", "units_returned", "return_rate"]], None)]
    if name == "Opportunities":
        used = d.filter(like="used_").apply(lambda r: ", ".join(c[5:] for c, v in r.items() if v == "Yes"), axis=1)
        o = d.assign(services=used)
        return [("Potential opportunities (to validate)", o[(o.cross_sell != "") | (o.upsell != "")][["customer_name", "services", "cross_sell", "upsell", "next_action"]], None)]
    if name == "Action plan": return [("Prioritized actions", d.sort_values("priority", ascending=False)[["key", "customer_name", "status", "level", "next_action", "account_manager"]], None)]
    return [("Data quality (whole file)", q, None)]

def pdf(title, note, picked, d, q, n, charts, tables, advice):
    S = getSampleStyleSheet(); small = S["BodyText"].clone("s", fontSize=7, leading=9)
    P = lambda v, s=small: Paragraph(escape(str(v)), s)
    head = small.clone("h", textColor=colors.white)
    story = [P(title, S["Title"]), P(f"{date.today():%d %B %Y}. {note}", S["Normal"])]
    for name in picked:
        story.append(P(name, S["Heading1"]))
        for heading, t, series in build(name, d, q):
            story.append(P(heading, S["Heading3"]))
            if charts and name == "Concentration":
                p = pareto(d)[0]
                fig, ax = plt.subplots(figsize=(7, 2.6), dpi=150)
                ax.bar(range(len(p)), p.total_spent_ttc_mad, color=BLUE); ax.set_xlabel("Customers ranked by revenue")
                ax2 = ax.twinx(); ax2.plot(range(len(p)), p["cumulative_%"], color=NAVY); ax2.set_ylim(0, 105); ax2.set_ylabel("Cumulative %")
                fig.tight_layout(); b = io.BytesIO(); fig.savefig(b, format="png"); plt.close(fig); b.seek(0)
                story.append(Image(b, width=500, height=186))
            if charts and series is not None:
                fig, ax = plt.subplots(figsize=(7, 2.6), dpi=150)
                ax.barh(series.index.astype(str), series.values, color=BLUE); ax.invert_yaxis(); fig.tight_layout()
                b = io.BytesIO(); fig.savefig(b, format="png"); plt.close(fig); b.seek(0)
                story.append(Image(b, width=500, height=186))
            if t.empty: story.append(P("No records for this selection."))
            elif tables or name == "KPIs":
                t = t.head(n)
                rows = [[P(c.replace("_", " "), head) for c in t.columns]] + [[P("" if pd.isna(v) else f"{v:,.2f}" if isinstance(v, float) else v) for v in r] for r in t.values]
                x = Table(rows, colWidths=[515 / len(t.columns)] * len(t.columns), repeatRows=1)
                x.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)), ("GRID", (0, 0), (-1, -1), .4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                story.append(x)
        if advice and advise(name, d): story.append(P("Recommendation: " + advise(name, d), S["Normal"]))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, leftMargin=40, rightMargin=40).build(story)
    return buf.getvalue()

# ---------- pages ----------
def table(t): st.dataframe(t, hide_index=True, width="stretch")

def render(page, view, raw, chosen, warn, limit):
    d = enrich(view)
    label = dict(zip(d.key, d.customer_name.astype(str) + " (" + d.key + ")"))
    st.header(page)
    if page == PAGES[0]:
        keys = st.multiselect("Select 1 customer (profile) or 2–3 (comparison)", list(label), format_func=label.get, max_selections=3)
        sel = d[d.key.isin(keys)]
        if len(sel) == 1:
            r = next(sel.itertuples()); facts, why = reasons(r, warn, limit)
            day = lambda x: "Unknown" if pd.isna(x) else f"{x:%d/%m/%Y}"
            st.subheader("Customer overview"); st.write(f"**{r.customer_name}** · ID {r.key} · {r.segment} · {r.city} · {r.sector}")
            st.subheader("Purchasing behavior and value")
            for c, (k, v) in zip(st.columns(4), [("Revenue (MAD)", f"{r.total_spent_ttc_mad:,.0f}"), ("Orders", f"{r.total_orders:,.0f}"), ("Average order", "n/a" if pd.isna(r.avg_order_value_mad) else f"{r.avg_order_value_mad:,.0f}"), ("Days since order", "n/a" if pd.isna(r.days_since_last_order) else f"{r.days_since_last_order:.0f}")]): c.metric(k, v)
            st.write(f"First order: {day(r.first_order)} · Last order: {day(r.last_order)} · Units bought / returned: {r.units_bought:,.0f} / {r.units_returned:,.0f}")
            st.write("Services used: " + (", ".join(c[5:].replace("_", " ") for c in sel.filter(like="used_") if sel[c].iloc[0] == "Yes") or "none recorded"))
            st.subheader("Retention, risk and opportunities")
            st.write(f"RFM: {r.rfm_segment} ({r.R}-{r.F}-{r.M}) · Status: {r.status} · Priority: {r.level}")
            st.markdown("**Observed facts**\n" + "".join(f"\n- {x}" for x in facts))
            st.markdown("**Why this classification**\n" + "".join(f"\n- {x}" for x in why or ["No specific rule triggered"]))
            st.info("Recommended action: " + r.next_action)
            reason = st.text_input("Reason for monitoring", why[0] if why else "")
            if st.button("Add to watchlist"):
                watch("INSERT OR IGNORE INTO w VALUES(?,?,?,?)", (r.key, reason, "Pending", "")); st.success("Saved.")
        elif len(sel) > 1:
            cols = ["total_spent_ttc_mad", "total_orders", "avg_order_value_mad", "days_since_last_order", "rfm_segment", "status", "units_returned"] + list(d.filter(like="used_"))
            table(sel.set_index("key")[["customer_name"] + cols].T.astype(str).reset_index())
            st.bar_chart(sel.set_index("customer_name").total_spent_ttc_mad, color=BLUE)
    elif page == PAGES[1]:
        p, note = pareto(d); st.warning(note)
        a = alerts(d); levels = st.multiselect("Severity", ["High", "Medium", "Low"], ["High", "Medium"])
        table(a[a.Severity.isin(levels)])
    elif page == PAGES[2]:
        p, note = pareto(d); st.write(note)
        x = p.key.map(label)
        f = go.Figure([go.Bar(x=x, y=p.total_spent_ttc_mad, name="Revenue", marker_color=BLUE),
                       go.Scatter(x=x, y=p["cumulative_%"], name="Cumulative %", yaxis="y2", line_color=YELLOW)])
        f.update_layout(yaxis2=dict(overlaying="y", side="right", range=[0, 105]), xaxis_showticklabels=False)
        st.plotly_chart(f, width="stretch"); st.subheader("Top 10 customers"); table(p.head(10))
    elif page == PAGES[3]:
        st.caption(f"Saved in {DB} on the machine running the app, shared by all its users. Cloud hosting may erase it on redeploy.")
        saved = pd.DataFrame(watch("SELECT * FROM w"), columns=["key", "reason", "follow_up", "note"])
        # Shows watchlist customers within the active filters
        m = d.merge(saved, on="key")[["key", "customer_name", "segment", "total_spent_ttc_mad", "status", "level", "account_manager", "reason", "follow_up", "note"]]
        if m.empty: st.info("No watched customer in this selection. Add one from the Customer 360 page."); return
        e = st.data_editor(m, hide_index=True, disabled=list(m.columns[:-2]), column_config={"follow_up": st.column_config.SelectboxColumn(options=STATUSES, required=True)})
        if st.button("Save changes"):
            for r in e.itertuples(): watch("UPDATE w SET status=?, note=? WHERE id=?", (r.follow_up, r.note, r.key))
            st.success("Saved.")
    else:
        import analytics
        kind = st.selectbox("Report type", list(PRESETS))
        picked = st.multiselect("Sections (add others to combine reports)", SECTIONS, PRESETS[kind], key="s_" + kind)
        short = st.radio("Version", ["Concise", "Detailed"], horizontal=True) == "Concise"
        status = st.multiselect("Customer status", sorted(d.status.unique()))
        if status: d = d[d.status.isin(status)]
        extra_f = []
        for col in ["segment", "city", "sector"]:
            sel = st.multiselect(col.title(), sorted(d[col].unique()), key="r_" + col)
            if sel: d = d[d[col].isin(sel)]; extra_f.append(f"{col}: {', '.join(sel)}")
        scope = st.selectbox("Reporting scope", ["All customers", "High-value only", "Not active only"])
        if scope == "High-value only": d = d[d.high_value]
        if scope == "Not active only": d = d[d.status != "Active"]
        n = st.slider("Rows per table", 5, 100, 10 if short else 40)
        charts = st.checkbox("Charts", True); tables = st.checkbox("Detailed tables", True); advice = st.checkbox("Recommendations", True)
        note = f"{len(d)} customers. Filters: {'; '.join(chosen + status + extra_f + [scope]) or 'none'}. At risk after {warn} days, inactive after {limit}. Tables limited to {n} rows."
        st.info(f"{kind}: {', '.join(picked)}. {note}")
        if picked and not d.empty and st.button("Generate report"):
            st.download_button("Download PDF", pdf(kind + " Report", note, picked, d, analytics.quality(raw), n, charts, tables, advice), "report.pdf", "application/pdf")
