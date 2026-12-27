"""Zippto Night Owl dashboard. Reads only the finished results in analysis_summary.xlsx."""
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")
COLORS = {"Night": "#4B3FA7", "Day": "#E0A100", "free_delivery": "#4B3FA7", "control": "#8A8F98"}


@st.cache_data
def load():
    return pd.read_excel(Path(__file__).parent / "analysis_summary.xlsx", sheet_name=None)


x = load()
kpi = x["Executive_KPIs"].set_index("Metric")["Value"]
gmv, night = x["City_Net_GMV"], x["City_Night_Profitability"]
unit = x["Unit_Economics_Night_Day"].set_index("period_type")
exp = x["Experiment_Summary"].set_index("experiment_group")

st.title("🌙 Zippto Night Owl: business impact")
st.caption("Night = 00:00 to 03:59 IST. Day = all other hours. Figures cover the 8 weeks "
           "since launch (28 Sep 2026) unless stated.")

cities = list(gmv["city"])
picked = st.sidebar.multiselect("City", cities, default=cities) or cities
periods = st.sidebar.radio("Time of day", ["Both", "Night", "Day"])
show = ["Night", "Day"] if periods == "Both" else [periods]
all_cities = set(picked) == set(cities)

g = gmv[gmv.city.isin(picked)]
n = night[night.city.isin(picked)]
rep = x["Night_Repeat_By_City"].query("city in @picked")

# Night totals: weighted by orders (or GMV) so several cities combine correctly
n_orders = n.night_orders.sum()
n_gmv = (n.night_orders * n.avg_aov_inr).sum()
n_refund = (n.night_orders * n.avg_aov_inr * n.refund_rate_pct / 100).sum()
d_orders = g.delivered_orders.sum() - n_orders
d_gmv = g.gross_gmv_inr.sum() - n_gmv
d_refund = g.refunded_gmv_inr.sum() - n_refund

stats = {
    "Night": {"orders": n_orders, "aov": n_gmv / n_orders,
              "on_time": (n.night_orders * n.on_time_pct).sum() / n_orders,
              "cm": n.total_cm_inr.sum() / n_orders, "refund": n_refund / n_gmv * 100},
    "Day": {"orders": d_orders, "aov": d_gmv / d_orders,
            # Day on-time and margin were not calculated per city
            "on_time": kpi["Day On-Time Delivery (%)"] if all_cities else None,
            "cm": unit.loc["Day", "contribution_margin_per_order_inr"] if all_cities else None,
            "refund": d_refund / d_gmv * 100},
}
repeat = rep.repeat_customers.sum() / rep.night_customers.sum() * 100
lift = (exp.loc["free_delivery", "night_orders_per_assigned_user"]
        / exp.loc["control", "night_orders_per_assigned_user"] - 1) * 100


def money(v):
    return "Not available" if v is None else f"{'-' if v < 0 else ''}₹{abs(v):,.2f}"


if all_cities and periods == "Both":
    total_label = "Delivered orders (all 16 weeks)"
    total = kpi["Clean Delivered Orders (All 16 Weeks)"]
else:
    total_label = "Delivered orders (since launch)"
    total = sum(stats[p]["orders"] for p in show)

cards = [(total_label, f"{int(total):,}")]
if "Night" in show:
    cards += [("Night order share", f"{n_orders / g.delivered_orders.sum():.2%}"),
              ("Night average order value", money(stats["Night"]["aov"])),
              ("Night margin per order", money(stats["Night"]["cm"])),
              ("Night repeat rate", f"{repeat:.2f}%"),
              ("Free-delivery lift (night)", f"{lift:+.2f}%" if all_cities else "Not available")]
if "Day" in show:
    cards += [("Day average order value", money(stats["Day"]["aov"])),
              ("Day margin per order", money(stats["Day"]["cm"]))]
for i in range(0, len(cards), 4):
    for col, (label, value) in zip(st.columns(4), cards[i:i + 4]):
        col.metric(label, value, border=True)
if not all_cities:
    st.info("Day margin, day on-time % and experiment lift exist only for all cities together.")


def bar(df, xcol, ycol, title, label, fmt, color=None):
    fig = px.bar(df, x=xcol, y=ycol, color=color or xcol, title=title, text_auto=fmt,
                 color_discrete_map=COLORS, labels={ycol: label, xcol: ""})
    fig.update_layout(showlegend=False)
    return fig


def compare(key, title, label, fmt):
    rows = [{"Period": p, "v": stats[p][key]} for p in show if stats[p][key] is not None]
    if rows:
        st.plotly_chart(bar(pd.DataFrame(rows), "Period", "v", title, label, fmt))
    else:
        st.info(f"{title}: not available for a city selection.")


st.header("Sales by city")
st.plotly_chart(bar(g.sort_values("net_gmv_inr", ascending=False), "city", "net_gmv_inr",
                    "Net GMV ranking (sales minus refunds, day and night together)",
                    "Net GMV (₹)", ",.0f"))

st.header("Night compared with day")
left, right = st.columns(2)
with left:
    pie = pd.DataFrame({"Period": show, "Orders": [stats[p]["orders"] for p in show]})
    st.plotly_chart(px.pie(pie, names="Period", values="Orders", hole=0.5, color="Period",
                           color_discrete_map=COLORS, title="Order distribution"))
    compare("on_time", "On-time delivery", "On time (%)", ".2f")
    compare("refund", "Refund rate (% of GMV)", "Refund rate (%)", ".2f")
with right:
    compare("aov", "Average order value", "₹ per order", ".2f")
    compare("cm", "Contribution margin per order", "₹ per order", ".2f")
st.caption("Night deliveries are promised in 15 minutes and day deliveries in 10, "
           "so the on-time figures are not like for like.")

if "Night" in show:
    st.header("Night performance by city")
    left, right = st.columns(2)
    left.plotly_chart(bar(n, "city", "cm_per_night_order_inr", "Night margin per order",
                          "₹ per order", ".2f"))
    right.plotly_chart(bar(rep, "city", "repeat_rate_pct", "Night repeat customer rate",
                           "Customers with 2+ night orders (%)", ".2f"))

    st.header("Free delivery experiment (night orders)")
    ce = x["City_x_Experiment_CM"].query("city in @picked")
    left, right = st.columns(2)
    if all_cities:
        e = exp.reset_index()
        left.plotly_chart(bar(e, "experiment_group", "night_orders_per_assigned_user",
                              "Night orders per assigned user", "Orders per user", ".4f"))
    else:
        e = ce.groupby("experiment_group", as_index=False).night_orders.sum()
        left.plotly_chart(bar(e, "experiment_group", "night_orders",
                              "Night orders by group", "Orders", ",.0f"))
    fig = px.bar(ce, x="city", y="cm_per_order", color="experiment_group", barmode="group",
                 color_discrete_map=COLORS, title="Margin per night order by group",
                 labels={"cm_per_order": "₹ per order", "city": "", "experiment_group": "Group"})
    right.plotly_chart(fig)
    st.caption("Control customers paid the ₹25 delivery fee. Free delivery raised order "
               "frequency, but margin per order is lower in every city.")

st.header("Weekly trend")
st.caption("All cities only: the weekly results were not split by city, "
           "so the city filter does not apply here.")
w = x["Weekly_Trend_16W"].copy()
w["week_start"] = pd.Timestamp("2026-08-03") + pd.to_timedelta((w.week_num - 1) * 7, unit="D")
first, last = w.week_start.min().date(), w.week_start.max().date()
start, end = st.slider("Weeks starting between", first, last, (first, last),
                       step=pd.Timedelta(days=7).to_pytimedelta(), format="DD MMM YYYY")
w = w[w.week_start.dt.date.between(start, end) & w.period_type.isin(show)]
metric = st.selectbox("Measure", ["orders", "net_gmv", "on_time_pct", "cm_per_order"],
                      format_func={"orders": "Delivered orders", "net_gmv": "Net GMV (₹)",
                                   "on_time_pct": "On-time %",
                                   "cm_per_order": "Margin per order (₹)"}.get)
st.plotly_chart(px.line(w, x="week_start", y=metric, color="period_type", markers=True,
                        color_discrete_map=COLORS,
                        labels={"week_start": "Week starting", metric: "", "period_type": ""}))

with st.expander("Final answers to all 12 business questions (all cities)"):
    st.dataframe(x["Final_12_Answers"][["Question No.", "Business Question", "Final Answer",
                                        "Business Interpretation"]], hide_index=True)
