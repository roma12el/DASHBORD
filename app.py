import io
import numpy as np, pandas as pd, streamlit as st

NEED = ["customer_name", "segment", "city", "total_orders", "total_spent_ttc_mad", "days_since_last_order"]
NUM = ["total_orders", "total_spent_ttc_mad", "days_since_last_order", "units_bought", "units_returned", "avg_order_value_mad"]
DATES = ["registration_date", "first_order", "last_order"]
CATS = ["segment", "city", "sector", "favorite_category", "preferred_channel", "account_manager"]

@st.cache_data
def load(data, name):
    f = io.BytesIO(data)
    return pd.read_excel(f) if name.lower().endswith(".xlsx") else pd.read_csv(f, sep=None, engine="python", encoding="utf-8-sig")

def quality(raw):
    rows = []
    def add(check, col, n, why):
        if n: rows.append([check, col, int(n), why])
    for c in raw:
        add("Missing values", c, raw[c].isna().sum(), "Shown as blank or Unknown")
    add("Duplicate rows", "all", raw.duplicated().sum(), "May double count")
    if "customer_id" in raw: add("Duplicate IDs", "customer_id", raw["customer_id"].duplicated().sum(), "Check the customer master")
    for c in [c for c in NUM if c in raw]:
        v = pd.to_numeric(raw[c], errors="coerce")
        add("Not a number", c, (v.isna() & raw[c].notna()).sum(), "Excluded from sums")
        add("Negative value", c, (v < 0).sum(), "Kept; verify at source")
    for c in [c for c in DATES if c in raw]:
        add("Invalid date", c, (pd.to_datetime(raw[c], errors="coerce").isna() & raw[c].notna()).sum(), "Ignored in date rules")
    for c in [c for c in CATS if c in raw]:
        v = raw[c].dropna().astype(str)
        add("Inconsistent spelling", c, v.nunique() - v.str.strip().str.lower().nunique(), "Variants of the same label")
    if {"units_bought", "units_returned"} <= set(raw):
        add("Returned > bought", "units_returned", (pd.to_numeric(raw.units_returned, errors="coerce") > pd.to_numeric(raw.units_bought, errors="coerce")).sum(), "Impossible; verify")
    return pd.DataFrame(rows, columns=["Check", "Column", "Count", "Meaning"])

def prepare(raw):
    d = raw.copy()
    for c in NUM:
        d[c] = pd.to_numeric(d[c], errors="coerce") if c in d else np.nan
    for c in DATES:
        d[c] = pd.to_datetime(d[c], errors="coerce") if c in d else pd.NaT
    for c in CATS + [c for c in d if c.startswith("used_")]:
        d[c] = d[c].fillna("Unknown").astype(str).str.strip() if c in d else "Unknown"
    d[["total_orders", "total_spent_ttc_mad"]] = d[["total_orders", "total_spent_ttc_mad"]].fillna(0)
    return d

def analyse(d, warn, limit):
    d = d.copy()
    spend, days, orders = d.total_spent_ttc_mad, d.days_since_last_order, d.total_orders
    never = orders <= 0
    score = lambda s: np.ceil(s.rank(pct=True) * 5).fillna(1).clip(1, 5).astype(int)
    d["R"], d["F"], d["M"] = score(-days), score(orders), score(spend)
    R, F, M = d.R, d.F, d.M
    new = d.first_order >= d.last_order.max() - pd.Timedelta(days=365)
    d["rfm_segment"] = np.select(
        [never, (R >= 4) & (F >= 4) & (M >= 4), new & (R >= 3), (F >= 4) & (R >= 3), (R <= 2) & ((F >= 3) | (M >= 3)), R <= 2, (R >= 3) & F.between(2, 3)],
        ["Others", "Champions", "New Customers", "Loyal Customers", "At Risk", "Hibernating", "Potential Loyalists"], "Others")
    d["retention"] = np.select([never | days.isna(), days <= warn, days <= limit], ["Inactive", "Active", "At risk"], "Inactive")
    high = spend >= spend.quantile(.75)
    d["high_value"] = high
    d["priority"] = (50 * spend.rank(pct=True) + 30 * (days.fillna(limit) / limit).clip(0, 1) + 20 * (d.account_manager != "Yes")).round(1)
    aov_med = d.groupby("segment").avg_order_value_mad.transform("median")
    def offers(r):
        o = []
        no = lambda s: r.get("used_" + s) == "No"
        if no("installation") and r.favorite_category in ("Bedroom", "Office", "Dining", "Living room", "Storage"):
            o.append(f"Installation: buys mostly {r.favorite_category}, service not used")
        if no("interior_design") and r.segment in ("Hotel / Guesthouse", "Cafe / Restaurant", "Company office") and r.total_spent_ttc_mad >= spend.median():
            o.append("Interior design: fit-out segment, above-median spend")
        if no("measuring") and r.get("used_interior_design") == "Yes":
            o.append("Measuring: complements interior design already used")
        return "; ".join(o)
    d["cross_sell"] = d.apply(offers, axis=1)
    d["upsell"] = np.where((spend >= spend.median()) & (d.avg_order_value_mad < aov_med), "Above-median spend but order value below segment median", "")
    d["next_action"] = np.select(
        [never, high & (d.retention != "Active"), d.retention == "Inactive", d.account_manager != "Yes", d.cross_sell != "", d.upsell != ""],
        ["First-order welcome call", "Urgent account review call", "Reactivation offer", "Assign commercial follow-up", "Propose service", "Propose larger bundles"], "Maintain relationship")
    return d

def group(d, col):
    g = d.groupby(col).agg(Customers=("customer_name", "size"), Orders=("total_orders", "sum"), Revenue=("total_spent_ttc_mad", "sum"),
                           Average_spend=("total_spent_ttc_mad", "mean"), Units=("units_bought", "sum"), Returned=("units_returned", "sum"))
    g["Revenue_%"] = 100 * g.Revenue / max(g.Revenue.sum(), 1)
    g["Return_%"] = 100 * g.Returned / g.Units.replace(0, np.nan)
    return g.sort_values("Revenue", ascending=False).round(2).reset_index()

def insights(d, limit):
    total = max(d.total_spent_ttc_mad.sum(), 1)
    out = []
    def add(f, e, i, a): out.append({"Finding": f, "Evidence": e, "Implication": i, "Action": a})
    s = group(d, "segment").iloc[0]
    add(f"{s.segment} leads revenue", f"{s['Revenue_%']:.1f}% of spend, {s.Customers} customers", "Results depend strongly on this segment", "Protect its largest accounts first")
    top = d.total_spent_ttc_mad.nlargest(max(1, int(np.ceil(len(d) * .1)))).sum() / total
    add("Customer concentration", f"Top 10% of customers hold {top:.1%} of spend", "High" if top > .4 else "Moderate or low dependence on a few accounts", "Review the top accounts each quarter")
    r = d[d.high_value & (d.retention != "Active")]
    if len(r): add("High-value customers are cooling", f"{len(r)} customers, {r.total_spent_ttc_mad.sum():,.0f} MAD past spend", "Past revenue could be lost", "Call them in priority order")
    for c in [c for c in d if c.startswith("used_")]:
        g = d.groupby("segment")[c].apply(lambda s: 100 * (s == "Yes").mean())
        add(f"Low {c[5:].replace('_', ' ')} use in {g.idxmin()}", f"{g.min():.0f}% adoption, best segment {g.max():.0f}%", "Possible service gap", "Test the offer on a few active accounts")
        if len(out) >= 5: break
    g = group(d, "city")
    if len(g) > 1:
        x = g.sort_values("Average_spend").iloc[0]
        add(f"{x.city} has the lowest average spend", f"{x.Average_spend:,.0f} MAD vs {d.total_spent_ttc_mad.mean():,.0f} overall", "Possible development area", "Check customer needs before investing")
    hr = d[(d.units_returned / d.units_bought.replace(0, np.nan)) > .02]
    if len(hr): add("Some customers return more than 2% of units", f"{len(hr)} customers", "Possible quality or delivery issue", "Ask for return reasons")
    return pd.DataFrame(out)
