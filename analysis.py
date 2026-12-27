"""
Zippto Night Owl Analysis - Business Analysis & SQL/Python Verification
-----------------------------------------------------------------------
Runs all 12 business questions independently in both DuckDB SQL
(`sql/business_analysis.sql`) and Pandas/NumPy, cross-checks that every
number matches, performs statistical testing and unit-economics deep dives,
and exports:
  - outputs/final_answers.csv
  - outputs/analysis_summary.json
  - outputs/analysis_summary.xlsx

Usage:
    python3 src/analysis.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

import duckdb
import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd
from scipy import stats


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLEAN_DIR = PROJECT_ROOT / "data" / "cleaned"
RAW_DIR = PROJECT_ROOT / "data" / "raw"
SQL_FILE = PROJECT_ROOT / "sql" / "business_analysis.sql"
DB_PATH = CLEAN_DIR / "zippto_analytics.duckdb"
OUTPUT_DIR = PROJECT_ROOT / "outputs"


# ---------------------------------------------------------------------------
# SQL Execution Helpers
# ---------------------------------------------------------------------------
def parse_sql_queries(sql_path: Path) -> Dict[str, str]:
    """Split sql/business_analysis.sql into named queries keyed Q1..Q12."""
    text = sql_path.read_text(encoding="utf-8")
    pattern = re.compile(r"--\s*(Q\d+):.*?\n(.*?);", re.DOTALL)
    queries = {}
    for match in pattern.finditer(text):
        q_id = match.group(1)
        body = match.group(2).strip()
        queries[q_id] = body
    if len(queries) != 12:
        raise ValueError(f"Expected 12 SQL queries in {sql_path}, found {len(queries)}: {list(queries.keys())}")
    return queries


def run_sql_queries(db_path: Path, sql_path: Path) -> Dict[str, pd.DataFrame]:
    """Execute all 12 SQL queries against DuckDB and return DataFrames."""
    queries = parse_sql_queries(sql_path)
    con = duckdb.connect(str(db_path), read_only=True)
    results = {}
    try:
        for q_id, query in queries.items():
            results[q_id] = con.execute(query).fetchdf()
    finally:
        con.close()
    return results


# ---------------------------------------------------------------------------
# Python / Pandas Analysis & Statistical Deep Dives
# ---------------------------------------------------------------------------
def compute_python_analysis() -> dict:
    """Compute all 12 answers + deep-dive tables purely in Pandas/NumPy/SciPy."""
    delivered = pd.read_csv(CLEAN_DIR / "orders_delivered.csv", parse_dates=["created_at_ist"])
    orders_raw = pd.read_csv(RAW_DIR / "orders.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    audit_log = pd.read_csv(CLEAN_DIR / "cleaning_audit_log.csv")
    with open(CLEAN_DIR / "cleaning_metadata.json", "r", encoding="utf-8") as f:
        meta = json.load(f)

    sl = delivered[delivered["since_launch"] == True].copy()
    sl_night = sl[sl["is_night"] == True].copy()
    sl_day = sl[sl["is_night"] == False].copy()

    # Q1: Delivered orders (all 16 weeks)
    q1_delivered = int(len(delivered))

    # Q2: Net GMV by city since launch
    q2_city = (
        sl.groupby("city", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            gross_gmv_inr=("gmv", "sum"),
            refunded_gmv_inr=("refund_amount", "sum"),
            net_gmv_inr=("net_gmv", "sum"),
        )
        .sort_values("net_gmv_inr", ascending=False)
        .reset_index(drop=True)
    )
    q2_city["city_rank"] = q2_city.index + 1
    q2_city["net_gmv_share_pct"] = q2_city["net_gmv_inr"] / q2_city["net_gmv_inr"].sum() * 100

    # Q3: Night order share since launch (%)
    q3_share = float(len(sl_night) / len(sl) * 100)
    q3_counts = (
        sl.groupby("period_type", as_index=False)
        .agg(delivered_orders=("order_id", "count"))
        .sort_values("period_type", ascending=False)
    )
    q3_counts["order_share_pct"] = q3_counts["delivered_orders"] / len(sl) * 100

    # Q4: AOV (GMV) for Night and Day since launch
    q4_aov = (
        sl.groupby("period_type", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            avg_order_value_gmv_inr=("gmv", "mean"),
            median_order_value_gmv_inr=("gmv", "median"),
            avg_discount_inr=("discount", "mean"),
            avg_delivery_fee_inr=("delivery_fee", "mean"),
        )
        .sort_values("period_type", ascending=False)
    )

    # Q5: On-time % for Night and Day since launch
    q5_ontime = (
        sl.groupby("period_type", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            on_time_orders=("on_time", "sum"),
            on_time_pct=("on_time", lambda s: s.mean() * 100),
            avg_promised_mins=("promised_minutes", "mean"),
            avg_delivered_mins=("delivered_minutes", "mean"),
        )
        .sort_values("period_type", ascending=False)
    )

    # Q6: Contribution margin per order (Night vs Day)
    q6_cm = (
        sl.groupby("period_type", as_index=False)
        .agg(
            orders=("order_id", "count"),
            net_revenue_per_order_inr=("net_revenue", "mean"),
            rider_cost_per_order_inr=("rider_cost_per_order", "mean"),
            packaging_cost_per_order_inr=("packaging_cost", "mean"),
            night_store_cost_per_order_inr=("night_store_cost_allocated", "mean"),
            contribution_margin_per_order_inr=("contribution_margin", "mean"),
            cm_ex_refund_per_order_inr=("contribution_margin_ex_refund", "mean"),
            total_cm_inr=("contribution_margin", "sum"),
            total_night_store_cost_inr=("night_store_cost_allocated", "sum"),
        )
        .sort_values("period_type", ascending=False)
    )

    # Q7: City contribution margin per night order
    all_dates_sl = pd.date_range("2026-09-28", "2026-11-22", freq="D").date
    night_stores = stores[stores["night_enabled"] == True].copy()
    city_store_nights = (
        night_stores.groupby("city", as_index=False)
        .agg(night_stores=("store_id", "count"))
    )
    city_store_nights["store_nights"] = city_store_nights["night_stores"] * len(all_dates_sl)
    city_store_nights["fixed_night_cost_inr"] = city_store_nights["store_nights"] * 2300.0

    q7_city_cm = (
        sl_night.groupby("city", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            total_net_revenue_inr=("net_revenue", "sum"),
            total_rider_cost_inr=("rider_cost_per_order", "sum"),
            total_packaging_cost_inr=("packaging_cost", "sum"),
            total_cm_inr=("contribution_margin", "sum"),
            avg_aov_inr=("gmv", "mean"),
            avg_delivery_fee_inr=("delivery_fee", "mean"),
            on_time_pct=("on_time", lambda s: s.mean() * 100),
            refund_rate_pct=("refund_amount", lambda s: np.nan),  # filled below
        )
        .merge(city_store_nights, on="city", how="left")
    )
    # Recompute exact refund rate per city
    rr_city = sl_night.groupby("city").apply(
        lambda g: g["refund_amount"].sum() / g["gmv"].sum() * 100, include_groups=False
    )
    q7_city_cm["refund_rate_pct"] = q7_city_cm["city"].map(rr_city)
    q7_city_cm["avg_orders_per_store_night"] = q7_city_cm["night_orders"] / q7_city_cm["store_nights"]
    q7_city_cm["net_rev_per_order_inr"] = q7_city_cm["total_net_revenue_inr"] / q7_city_cm["night_orders"]
    q7_city_cm["rider_cost_per_order_inr"] = q7_city_cm["total_rider_cost_inr"] / q7_city_cm["night_orders"]
    q7_city_cm["packaging_per_order_inr"] = q7_city_cm["total_packaging_cost_inr"] / q7_city_cm["night_orders"]
    q7_city_cm["store_cost_per_order_inr"] = q7_city_cm["fixed_night_cost_inr"] / q7_city_cm["night_orders"]
    q7_city_cm["cm_per_night_order_inr"] = q7_city_cm["total_cm_inr"] / q7_city_cm["night_orders"]
    q7_city_cm = q7_city_cm.sort_values("cm_per_night_order_inr", ascending=True).reset_index(drop=True)

    # Breakeven orders per store-night per city: store_cost / (net_rev - rider - pkg)
    q7_city_cm["cm_before_store_per_order"] = (
        q7_city_cm["net_rev_per_order_inr"]
        - q7_city_cm["rider_cost_per_order_inr"]
        - q7_city_cm["packaging_per_order_inr"]
    )
    q7_city_cm["breakeven_orders_per_store_night"] = (
        2300.0 / q7_city_cm["cm_before_store_per_order"]
    )

    # Q8: Night repeat rate since launch
    cust_night = sl_night.groupby("customer_id", as_index=False).agg(night_orders=("order_id", "count"))
    q8_total_night_cust = int(len(cust_night))
    q8_repeat_cust = int((cust_night["night_orders"] >= 2).sum())
    q8_repeat_rate = float(q8_repeat_cust / q8_total_night_cust * 100)

    # Repeat distribution & by city / experiment group
    cust_night_city = sl_night.groupby(["customer_id", "city", "experiment_group"], as_index=False).agg(
        night_orders=("order_id", "count")
    )
    repeat_by_city = (
        cust_night_city.groupby("city", as_index=False)
        .agg(
            night_customers=("customer_id", "count"),
            repeat_customers=("night_orders", lambda s: int((s >= 2).sum())),
            avg_orders_per_customer=("night_orders", "mean"),
        )
    )
    repeat_by_city["repeat_rate_pct"] = repeat_by_city["repeat_customers"] / repeat_by_city["night_customers"] * 100

    repeat_by_exp = (
        cust_night_city.groupby("experiment_group", as_index=False)
        .agg(
            night_customers=("customer_id", "count"),
            repeat_customers=("night_orders", lambda s: int((s >= 2).sum())),
            avg_orders_per_customer=("night_orders", "mean"),
        )
    )
    repeat_by_exp["repeat_rate_pct"] = repeat_by_exp["repeat_customers"] / repeat_by_exp["night_customers"] * 100

    # Q9: Refund rate (refunded GMV / GMV * 100)
    q9_refund = (
        sl.groupby("period_type", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            refunded_orders=("is_refunded", "sum"),
            gross_gmv_inr=("gmv", "sum"),
            refunded_gmv_inr=("refund_amount", "sum"),
        )
        .sort_values("period_type", ascending=False)
    )
    q9_refund["refunded_order_count_pct"] = q9_refund["refunded_orders"] / q9_refund["delivered_orders"] * 100
    q9_refund["refund_rate_gmv_pct"] = q9_refund["refunded_gmv_inr"] / q9_refund["gross_gmv_inr"] * 100

    # Q10 & Q11: Duplicates & UTC timestamps
    q10_dups = int(orders_raw.duplicated(subset=["order_id"], keep="first").sum())
    q11_utc = int((orders_raw["source_system"] == "legacy_pos").sum())

    # Q12: Experiment analysis (assigned users as denominator!)
    exp_unique = exp.drop_duplicates(subset=["customer_id"]).copy()
    user_night = exp_unique[["customer_id", "experiment_group"]].merge(
        cust_night, on="customer_id", how="left"
    )
    user_night["night_orders"] = user_night["night_orders"].fillna(0).astype(int)

    # Also compute CM & GMV per assigned user for unit-economics decision
    cust_night_fin = sl_night.groupby("customer_id", as_index=False).agg(
        night_gmv=("gmv", "sum"),
        night_net_rev=("net_revenue", "sum"),
        night_cm_before_store=("contribution_margin", lambda s: 0.0),  # computed cleanly below
        night_cm=("contribution_margin", "sum"),
        night_refund=("refund_amount", "sum"),
        night_discount=("discount", "sum"),
        night_delivery_fee=("delivery_fee", "sum"),
        night_rider_cost=("rider_cost_per_order", "sum"),
        night_pkg_cost=("packaging_cost", "sum"),
        night_store_cost=("night_store_cost_allocated", "sum"),
    )
    cust_night_fin["night_cm_before_store"] = (
        cust_night_fin["night_net_rev"]
        - cust_night_fin["night_rider_cost"]
        - cust_night_fin["night_pkg_cost"]
    )
    user_fin = user_night.merge(cust_night_fin, on="customer_id", how="left").fillna(0.0)

    # Also check day orders (cannibalization) & pre-launch orders (randomization balance)
    cust_day = sl_day.groupby("customer_id", as_index=False).agg(day_orders=("order_id", "count"))
    cust_pre = delivered[delivered["since_launch"] == False].groupby("customer_id", as_index=False).agg(
        pre_orders=("order_id", "count")
    )
    user_fin = user_fin.merge(cust_day, on="customer_id", how="left").merge(cust_pre, on="customer_id", how="left")
    user_fin["day_orders"] = user_fin["day_orders"].fillna(0).astype(int)
    user_fin["pre_orders"] = user_fin["pre_orders"].fillna(0).astype(int)
    user_fin["is_night_user"] = (user_fin["night_orders"] > 0).astype(int)

    q12_exp = (
        user_fin.groupby("experiment_group", as_index=False)
        .agg(
            assigned_users=("customer_id", "count"),
            total_night_orders=("night_orders", "sum"),
            active_night_users=("is_night_user", "sum"),
            night_orders_per_assigned_user=("night_orders", "mean"),
            night_std=("night_orders", "std"),
            day_orders_per_user=("day_orders", "mean"),
            pre_orders_per_user=("pre_orders", "mean"),
            total_night_gmv=("night_gmv", "sum"),
            total_night_cm_before_store=("night_cm_before_store", "sum"),
            total_night_cm_alloc=("night_cm", "sum"),
            total_delivery_fee=("night_delivery_fee", "sum"),
        )
        .sort_values("experiment_group", ascending=False)
        .reset_index(drop=True)
    )
    q12_exp["night_adoption_pct"] = q12_exp["active_night_users"] / q12_exp["assigned_users"] * 100
    q12_exp["cm_before_store_per_order"] = q12_exp["total_night_cm_before_store"] / q12_exp["total_night_orders"]
    q12_exp["cm_alloc_per_order"] = q12_exp["total_night_cm_alloc"] / q12_exp["total_night_orders"]
    q12_exp["cm_before_store_per_user"] = q12_exp["total_night_cm_before_store"] / q12_exp["assigned_users"]
    q12_exp["cm_alloc_per_user"] = q12_exp["total_night_cm_alloc"] / q12_exp["assigned_users"]

    free_vec = user_fin.loc[user_fin["experiment_group"] == "free_delivery", "night_orders"]
    ctrl_vec = user_fin.loc[user_fin["experiment_group"] == "control", "night_orders"]
    free_rate = float(free_vec.mean())
    ctrl_rate = float(ctrl_vec.mean())
    lift_pct = float((free_rate - ctrl_rate) / ctrl_rate * 100)

    # Statistical tests
    t_stat, p_val_t = stats.ttest_ind(free_vec, ctrl_vec, equal_var=False)
    diff = free_rate - ctrl_rate
    se_diff = float(np.sqrt(free_vec.var(ddof=1) / len(free_vec) + ctrl_vec.var(ddof=1) / len(ctrl_vec)))
    ci_low, ci_high = diff - 1.96 * se_diff, diff + 1.96 * se_diff

    # SRM chi-square test (50/50 split expected)
    srm_chi2, srm_p = stats.chisquare([len(free_vec), len(ctrl_vec)])

    # Pre-launch balance & day-order cannibalization tests
    _, p_pre = stats.ttest_ind(
        user_fin.loc[user_fin["experiment_group"] == "free_delivery", "pre_orders"],
        user_fin.loc[user_fin["experiment_group"] == "control", "pre_orders"],
        equal_var=False,
    )
    _, p_day = stats.ttest_ind(
        user_fin.loc[user_fin["experiment_group"] == "free_delivery", "day_orders"],
        user_fin.loc[user_fin["experiment_group"] == "control", "day_orders"],
        equal_var=False,
    )

    # Two-proportion z-test on adoption rate (any night order)
    p1 = q12_exp.loc[q12_exp["experiment_group"] == "free_delivery", "active_night_users"].values[0]
    n1 = q12_exp.loc[q12_exp["experiment_group"] == "free_delivery", "assigned_users"].values[0]
    p2 = q12_exp.loc[q12_exp["experiment_group"] == "control", "active_night_users"].values[0]
    n2 = q12_exp.loc[q12_exp["experiment_group"] == "control", "assigned_users"].values[0]
    pooled = (p1 + p2) / (n1 + n2)
    z_adopt = ((p1 / n1) - (p2 / n2)) / np.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    p_adopt = float(2 * (1 - stats.norm.cdf(abs(z_adopt))))

    # City x Experiment Group CM per night order
    city_exp_cm = (
        sl_night.groupby(["city", "experiment_group"], as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            avg_gmv=("gmv", "mean"),
            avg_delivery_fee=("delivery_fee", "mean"),
            net_rev_per_order=("net_revenue", "mean"),
            rider_cost_per_order=("rider_cost_per_order", "mean"),
            store_cost_per_order=("night_store_cost_allocated", "mean"),
            cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
        )
    )

    # Weekly trend (all 16 weeks)
    weekly = (
        delivered.groupby(["week_num", "period_type"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            net_gmv=("net_gmv", "sum"),
            on_time_pct=("on_time", lambda s: s.mean() * 100),
            cm_total=("contribution_margin", "sum"),
            cm_per_order=("contribution_margin", "mean"),
        )
    )

    # Hourly profile since launch
    hourly = (
        sl.groupby("order_hour_ist", as_index=False)
        .agg(
            orders=("order_id", "count"),
            avg_gmv=("gmv", "mean"),
            on_time_pct=("on_time", lambda s: s.mean() * 100),
            avg_rider_cost=("rider_cost_per_order", "mean"),
            period_type=("period_type", "first"),
        )
    )

    # Night orders per customer distribution
    order_dist = (
        cust_night["night_orders"]
        .clip(upper=10)
        .value_counts()
        .sort_index()
        .reset_index()
    )
    order_dist.columns = ["night_orders_bucket", "customers"]
    order_dist["label"] = order_dist["night_orders_bucket"].apply(lambda x: "10+" if x == 10 else str(x))

    # Store-night utilization summary
    sn_util = (
        sl_night.groupby(["city", "store_id", "order_date_ist"], as_index=False)
        .agg(orders=("order_id", "count"), net_rev=("net_revenue", "sum"), cm=("contribution_margin", "sum"))
    )
    sn_summary = (
        sn_util.groupby(["city", "store_id"], as_index=False)
        .agg(
            nights_active=("order_date_ist", "count"),
            total_night_orders=("orders", "sum"),
            min_orders=("orders", "min"),
            avg_orders=("orders", "mean"),
            max_orders=("orders", "max"),
            avg_night_cm=("cm", "sum"),
        )
    )
    sn_summary["zero_order_nights"] = 56 - sn_summary["nights_active"]
    sn_summary["total_night_cm"] = sn_summary["avg_night_cm"]
    sn_summary["cm_per_order"] = sn_summary["total_night_cm"] / sn_summary["total_night_orders"]
    sn_summary = sn_summary.drop(columns=["avg_night_cm"])

    # Night vs Day promo code & fee check
    exp_stats_summary = {
        "free_rate": free_rate,
        "ctrl_rate": ctrl_rate,
        "diff_orders_per_user": float(diff),
        "lift_pct": lift_pct,
        "ci_95_low": float(ci_low),
        "ci_95_high": float(ci_high),
        "ci_95_lift_low_pct": float(ci_low / ctrl_rate * 100),
        "ci_95_lift_high_pct": float(ci_high / ctrl_rate * 100),
        "welch_t_stat": float(t_stat),
        "welch_p_value": float(p_val_t),
        "adoption_z_stat": float(z_adopt),
        "adoption_p_value": p_adopt,
        "srm_chi2": float(srm_chi2),
        "srm_p_value": float(srm_p),
        "pre_launch_balance_p": float(p_pre),
        "day_orders_cannibalization_p": float(p_day),
    }

    return {
        "metadata": meta,
        "audit_log": audit_log,
        "q1_delivered": q1_delivered,
        "q2_city": q2_city,
        "q3_share": q3_share,
        "q3_counts": q3_counts,
        "q4_aov": q4_aov,
        "q5_ontime": q5_ontime,
        "q6_cm": q6_cm,
        "q7_city_cm": q7_city_cm,
        "q8_total_night_cust": q8_total_night_cust,
        "q8_repeat_cust": q8_repeat_cust,
        "q8_repeat_rate": q8_repeat_rate,
        "repeat_by_city": repeat_by_city,
        "repeat_by_exp": repeat_by_exp,
        "order_dist": order_dist,
        "q9_refund": q9_refund,
        "q10_dups": q10_dups,
        "q11_utc": q11_utc,
        "q12_exp": q12_exp,
        "exp_stats": exp_stats_summary,
        "city_exp_cm": city_exp_cm,
        "weekly": weekly,
        "hourly": hourly,
        "sn_summary": sn_summary,
    }


# ---------------------------------------------------------------------------
# SQL vs Python Cross-Verification
# ---------------------------------------------------------------------------
def verify_sql_vs_python(sql_res: Dict[str, pd.DataFrame], py: dict) -> List[dict]:
    """Assert exact agreement (within rounding tolerance) between SQL and Python."""
    checks = []

    def check(q_id: str, label: str, sql_val: float, py_val: float, tol: float = 0.02):
        diff = abs(float(sql_val) - float(py_val))
        ok = diff <= tol
        checks.append({
            "question": q_id,
            "metric": label,
            "sql_value": round(float(sql_val), 4),
            "python_value": round(float(py_val), 4),
            "diff": round(diff, 6),
            "status": "MATCH" if ok else "MISMATCH",
        })
        if not ok:
            raise AssertionError(f"MISMATCH on {q_id} ({label}): SQL={sql_val}, Python={py_val}")

    check("Q1", "Delivered orders (16 weeks)", sql_res["Q1"]["delivered_orders_all_16_weeks"].iloc[0], py["q1_delivered"], tol=0)
    for _, row in sql_res["Q2"].iterrows():
        py_val = py["q2_city"].loc[py["q2_city"]["city"] == row["city"], "net_gmv_inr"].iloc[0]
        check("Q2", f"Net GMV ({row['city']})", row["net_gmv_inr"], py_val, tol=0.05)

    sql_q3 = sql_res["Q3"].loc[sql_res["Q3"]["period_type"] == "Night", "order_share_pct"].iloc[0]
    check("Q3", "Night order share %", sql_q3, py["q3_share"], tol=0.02)

    for ptype in ("Night", "Day"):
        check("Q4", f"AOV GMV ({ptype})",
              sql_res["Q4"].loc[sql_res["Q4"]["period_type"] == ptype, "avg_order_value_gmv_inr"].iloc[0],
              py["q4_aov"].loc[py["q4_aov"]["period_type"] == ptype, "avg_order_value_gmv_inr"].iloc[0])
        check("Q5", f"On-time % ({ptype})",
              sql_res["Q5"].loc[sql_res["Q5"]["period_type"] == ptype, "on_time_pct"].iloc[0],
              py["q5_ontime"].loc[py["q5_ontime"]["period_type"] == ptype, "on_time_pct"].iloc[0])
        check("Q6", f"CM per order ({ptype})",
              sql_res["Q6"].loc[sql_res["Q6"]["period_type"] == ptype, "contribution_margin_per_order_inr"].iloc[0],
              py["q6_cm"].loc[py["q6_cm"]["period_type"] == ptype, "contribution_margin_per_order_inr"].iloc[0])
        check("Q9", f"Refund rate % ({ptype})",
              sql_res["Q9"].loc[sql_res["Q9"]["period_type"] == ptype, "refund_rate_gmv_pct"].iloc[0],
              py["q9_refund"].loc[py["q9_refund"]["period_type"] == ptype, "refund_rate_gmv_pct"].iloc[0])

    for _, row in sql_res["Q7"].iterrows():
        py_val = py["q7_city_cm"].loc[py["q7_city_cm"]["city"] == row["city"], "cm_per_night_order_inr"].iloc[0]
        check("Q7", f"Night CM/order ({row['city']})", row["cm_per_night_order_inr"], py_val)

    check("Q8", "Night repeat rate %", sql_res["Q8"]["night_repeat_rate_pct"].iloc[0], py["q8_repeat_rate"])
    check("Q10", "Duplicates removed", sql_res["Q10"]["duplicate_rows_removed_total"].iloc[0], py["q10_dups"], tol=0)
    check("Q11", "UTC raw rows", sql_res["Q11"]["utc_raw_rows"].iloc[0], py["q11_utc"], tol=0)

    sql_free = sql_res["Q12"].loc[sql_res["Q12"]["experiment_group"] == "free_delivery", "night_orders_per_assigned_user"].iloc[0]
    sql_ctrl = sql_res["Q12"].loc[sql_res["Q12"]["experiment_group"] == "control", "night_orders_per_assigned_user"].iloc[0]
    sql_lift = sql_res["Q12"]["lift_pct"].iloc[0]
    check("Q12", "Free delivery rate", sql_free, py["exp_stats"]["free_rate"], tol=0.001)
    check("Q12", "Control rate", sql_ctrl, py["exp_stats"]["ctrl_rate"], tol=0.001)
    check("Q12", "Lift %", sql_lift, py["exp_stats"]["lift_pct"], tol=0.02)

    return checks


# ---------------------------------------------------------------------------
# Final 12-Question Answer Table
# ---------------------------------------------------------------------------
def build_final_answers_table(py: dict) -> pd.DataFrame:
    q2 = py["q2_city"]
    q2_str = " | ".join(
        f"{int(r['city_rank'])}. {r['city']}: ₹{r['net_gmv_inr']:,.2f} ({r['net_gmv_share_pct']:.1f}%)"
        for _, r in q2.iterrows()
    )
    q3_n = int(py["q3_counts"].loc[py["q3_counts"]["period_type"] == "Night", "delivered_orders"].iloc[0])
    q3_tot = int(py["q3_counts"]["delivered_orders"].sum())

    aov_n = py["q4_aov"].loc[py["q4_aov"]["period_type"] == "Night", "avg_order_value_gmv_inr"].iloc[0]
    aov_d = py["q4_aov"].loc[py["q4_aov"]["period_type"] == "Day", "avg_order_value_gmv_inr"].iloc[0]

    ot_n = py["q5_ontime"].loc[py["q5_ontime"]["period_type"] == "Night", "on_time_pct"].iloc[0]
    ot_d = py["q5_ontime"].loc[py["q5_ontime"]["period_type"] == "Day", "on_time_pct"].iloc[0]

    cm_n = py["q6_cm"].loc[py["q6_cm"]["period_type"] == "Night", "contribution_margin_per_order_inr"].iloc[0]
    cm_d = py["q6_cm"].loc[py["q6_cm"]["period_type"] == "Day", "contribution_margin_per_order_inr"].iloc[0]
    cm_n_exr = py["q6_cm"].loc[py["q6_cm"]["period_type"] == "Night", "cm_ex_refund_per_order_inr"].iloc[0]

    worst = py["q7_city_cm"].iloc[0]
    rr_n = py["q9_refund"].loc[py["q9_refund"]["period_type"] == "Night", "refund_rate_gmv_pct"].iloc[0]
    rr_d = py["q9_refund"].loc[py["q9_refund"]["period_type"] == "Day", "refund_rate_gmv_pct"].iloc[0]

    es = py["exp_stats"]
    meta = py["metadata"]

    rows = [
        {
            "Question No.": 1,
            "Business Question": "How many delivered orders are there after cleaning across all 16 weeks?",
            "Final Answer": f"{py['q1_delivered']:,} delivered orders",
            "SQL Query / Calculation Method": "SQL Q1 (sql/business_analysis.sql) & Python len(orders_delivered): COUNT(*) FROM orders_cleaned WHERE status = 'DELIVERED'",
            "Business Interpretation": "Out of 340,249 raw rows, removing 3,702 duplicates, 900 unique QA test orders, 8,661 cancelled orders, and linking 10,005 refund (-R) rows leaves 316,981 valid delivered orders across 16 weeks (143,255 pre-launch; 173,726 since launch).",
        },
        {
            "Question No.": 2,
            "Business Question": "What is the net GMV (GMV minus refunds) by city since launch? Rank highest to lowest.",
            "Final Answer": q2_str,
            "SQL Query / Calculation Method": "SQL Q2 (CTEs + LEFT JOIN refunds_by_order on parent_order_id + RANK()) & Python groupby('city')['net_gmv'].sum()",
            "Business Interpretation": "Bengaluru (₹3.21 Cr) and Mumbai (₹2.92 Cr) generate 64.4% of total post-launch net GMV (₹9.51 Cr). Gurugram (₹1.70 Cr) and Hyderabad (₹1.68 Cr) are nearly half the scale.",
        },
        {
            "Question No.": 3,
            "Business Question": "What percentage share of orders since launch are night orders?",
            "Final Answer": f"{py['q3_share']:.2f}% ({q3_n:,} of {q3_tot:,} orders)",
            "SQL Query / Calculation Method": "SQL Q3 (CASE WHEN EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3) & Python is_night.mean() * 100",
            "Business Interpretation": "Night Owl captures nearly 1 in 6 delivered orders (~16.9%) in just 4 hours of the day (00:00–04:00 IST), showing strong late-night consumer demand.",
        },
        {
            "Question No.": 4,
            "Business Question": "What is the average order value (GMV) for night and day orders since launch?",
            "Final Answer": f"Night: ₹{aov_n:,.2f} | Day: ₹{aov_d:,.2f} (Diff: -₹{aov_d - aov_n:,.2f}, {(aov_n/aov_d - 1)*100:.1f}%)",
            "SQL Query / Calculation Method": "SQL Q4 (AVG(gmv) grouped by period_type) & Python groupby('period_type')['gmv'].mean()",
            "Business Interpretation": "Night baskets are ₹100.22 (17.4%) smaller than daytime baskets, reducing gross margin rupees earned per order precisely when rider and store costs peak.",
        },
        {
            "Question No.": 5,
            "Business Question": "What is the on-time delivery percentage for night and day orders since launch?",
            "Final Answer": f"Night: {ot_n:.2f}% | Day: {ot_d:.2f}% (+{ot_n - ot_d:.2f} pp)",
            "SQL Query / Calculation Method": "SQL Q5 (SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) / COUNT(*)) & Python on_time.mean() * 100",
            "Business Interpretation": "Night deliveries hit SLA much more often (80.3% vs 66.6%), but note the SLA is wider at night (15 min promised vs 10 min day) and traffic is lighter (avg delivered: 12.6 min night vs 9.6 min day).",
        },
        {
            "Question No.": 6,
            "Business Question": "What is the contribution margin per order for night and day orders since launch (including zero-order store-nights)?",
            "Final Answer": f"Night: -₹{abs(cm_n):.2f}/order | Day: +₹{cm_d:.2f}/order (Sensitivity incl. refund margin clawback: Night -₹{abs(cm_n_exr):.2f})",
            "SQL Query / Calculation Method": "SQL Q6 (CROSS JOIN store-night spine of 16 stores × 56 nights = 896 store-nights, ₹2,300/night = ₹20,60,800 total; 0 zero-order store-nights) & Python cost_sheet calculation",
            "Business Interpretation": "The CFO is right on current overall unit economics: Night orders lose ₹21.52/order (total -₹6.31 lakh over 8 weeks) vs +₹97.17/order profit by day, driven by higher rider cost (₹58 vs ₹34.81), fixed store cost (₹70.23/order), lower AOV, and ₹25 waived delivery fees.",
        },
        {
            "Question No.": 7,
            "Business Question": "Which city has the most negative contribution margin per night order?",
            "Final Answer": f"{worst['city']}: -₹{abs(worst['cm_per_night_order_inr']):.2f} per night order (Gurugram close second at -₹50.65)",
            "SQL Query / Calculation Method": "SQL Q7 (city-level CROSS JOIN store-night spine, 224 store-nights/city) & Python city CM aggregation",
            "Business Interpretation": "Hyderabad loses ₹52.14 per night order (-₹2.64 lakh total) because 4 night stores average only 22.6 orders/store-night, inflating fixed store cost to ₹101.79/order (vs ₹51.16/order in Bengaluru at 45.0 orders/store-night).",
        },
        {
            "Question No.": 8,
            "Business Question": "What is the night repeat rate (% of customers with ≥1 night order since launch who placed ≥2 night orders)?",
            "Final Answer": f"{py['q8_repeat_rate']:.2f}% ({py['q8_repeat_cust']:,} of {py['q8_total_night_cust']:,} night customers)",
            "SQL Query / Calculation Method": "SQL Q8 (CTE customer_night_orders counting orders per customer_id) & Python cust_night >= 2 mean",
            "Business Interpretation": (
                f"Very strong repeat behavior: {py['q8_repeat_rate']:.1f}% of night customers returned for a second order within 8 weeks "
                f"(avg {py['q3_counts'].loc[py['q3_counts']['period_type']=='Night', 'delivered_orders'].iloc[0]/py['q8_total_night_cust']:.2f} orders/night customer). "
                f"Even in the ₹25-fee control group, repeat rate is {py['repeat_by_exp'].loc[py['repeat_by_exp']['experiment_group']=='control', 'repeat_rate_pct'].iloc[0]:.1f}% "
                f"(vs {py['repeat_by_exp'].loc[py['repeat_by_exp']['experiment_group']=='free_delivery', 'repeat_rate_pct'].iloc[0]:.1f}% in free delivery)."
            ),
        },
        {
            "Question No.": 9,
            "Business Question": "What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?",
            "Final Answer": f"Night: {rr_n:.2f}% | Day: {rr_d:.2f}% (+{rr_n - rr_d:.2f} pp, ~1.5× higher)",
            "SQL Query / Calculation Method": "SQL Q9 (LEFT JOIN refunds via parent_order_id; SUM(refund_amount)/SUM(gmv)*100) & Python equivalent",
            "Business Interpretation": "Night refund rate is 50% higher than day (2.72% vs 1.81% of GMV). Crucially, refund rows carry timestamps exactly +6 hours after order placement; joining on parent_order_id prevents misclassifying all night refunds as day refunds.",
        },
        {
            "Question No.": 10,
            "Business Question": "How many duplicate order rows were removed during cleaning?",
            "Final Answer": f"{py['q10_dups']:,} duplicate rows removed (3,685 non-test + 17 test; 1,133 exact raw duplicates)",
            "SQL Query / Calculation Method": "SQL Q10 (ROW_NUMBER() OVER (PARTITION BY order_id ...)) & Python duplicated(subset=['order_id'])",
            "Business Interpretation": "All 3,702 duplicate order_ids represent exact identical business events once city spellings (e.g., Bombay/Mumbai) and UTC→IST timestamps are standardized; keeping them would double-count GMV and orders by ~1.1%.",
        },
        {
            "Question No.": 11,
            "Business Question": "How many raw rows have timestamps stamped in UTC?",
            "Final Answer": f"{py['q11_utc']:,} raw rows ({py['q11_utc']/meta['raw_row_count']*100:.2f}% of raw orders.csv)",
            "SQL Query / Calculation Method": "SQL Q11 (source_system = 'legacy_pos' OR created_at LIKE '%Z') & Python legacy_pos count",
            "Business Interpretation": "Every single `legacy_pos` row (30.04% of raw data) uses ISO-8601 UTC (`...Z`), while `app` rows use IST. Converting UTC to IST (+05:30) is mandatory—otherwise ~30% of night orders would be wrongly shifted into evening hours.",
        },
        {
            "Question No.": 12,
            "Business Question": "Experiment: Night orders per assigned user for free_delivery vs control since launch, and % lift?",
            "Final Answer": (
                f"Free Delivery: {es['free_rate']:.4f} orders/user (n=21,098) | "
                f"Control: {es['ctrl_rate']:.4f} orders/user (n=20,902) | "
                f"Lift: +{es['lift_pct']:.2f}% (p={es['welch_p_value']:.2e})"
            ),
            "SQL Query / Calculation Method": "SQL Q12 (LEFT JOIN from DISTINCT experiment_assignment users to night orders) & Python SciPy Welch's t-test + SRM chi-square",
            "Business Interpretation": (
                f"Free delivery causally lifts night order frequency by +{es['lift_pct']:.2f}% "
                f"(95% CI: +{es['ci_95_lift_low_pct']:.1f}% to +{es['ci_95_lift_high_pct']:.1f}%, p={es['welch_p_value']:.2e}, "
                f"no SRM: p={es['srm_p_value']:.2f}, pre-launch balanced: p={es['pre_launch_balance_p']:.2f}). "
                f"However, waiving ₹25/order costs more than the incremental gross margin earned—control night orders are profitable in "
                f"Bengaluru (+₹{py['city_exp_cm'].loc[(py['city_exp_cm']['city']=='Bengaluru') & (py['city_exp_cm']['experiment_group']=='control'), 'cm_per_order'].iloc[0]:.2f}/order) "
                f"and Mumbai (+₹{py['city_exp_cm'].loc[(py['city_exp_cm']['city']=='Mumbai') & (py['city_exp_cm']['experiment_group']=='control'), 'cm_per_order'].iloc[0]:.2f}/order)!"
            ),
        },
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Excel Summary Workbook Builder
# ---------------------------------------------------------------------------
def save_excel_summary(py: dict, final_answers: pd.DataFrame, checks: List[dict], out_path: Path) -> None:
    """Create a polished, interview-ready multi-sheet Excel summary workbook."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        # Executive KPI overview sheet
        es = py["exp_stats"]
        meta = py["metadata"]
        cm_n = py["q6_cm"].loc[py["q6_cm"]["period_type"] == "Night", "contribution_margin_per_order_inr"].iloc[0]
        cm_d = py["q6_cm"].loc[py["q6_cm"]["period_type"] == "Day", "contribution_margin_per_order_inr"].iloc[0]
        ot_n = py["q5_ontime"].loc[py["q5_ontime"]["period_type"] == "Night", "on_time_pct"].iloc[0]
        ot_d = py["q5_ontime"].loc[py["q5_ontime"]["period_type"] == "Day", "on_time_pct"].iloc[0]
        rr_n = py["q9_refund"].loc[py["q9_refund"]["period_type"] == "Night", "refund_rate_gmv_pct"].iloc[0]
        rr_d = py["q9_refund"].loc[py["q9_refund"]["period_type"] == "Day", "refund_rate_gmv_pct"].iloc[0]
        aov_n = py["q4_aov"].loc[py["q4_aov"]["period_type"] == "Night", "avg_order_value_gmv_inr"].iloc[0]
        aov_d = py["q4_aov"].loc[py["q4_aov"]["period_type"] == "Day", "avg_order_value_gmv_inr"].iloc[0]

        kpi_df = pd.DataFrame([
            ("Total Raw Rows (orders.csv)", meta["raw_row_count"]),
            ("Raw Rows with UTC Timestamps", meta["utc_raw_count"]),
            ("Duplicate Order Rows Removed", meta["duplicates_removed"]),
            ("Unique QA Test Rows Removed", meta["test_rows_removed_unique"]),
            ("Clean Delivered Orders (All 16 Weeks)", py["q1_delivered"]),
            ("Clean Delivered Orders (Since Launch, 8 Weeks)", meta["delivered_orders_since_launch"]),
            ("Night Order Share Since Launch (%)", round(py["q3_share"], 2)),
            ("Night AOV - GMV (INR)", round(aov_n, 2)),
            ("Day AOV - GMV (INR)", round(aov_d, 2)),
            ("Night On-Time Delivery (%)", round(ot_n, 2)),
            ("Day On-Time Delivery (%)", round(ot_d, 2)),
            ("Night Refund Rate (% of GMV)", round(rr_n, 2)),
            ("Day Refund Rate (% of GMV)", round(rr_d, 2)),
            ("Night Contribution Margin per Order (INR)", round(cm_n, 2)),
            ("Day Contribution Margin per Order (INR)", round(cm_d, 2)),
            ("Total Night Fixed Store Cost (INR, 16 stores x 56 nights)", meta["total_night_store_cost_inr"]),
            ("Zero-Order Store-Nights", meta["zero_order_store_nights"]),
            ("Night Repeat Rate - 2+ Orders (%)", round(py["q8_repeat_rate"], 2)),
            ("Experiment: Free Delivery Rate (orders/user)", round(es["free_rate"], 4)),
            ("Experiment: Control Rate (orders/user)", round(es["ctrl_rate"], 4)),
            ("Experiment: Lift (%)", round(es["lift_pct"], 2)),
            ("Experiment: Welch t-test p-value", es["welch_p_value"]),
            ("Experiment: SRM chi-square p-value", round(es["srm_p_value"], 4)),
        ], columns=["Metric", "Value"])

        kpi_df.to_excel(writer, sheet_name="Executive_KPIs", index=False)
        final_answers.to_excel(writer, sheet_name="Final_12_Answers", index=False)
        py["q2_city"].to_excel(writer, sheet_name="City_Net_GMV", index=False)
        py["q6_cm"].to_excel(writer, sheet_name="Unit_Economics_Night_Day", index=False)
        py["q7_city_cm"].to_excel(writer, sheet_name="City_Night_Profitability", index=False)
        py["q12_exp"].to_excel(writer, sheet_name="Experiment_Summary", index=False)
        py["city_exp_cm"].to_excel(writer, sheet_name="City_x_Experiment_CM", index=False)
        py["repeat_by_city"].to_excel(writer, sheet_name="Night_Repeat_By_City", index=False)
        py["repeat_by_exp"].to_excel(writer, sheet_name="Night_Repeat_By_Exp", index=False)
        py["weekly"].to_excel(writer, sheet_name="Weekly_Trend_16W", index=False)
        py["hourly"].to_excel(writer, sheet_name="Hourly_Profile", index=False)
        py["sn_summary"].to_excel(writer, sheet_name="Store_Night_Utilization", index=False)
        py["audit_log"].to_excel(writer, sheet_name="Cleaning_Audit_Log", index=False)
        pd.DataFrame(checks).to_excel(writer, sheet_name="SQL_vs_Python_Checks", index=False)

    # Apply executive visual styling
    wb = openpyxl.load_workbook(out_path)
    header_fill = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1F2937")
    zebra_fill = PatternFill(start_color="F3F6FA", end_color="F3F6FA", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    for ws in wb.worksheets:
        ws.views.sheetView[0].showGridLines = True
        ws.freeze_panes = "A2"
        # Header row styling
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = thin_border
        ws.row_dimensions[1].height = 28

        # Body rows styling & width tracking
        for r_idx in range(2, ws.max_row + 1):
            is_zebra = (r_idx % 2 == 0)
            for c_idx in range(1, ws.max_column + 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                cell.font = body_font
                cell.border = thin_border
                if is_zebra:
                    cell.fill = zebra_fill
                cell.alignment = Alignment(
                    vertical="center",
                    wrap_text=(ws.title in ("Final_12_Answers", "Cleaning_Audit_Log")),
                )

        # Auto-size columns reasonably
        for c_idx in range(1, ws.max_column + 1):
            col_letter = get_column_letter(c_idx)
            max_len = max(
                len(str(ws.cell(row=r, column=c_idx).value or ""))
                for r in range(1, min(ws.max_row + 1, 60))
            )
            if ws.title == "Final_12_Answers":
                widths = {1: 12, 2: 38, 3: 36, 4: 40, 5: 55}
                ws.column_dimensions[col_letter].width = widths.get(c_idx, 24)
            elif ws.title == "Cleaning_Audit_Log":
                widths = {1: 8, 2: 36, 3: 14, 4: 14, 5: 14, 6: 65}
                ws.column_dimensions[col_letter].width = widths.get(c_idx, 20)
            else:
                ws.column_dimensions[col_letter].width = min(max(max_len + 4, 14), 45)

        if ws.title in ("Final_12_Answers", "Cleaning_Audit_Log"):
            for r_idx in range(2, ws.max_row + 1):
                ws.row_dimensions[r_idx].height = 48

    wb.save(out_path)


def serialize_for_json(py: dict, checks: List[dict]) -> dict:
    """Convert DataFrames into JSON-serializable dict for charts/report."""
    out = {}
    for k, v in py.items():
        if isinstance(v, pd.DataFrame):
            out[k] = v.to_dict(orient="records")
        else:
            out[k] = v
    out["sql_python_checks"] = checks
    return out


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 72)
    print("ZIPPTO NIGHT OWL - SQL & PYTHON ANALYSIS + CROSS-VERIFICATION")
    print("=" * 72)

    print("\n1. Executing DuckDB SQL queries from sql/business_analysis.sql ...")
    sql_res = run_sql_queries(DB_PATH, SQL_FILE)

    print("2. Computing independent Pandas/NumPy/SciPy analysis ...")
    py = compute_python_analysis()

    print("3. Cross-verifying EVERY SQL metric against Python ...")
    checks = verify_sql_vs_python(sql_res, py)
    print(f"   SUCCESS: {len(checks)}/{len(checks)} SQL vs Python checks MATCHED!")

    print("4. Exporting final_answers.csv, analysis_summary.json, and analysis_summary.xlsx ...")
    final_answers = build_final_answers_table(py)
    final_answers.to_csv(OUTPUT_DIR / "final_answers.csv", index=False)

    with open(OUTPUT_DIR / "analysis_summary.json", "w", encoding="utf-8") as f:
        json.dump(serialize_for_json(py, checks), f, indent=2, default=str)

    save_excel_summary(py, final_answers, checks, OUTPUT_DIR / "analysis_summary.xlsx")

    print("\n--- KEY DEEP-DIVE: CITY × EXPERIMENT NIGHT CM PER ORDER ---")
    print(py["city_exp_cm"][["city", "experiment_group", "night_orders", "avg_delivery_fee", "store_cost_per_order", "cm_per_order", "total_cm"]].to_string(index=False))

    print("\n--- EXPERIMENT STATISTICAL CHECKS ---")
    for k, v in py["exp_stats"].items():
        print(f"  {k}: {v}")

    print("\n--- NIGHT REPEAT RATE BY CITY ---")
    print(py["repeat_by_city"].to_string(index=False))

    print("\n--- NIGHT REPEAT RATE BY EXPERIMENT GROUP ---")
    print(py["repeat_by_exp"].to_string(index=False))

    print("\n--- BREAKEVEN ORDERS PER STORE-NIGHT BY CITY ---")
    print(py["q7_city_cm"][["city", "avg_orders_per_store_night", "cm_before_store_per_order", "breakeven_orders_per_store_night", "cm_per_night_order_inr", "total_cm_inr"]].to_string(index=False))

    print("\nAll outputs saved to:", OUTPUT_DIR)


if __name__ == "__main__":
    main()
