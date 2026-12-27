"""
Zippto Night Owl Analysis - Data Visualizations
-----------------------------------------------
Generates all 9 required business charts plus 2 executive deep-dive charts
from actual calculated results stored in `outputs/analysis_summary.json`.

All charts are saved at 300 DPI in `outputs/charts/`.

Usage:
    python3 src/visualizations.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
import seaborn as sns


# ---------------------------------------------------------------------------
# Paths & Visual Theme
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SUMMARY_JSON = PROJECT_ROOT / "outputs" / "analysis_summary.json"
CHARTS_DIR = PROJECT_ROOT / "outputs" / "charts"

NAVY = "#1B365D"
TEAL = "#0D9488"
BLUE = "#2563EB"
CORAL = "#DC2626"
AMBER = "#D97706"
SLATE = "#64748B"
LIGHT_BG = "#F8FAFC"
GRID = "#E2E8F0"

sns.set_theme(style="whitegrid", context="notebook")
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "grid.color": GRID,
    "grid.linestyle": "--",
    "grid.alpha": 0.8,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def load_summary() -> dict:
    with open(SUMMARY_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def format_inr_crore(val: float) -> str:
    return f"₹{val/1e7:.2f} Cr"


def add_header(fig, title: str, subtitle: str) -> None:
    fig.text(0.06, 0.945, title, fontsize=14.5, fontweight="bold", color=NAVY)
    fig.text(0.06, 0.902, subtitle, fontsize=9.8, color=SLATE)


def save_fig(fig, filename: str) -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS_DIR / filename, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Chart 1: Night vs Day Order Distribution
# ---------------------------------------------------------------------------
def chart_01_night_vs_day_orders(data: dict) -> None:
    df = pd.DataFrame(data["q3_counts"]).sort_values("period_type")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 5.0), gridspec_kw={"width_ratios": [1.2, 1]})
    fig.subplots_adjust(top=0.82, wspace=0.28)

    colors = [BLUE, NAVY]
    bars = ax1.bar(df["period_type"], df["delivered_orders"], color=colors, width=0.55, edgecolor="none")
    ax1.set_title("Delivered Order Count", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    ax1.set_ylabel("Delivered Orders (Since Launch)", fontsize=10, color="#334155")
    ax1.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax1.set_ylim(0, df["delivered_orders"].max() * 1.18)
    for bar, (_, row) in zip(bars, df.iterrows()):
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + df["delivered_orders"].max() * 0.025,
            f"{int(row['delivered_orders']):,}\n({row['order_share_pct']:.2f}%)",
            ha="center", va="bottom", fontsize=10, fontweight="bold", color=NAVY,
        )
    sns.despine(ax=ax1)

    wedges, texts, autotexts = ax2.pie(
        df["delivered_orders"],
        labels=df["period_type"],
        colors=colors,
        autopct="%1.2f%%",
        startangle=90,
        wedgeprops={"width": 0.45, "edgecolor": "white", "linewidth": 2},
        textprops={"fontsize": 10.5, "fontweight": "bold", "color": NAVY},
        pctdistance=0.77,
    )
    for at in autotexts:
        at.set_color("white")
        at.set_fontsize(9.5)
    total = int(df["delivered_orders"].sum())
    ax2.text(0, 0, f"Total\n{total:,}", ha="center", va="center", fontsize=10.5, fontweight="bold", color=NAVY)
    ax2.set_title("Share of Delivered Orders", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)

    add_header(
        fig,
        "1. Night vs Day Order Distribution (Since Launch)",
        "Night Owl (00:00–04:00 IST) captures 16.89% of all delivered orders in just 4 hours/day (Weeks 9–16, n = 173,726)",
    )
    save_fig(fig, "01_night_vs_day_orders.png")


# ---------------------------------------------------------------------------
# Chart 2: Net GMV by City
# ---------------------------------------------------------------------------
def chart_02_net_gmv_by_city(data: dict) -> None:
    df = pd.DataFrame(data["q2_city"]).sort_values("net_gmv_inr", ascending=True)
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    fig.subplots_adjust(top=0.82, left=0.16, right=0.92)

    colors = [SLATE, SLATE, TEAL, NAVY]
    bars = ax.barh(df["city"], df["net_gmv_inr"] / 1e7, color=colors, height=0.58)
    ax.set_xlabel("Net GMV (₹ Crores, GMV minus Refunds)", fontsize=10.5, color="#334155")
    ax.set_xlim(0, (df["net_gmv_inr"].max() / 1e7) * 1.28)
    ax.xaxis.set_major_formatter(mtick.FormatStrFormatter("₹%.1f Cr"))

    for bar, (_, row) in zip(bars, df.iterrows()):
        ax.text(
            bar.get_width() + 0.06,
            bar.get_y() + bar.get_height() / 2,
            f"₹{row['net_gmv_inr']/1e7:.2f} Cr  ({row['net_gmv_share_pct']:.1f}% | {int(row['delivered_orders']):,} orders)",
            va="center", fontsize=9.5, fontweight="bold", color=NAVY,
        )
    sns.despine(ax=ax)

    total_cr = df["net_gmv_inr"].sum() / 1e7
    add_header(
        fig,
        "2. Net GMV by City Since Launch (Ranked Highest to Lowest)",
        f"Total post-launch net GMV = ₹{total_cr:.2f} Cr; Bengaluru & Mumbai drive 64.4% of revenue",
    )
    save_fig(fig, "02_net_gmv_by_city.png")


# ---------------------------------------------------------------------------
# Chart 3: Night vs Day AOV
# ---------------------------------------------------------------------------
def chart_03_aov_night_vs_day(data: dict) -> None:
    df = pd.DataFrame(data["q4_aov"]).sort_values("period_type")
    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    fig.subplots_adjust(top=0.81)

    x = np.arange(len(df))
    w = 0.34
    b1 = ax.bar(x - w / 2, df["avg_order_value_gmv_inr"], width=w, color=NAVY, label="Mean AOV (GMV)")
    b2 = ax.bar(x + w / 2, df["median_order_value_gmv_inr"], width=w, color=TEAL, label="Median Order Value")

    ax.set_xticks(x)
    ax.set_xticklabels(df["period_type"], fontsize=11, fontweight="bold")
    ax.set_ylabel("Order Value (₹ INR)", fontsize=10.5, color="#334155")
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("₹{x:,.0f}"))
    ax.set_ylim(0, df["avg_order_value_gmv_inr"].max() * 1.24)
    ax.legend(frameon=True, loc="upper right", fontsize=9.5)

    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.text(
                bar.get_x() + bar.get_width() / 2, h + 10,
                f"₹{h:,.2f}", ha="center", va="bottom", fontsize=9.5, fontweight="bold", color="#1E293B",
            )
    sns.despine(ax=ax)

    aov_n = df.loc[df["period_type"] == "Night", "avg_order_value_gmv_inr"].iloc[0]
    aov_d = df.loc[df["period_type"] == "Day", "avg_order_value_gmv_inr"].iloc[0]
    add_header(
        fig,
        "3. Night vs Day Average Order Value (GMV, Since Launch)",
        f"Night baskets are ₹{aov_d - aov_n:.2f} (-{(1 - aov_n/aov_d)*100:.1f}%) smaller than daytime baskets",
    )
    save_fig(fig, "03_aov_night_vs_day.png")


# ---------------------------------------------------------------------------
# Chart 4: On-Time Delivery %
# ---------------------------------------------------------------------------
def chart_04_ontime_delivery(data: dict) -> None:
    df = pd.DataFrame(data["q5_ontime"]).sort_values("period_type")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 5.0), gridspec_kw={"width_ratios": [1.1, 1]})
    fig.subplots_adjust(top=0.81, wspace=0.30)

    colors = [BLUE, TEAL]
    bars = ax1.bar(df["period_type"], df["on_time_pct"], color=colors, width=0.52)
    ax1.set_ylim(0, 102)
    ax1.set_ylabel("On-Time Delivery (%)", fontsize=10.5, color="#334155")
    ax1.yaxis.set_major_formatter(mtick.PercentFormatter())
    ax1.set_title("On-Time SLA Attainment (%)", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    for bar, (_, row) in zip(bars, df.iterrows()):
        ax1.text(
            bar.get_x() + bar.get_width() / 2, bar.get_height() + 2.0,
            f"{row['on_time_pct']:.2f}%", ha="center", va="bottom", fontsize=11, fontweight="bold", color=NAVY,
        )
    sns.despine(ax=ax1)

    x = np.arange(len(df))
    w = 0.34
    b1 = ax2.bar(x - w / 2, df["avg_promised_mins"], width=w, color=SLATE, label="Promised SLA (min)")
    b2 = ax2.bar(x + w / 2, df["avg_delivered_mins"], width=w, color=AMBER, label="Avg Delivered (min)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(df["period_type"], fontsize=10.5, fontweight="bold")
    ax2.set_ylabel("Minutes", fontsize=10.5, color="#334155")
    ax2.set_ylim(0, 19)
    ax2.set_title("SLA Context: Promised vs Actual Time", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    ax2.legend(frameon=True, loc="upper left", fontsize=9)
    for bset in (b1, b2):
        for bar in bset:
            h = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, h + 0.35, f"{h:.1f}m", ha="center", fontsize=9, fontweight="bold", color="#1E293B")
    sns.despine(ax=ax2)

    add_header(
        fig,
        "4. Night vs Day On-Time Delivery Percentage (Since Launch)",
        "Night SLA attainment is +13.7 pp higher (80.3% vs 66.6%), helped by a wider 15-min promised window vs 10 min by day",
    )
    save_fig(fig, "04_ontime_delivery.png")


# ---------------------------------------------------------------------------
# Chart 5: Contribution Margin Comparison (Unit Economics Waterfall/Breakdown)
# ---------------------------------------------------------------------------
def chart_05_contribution_margin_comparison(data: dict) -> None:
    df = pd.DataFrame(data["q6_cm"]).sort_values("period_type")
    day = df[df["period_type"] == "Day"].iloc[0]
    night = df[df["period_type"] == "Night"].iloc[0]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 5.2), gridspec_kw={"width_ratios": [1, 1.35]})
    fig.subplots_adjust(top=0.80, wspace=0.30)

    # Left: Headline CM per order
    vals = [day["contribution_margin_per_order_inr"], night["contribution_margin_per_order_inr"]]
    lbls = ["Day", "Night"]
    clrs = [TEAL, CORAL]
    bars = ax1.bar(lbls, vals, color=clrs, width=0.5)
    ax1.axhline(0, color="#334155", linewidth=1.0)
    ax1.set_ylim(-42, 122)
    ax1.set_ylabel("Contribution Margin per Order (₹ INR)", fontsize=10, color="#334155")
    ax1.yaxis.set_major_formatter(mtick.StrMethodFormatter("₹{x:,.0f}"))
    ax1.set_title("Net Contribution Margin / Order", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    for bar, v in zip(bars, vals):
        offset = 3.5 if v >= 0 else -4.0
        va = "bottom" if v >= 0 else "top"
        sign = "+" if v >= 0 else "-"
        ax1.text(bar.get_x() + bar.get_width() / 2, v + offset, f"{sign}₹{abs(v):.2f}", ha="center", va=va, fontsize=11, fontweight="bold", color=NAVY)
    sns.despine(ax=ax1)

    # Right: Component breakdown side by side
    metrics = ["Net Revenue", "Rider Cost", "Packaging", "Night Store Cost"]
    day_vals = [day["net_revenue_per_order_inr"], day["rider_cost_per_order_inr"], day["packaging_cost_per_order_inr"], day["night_store_cost_per_order_inr"]]
    night_vals = [night["net_revenue_per_order_inr"], night["rider_cost_per_order_inr"], night["packaging_cost_per_order_inr"], night["night_store_cost_per_order_inr"]]
    x = np.arange(len(metrics))
    w = 0.36
    b1 = ax2.bar(x - w / 2, day_vals, width=w, color=BLUE, label="Day")
    b2 = ax2.bar(x + w / 2, night_vals, width=w, color=NAVY, label="Night")
    ax2.set_xticks(x)
    ax2.set_xticklabels(metrics, fontsize=9.5, fontweight="bold")
    ax2.set_ylabel("₹ per Order", fontsize=10, color="#334155")
    ax2.yaxis.set_major_formatter(mtick.StrMethodFormatter("₹{x:,.0f}"))
    ax2.set_ylim(0, max(day_vals + night_vals) * 1.2)
    ax2.set_title("Revenue & Cost Stack per Order", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    ax2.legend(frameon=True, loc="upper right", fontsize=9.5)
    for bset in (b1, b2):
        for bar in bset:
            h = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, h + 2.2, f"₹{h:.1f}", ha="center", fontsize=8.3, fontweight="bold", color="#1E293B")
    sns.despine(ax=ax2)

    add_header(
        fig,
        "5. Contribution Margin Comparison: Night vs Day (Since Launch)",
        "Night loses ₹21.52/order vs +₹97.17/order by day due to lower net revenue, ₹58 rider cost, and ₹70.23 fixed store cost/order",
    )
    save_fig(fig, "05_contribution_margin_comparison.png")


# ---------------------------------------------------------------------------
# Chart 6: Contribution Margin per Night Order by City
# ---------------------------------------------------------------------------
def chart_06_cm_by_city(data: dict) -> None:
    df = pd.DataFrame(data["q7_city_cm"]).sort_values("cm_per_night_order_inr", ascending=True)
    fig, ax = plt.subplots(figsize=(9.8, 5.2))
    fig.subplots_adjust(top=0.81, left=0.16, right=0.92)

    colors = [CORAL if v < -20 else AMBER for v in df["cm_per_night_order_inr"]]
    bars = ax.barh(df["city"], df["cm_per_night_order_inr"], color=colors, height=0.55)
    ax.axvline(0, color="#1E293B", linewidth=1.1)
    ax.set_xlim(-78, 12)
    ax.set_xlabel("Contribution Margin per Night Order (₹ INR)", fontsize=10.5, color="#334155")
    ax.xaxis.set_major_formatter(mtick.StrMethodFormatter("₹{x:,.0f}"))

    for bar, (_, row) in zip(bars, df.iterrows()):
        v = row["cm_per_night_order_inr"]
        ax.text(
            v - 1.3, bar.get_y() + bar.get_height() / 2,
            f"-₹{abs(v):.2f}", ha="right", va="center", fontsize=10.2, fontweight="bold", color="white" if v < -12 else CORAL,
        )
        ax.text(
            1.2, bar.get_y() + bar.get_height() / 2,
            f"{row['avg_orders_per_store_night']:.1f} orders/store-night  |  Store cost: ₹{row['store_cost_per_order_inr']:.0f}/ord  |  Total: -₹{abs(row['total_cm_inr'])/1e5:.2f}L",
            ha="left", va="center", fontsize=8.3, color="#334155",
        )
    # Expand xlim right so annotations fit cleanly inside
    ax.set_xlim(-68, 48)
    ax.set_xticks([-60, -40, -20, 0])
    sns.despine(ax=ax)

    add_header(
        fig,
        "6. Night Contribution Margin per Order by City (Since Launch)",
        "Hyderabad (-₹52.14) and Gurugram (-₹50.65) suffer severe losses from low order density (~23 orders/store-night vs 45 in Bengaluru)",
    )
    save_fig(fig, "06_cm_by_city.png")


# ---------------------------------------------------------------------------
# Chart 7: Night Repeat Customer Rate & Order Frequency Distribution
# ---------------------------------------------------------------------------
def chart_07_night_repeat_rate(data: dict) -> None:
    dist = pd.DataFrame(data["order_dist"])
    rep_exp = pd.DataFrame(data["repeat_by_exp"]).sort_values("experiment_group")
    rep_rate = data["q8_repeat_rate"]
    tot_cust = data["q8_total_night_cust"]
    rep_cust = data["q8_repeat_cust"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 5.0), gridspec_kw={"width_ratios": [1.35, 1]})
    fig.subplots_adjust(top=0.80, wspace=0.28)

    bar_colors = [SLATE if l == "1" else TEAL for l in dist["label"]]
    bars = ax1.bar(dist["label"], dist["customers"], color=bar_colors, width=0.68)
    ax1.set_xlabel("Night Orders Placed per Customer (Since Launch)", fontsize=10, color="#334155")
    ax1.set_ylabel("Number of Customers", fontsize=10, color="#334155")
    ax1.set_title("Customer Order-Frequency Distribution", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    ax1.set_ylim(0, dist["customers"].max() * 1.18)
    for bar in bars:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, h + 30, f"{int(h):,}", ha="center", fontsize=8.2, fontweight="bold", color="#1E293B")
    # Legend patch
    from matplotlib.patches import Patch
    ax1.legend(handles=[Patch(color=SLATE, label="One-time (1 order)"), Patch(color=TEAL, label="Repeat (2+ orders)")], frameon=True, fontsize=9)
    sns.despine(ax=ax1)

    labels = ["Overall\nNight Users", "Control\n(₹25 Fee)", "Free Delivery\n(₹0 Fee)"]
    rates = [
        rep_rate,
        rep_exp.loc[rep_exp["experiment_group"] == "control", "repeat_rate_pct"].iloc[0],
        rep_exp.loc[rep_exp["experiment_group"] == "free_delivery", "repeat_rate_pct"].iloc[0],
    ]
    b2 = ax2.bar(labels, rates, color=[NAVY, BLUE, TEAL], width=0.55)
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Repeat Rate (% with 2+ Night Orders)", fontsize=10, color="#334155")
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter())
    ax2.set_title("Repeat Rate Comparison", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    for bar, r in zip(b2, rates):
        ax2.text(bar.get_x() + bar.get_width() / 2, r + 2.0, f"{r:.2f}%", ha="center", fontsize=10.5, fontweight="bold", color=NAVY)
    sns.despine(ax=ax2)

    add_header(
        fig,
        "7. Night Repeat Customer Rate (Since Launch)",
        f"{rep_cust:,} of {tot_cust:,} night customers ({rep_rate:.2f}%) placed 2+ night orders — strong late-night habit formation",
    )
    save_fig(fig, "07_night_repeat_rate.png")


# ---------------------------------------------------------------------------
# Chart 8: Night vs Day Refund Rate
# ---------------------------------------------------------------------------
def chart_08_refund_rate(data: dict) -> None:
    df = pd.DataFrame(data["q9_refund"]).sort_values("period_type")
    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    fig.subplots_adjust(top=0.80)

    x = np.arange(len(df))
    w = 0.34
    b1 = ax.bar(x - w / 2, df["refund_rate_gmv_pct"], width=w, color=CORAL, label="Refund Rate (% of GMV)")
    b2 = ax.bar(x + w / 2, df["refunded_order_count_pct"], width=w, color=AMBER, label="Refunded Orders (% of Orders)")

    ax.set_xticks(x)
    ax.set_xticklabels(df["period_type"], fontsize=11, fontweight="bold")
    ax.set_ylabel("Percentage (%)", fontsize=10.5, color="#334155")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter())
    ax.set_ylim(0, max(df["refunded_order_count_pct"].max(), df["refund_rate_gmv_pct"].max()) * 1.28)
    ax.legend(frameon=True, loc="upper left", fontsize=9.5)

    for bset in (b1, b2):
        for bar in bset:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.12, f"{h:.2f}%", ha="center", fontsize=10, fontweight="bold", color="#1E293B")
    sns.despine(ax=ax)

    rr_n = df.loc[df["period_type"] == "Night", "refund_rate_gmv_pct"].iloc[0]
    rr_d = df.loc[df["period_type"] == "Day", "refund_rate_gmv_pct"].iloc[0]
    add_header(
        fig,
        "8. Night vs Day Refund Rate (Since Launch)",
        f"Night GMV refund rate is {rr_n:.2f}% vs {rr_d:.2f}% by day (~1.5× higher) after linking refunds via parent_order_id",
    )
    save_fig(fig, "08_refund_rate.png")


# ---------------------------------------------------------------------------
# Chart 9: Free-Delivery Experiment Comparison
# ---------------------------------------------------------------------------
def chart_09_experiment_comparison(data: dict) -> None:
    df = pd.DataFrame(data["q12_exp"]).sort_values("experiment_group")
    es = data["exp_stats"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.8, 5.1), gridspec_kw={"width_ratios": [1.15, 1]})
    fig.subplots_adjust(top=0.80, wspace=0.30)

    labels = ["Control\n(₹25 Fee, n=20,902)", "Free Delivery\n(₹0 Fee, n=21,098)"]
    rates = [es["ctrl_rate"], es["free_rate"]]
    bars = ax1.bar(labels, rates, color=[BLUE, TEAL], width=0.52)
    ax1.set_ylim(0, 1.03)
    ax1.set_ylabel("Night Orders per Assigned User", fontsize=10.5, color="#334155")
    ax1.set_title("Primary Metric: Orders / Assigned User", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    for bar, r in zip(bars, rates):
        ax1.text(bar.get_x() + bar.get_width() / 2, r + 0.02, f"{r:.4f}", ha="center", fontsize=11, fontweight="bold", color=NAVY)
    # Annotate lift arrow cleanly between the bars without touching labels
    ax1.annotate(
        f"+{es['lift_pct']:.2f}% Lift\n(p = {es['welch_p_value']:.2e})",
        xy=(0.74, es["free_rate"] - 0.03), xytext=(0.45, 0.89),
        ha="center", fontsize=9.5, fontweight="bold", color=TEAL,
        bbox={"boxstyle": "round,pad=0.35", "fc": "#ECFDF5", "ec": TEAL, "lw": 1.2},
        arrowprops={"arrowstyle": "->", "color": TEAL, "lw": 1.3},
    )
    sns.despine(ax=ax1)

    # Right: Adoption vs Frequency decomposition (killer insight!)
    ctrl_row = df[df["experiment_group"] == "control"].iloc[0]
    free_row = df[df["experiment_group"] == "free_delivery"].iloc[0]
    metrics = ["Any Night Order\n(Adoption %)", "Orders per Active\nNight User"]
    ctrl_m = [ctrl_row["night_adoption_pct"], ctrl_row["total_night_orders"] / ctrl_row["active_night_users"]]
    free_m = [free_row["night_adoption_pct"], free_row["total_night_orders"] / free_row["active_night_users"]]

    ax2_twin = ax2.twinx()
    b1 = ax2.bar([-0.18, ], [ctrl_m[0]], width=0.32, color=BLUE, label="Control")
    b2 = ax2.bar([0.18, ], [free_m[0]], width=0.32, color=TEAL, label="Free Delivery")
    b3 = ax2_twin.bar([1.0 - 0.18], [ctrl_m[1]], width=0.32, color=BLUE)
    b4 = ax2_twin.bar([1.0 + 0.18], [free_m[1]], width=0.32, color=TEAL)

    ax2.set_xticks([0, 1])
    ax2.set_xticklabels(metrics, fontsize=9.5, fontweight="bold")
    ax2.set_ylabel("Adoption Rate (%)", fontsize=9.5, color="#334155")
    ax2_twin.set_ylabel("Orders / Active User", fontsize=9.5, color="#334155")
    ax2.set_ylim(0, 32)
    ax2_twin.set_ylim(0, 4.9)
    ax2.text(-0.18, ctrl_m[0] + 0.6, f"{ctrl_m[0]:.2f}%", ha="center", fontsize=8.8, fontweight="bold", color=NAVY)
    ax2.text(0.18, free_m[0] + 0.6, f"{free_m[0]:.2f}%", ha="center", fontsize=8.8, fontweight="bold", color=NAVY)
    ax2_twin.text(0.82, ctrl_m[1] + 0.08, f"{ctrl_m[1]:.2f}", ha="center", fontsize=8.8, fontweight="bold", color=NAVY)
    ax2_twin.text(1.18, free_m[1] + 0.08, f"{free_m[1]:.2f}", ha="center", fontsize=8.8, fontweight="bold", color=NAVY)
    ax2.text(0, 24.8, f"n.s. (p = {es['adoption_p_value']:.2f})", ha="center", fontsize=8.5, color=SLATE, style="italic")
    ax2_twin.text(1, 3.88, "+13.0% freq", ha="center", fontsize=8.6, fontweight="bold", color=TEAL)
    ax2.set_title("Where Did the Lift Come From?", fontsize=11.5, fontweight="bold", color=NAVY, pad=10)
    ax2.legend(loc="upper center", ncol=2, frameon=True, fontsize=8.8, bbox_to_anchor=(0.5, 0.99))
    ax2_twin.grid(False)
    sns.despine(ax=ax2, right=False)

    add_header(
        fig,
        "9. Free-Delivery A/B Experiment Comparison (Since Launch)",
        "Waiving the ₹25 fee drives +14.85% more night orders/user (p < 1e-9), almost entirely from higher repeat frequency — not new adoption",
    )
    save_fig(fig, "09_experiment_comparison.png")


# ---------------------------------------------------------------------------
# Bonus Chart 10: City × Experiment CM/Order (Strategic Decision Chart!)
# ---------------------------------------------------------------------------
def chart_10_city_experiment_cm(data: dict) -> None:
    df = pd.DataFrame(data["city_exp_cm"])
    city_order = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    ctrl = df[df["experiment_group"] == "control"].set_index("city").loc[city_order]
    free = df[df["experiment_group"] == "free_delivery"].set_index("city").loc[city_order]

    fig, ax = plt.subplots(figsize=(10.2, 5.2))
    fig.subplots_adjust(top=0.80)

    x = np.arange(len(city_order))
    w = 0.35
    b1 = ax.bar(x - w / 2, ctrl["cm_per_order"], width=w, color=TEAL, label="Control (₹25 Delivery Fee)")
    b2 = ax.bar(x + w / 2, free["cm_per_order"], width=w, color=CORAL, label="Free Delivery (₹0 Fee)")
    ax.axhline(0, color="#1E293B", linewidth=1.1)
    ax.set_xticks(x)
    ax.set_xticklabels(city_order, fontsize=11, fontweight="bold")
    ax.set_ylabel("Contribution Margin per Night Order (₹ INR)", fontsize=10.5, color="#334155")
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("₹{x:,.0f}"))
    ax.set_ylim(-78, 25)
    ax.legend(frameon=True, loc="lower left", fontsize=9.5)

    for bset in (b1, b2):
        for bar in bset:
            h = bar.get_height()
            offset = 2.0 if h >= 0 else -2.2
            va = "bottom" if h >= 0 else "top"
            sign = "+" if h >= 0 else "-"
            ax.text(bar.get_x() + bar.get_width() / 2, h + offset, f"{sign}₹{abs(h):.1f}", ha="center", va=va, fontsize=9.3, fontweight="bold", color="#1E293B")
    sns.despine(ax=ax)

    add_header(
        fig,
        "10. Strategic View: Night CM per Order by City × Delivery Fee Group",
        "With the ₹25 fee intact, Bengaluru (+₹10.58) and Mumbai (+₹4.31) are ALREADY profitable — waiving fees flips both negative!",
    )
    save_fig(fig, "10_city_experiment_cm.png")


# ---------------------------------------------------------------------------
# Bonus Chart 11: Weekly Order Trend (All 16 Weeks)
# ---------------------------------------------------------------------------
def chart_11_weekly_trend(data: dict) -> None:
    df = pd.DataFrame(data["weekly"])
    piv = df.pivot(index="week_num", columns="period_type", values="orders").fillna(0).sort_index()

    fig, ax = plt.subplots(figsize=(10.5, 5.0))
    fig.subplots_adjust(top=0.80)

    ax.plot(piv.index, piv["Day"], marker="o", linewidth=2.3, color=BLUE, label="Day Orders (04:00–23:59 IST)")
    ax.plot(piv.index, piv["Night"], marker="s", linewidth=2.3, color=TEAL, label="Night Orders (00:00–04:00 IST)")
    ax.axvline(8.5, color=CORAL, linestyle="--", linewidth=1.4, label="Night Owl Launch (Week 9: 28 Sep 2026)")

    ax.set_xticks(range(1, 17))
    ax.set_xticklabels([f"W{i}" for i in range(1, 17)], fontsize=9.5)
    ax.set_ylabel("Weekly Delivered Orders", fontsize=10.5, color="#334155")
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax.set_ylim(0, piv["Day"].max() * 1.18)
    ax.legend(frameon=True, loc="center left", bbox_to_anchor=(0.01, 0.56), fontsize=9.2)

    # Annotate launch week & latest week night orders
    w9_n = piv.loc[9, "Night"]
    w16_n = piv.loc[16, "Night"]
    ax.annotate(f"W9: {int(w9_n):,}", (9, w9_n), textcoords="offset points", xytext=(0, 10), ha="center", fontsize=8.8, fontweight="bold", color=TEAL)
    ax.annotate(f"W16: {int(w16_n):,}\n(-{(1-w16_n/w9_n)*100:.1f}%)", (16, w16_n), textcoords="offset points", xytext=(-6, 12), ha="center", fontsize=8.5, fontweight="bold", color=CORAL)
    sns.despine(ax=ax)

    add_header(
        fig,
        "11. 16-Week Delivered Order Trend (Pre-Launch vs Post-Launch)",
        "Day orders stayed flat (~18k/week) after launch — confirming Night Owl demand is largely incremental, though W9→W16 eased -10.3%",
    )
    save_fig(fig, "11_weekly_order_trend.png")


def main() -> None:
    data = load_summary()
    chart_01_night_vs_day_orders(data)
    chart_02_net_gmv_by_city(data)
    chart_03_aov_night_vs_day(data)
    chart_04_ontime_delivery(data)
    chart_05_contribution_margin_comparison(data)
    chart_06_cm_by_city(data)
    chart_07_night_repeat_rate(data)
    chart_08_refund_rate(data)
    chart_09_experiment_comparison(data)
    chart_10_city_experiment_cm(data)
    chart_11_weekly_trend(data)

    charts = sorted(CHARTS_DIR.glob("*.png"))
    print(f"Generated {len(charts)} charts in {CHARTS_DIR}:")
    for c in charts:
        print(f"  - {c.name} ({c.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
