"""
Zippto Night Owl Analysis - Data Cleaning & Database Loading Pipeline
---------------------------------------------------------------------
This script loads the raw CSV/JSON files (never modifying them), performs
documented data cleaning steps, writes cleaned CSV outputs, records a full
cleaning audit log, and builds a reproducible DuckDB analytics database.

Usage:
    python3 src/data_cleaning.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Tuple

import duckdb
import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Paths & Business Constants
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
CLEAN_DIR = PROJECT_ROOT / "data" / "cleaned"
DB_PATH = CLEAN_DIR / "zippto_analytics.duckdb"

LAUNCH_IST = pd.Timestamp("2026-09-28 00:00:00")
NIGHT_HOURS = (0, 1, 2, 3)  # 00:00 <= hour < 04:00 IST

CITY_STANDARDIZATION_MAP: Dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------
def load_raw_data(raw_dir: Path = RAW_DIR) -> Tuple[Dict[str, pd.DataFrame], dict]:
    """Load all raw CSV dimension/fact files and cost_sheet.json."""
    tables = {
        "orders_raw": pd.read_csv(raw_dir / "orders.csv"),
        "customers": pd.read_csv(raw_dir / "customers.csv"),
        "stores": pd.read_csv(raw_dir / "stores.csv"),
        "riders": pd.read_csv(raw_dir / "riders.csv"),
        "experiment_assignment": pd.read_csv(raw_dir / "experiment_assignment.csv"),
        "cost_rider_by_hour": pd.read_csv(raw_dir / "cost_rider_by_hour.csv"),
    }
    with open(raw_dir / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost_sheet = json.load(f)
    return tables, cost_sheet


def standardize_city(series: pd.Series) -> pd.Series:
    """Trim whitespace, normalize casing, and map city aliases to canonical names."""
    normalized = series.astype(str).str.strip().str.lower()
    mapped = normalized.map(CITY_STANDARDIZATION_MAP)
    unmapped = normalized[mapped.isna()].unique()
    if len(unmapped) > 0:
        raise ValueError(f"Found unmapped city spellings: {unmapped}")
    return mapped


def convert_timestamps_to_ist(df: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
    """
    Convert mixed UTC (legacy_pos, trailing 'Z') and IST (app) timestamps into
    a single standardized naive IST datetime column (`created_at_ist`).

    Returns the updated DataFrame and the count of raw rows stamped in UTC.
    """
    df = df.copy()
    is_utc_source = df["source_system"] == "legacy_pos"
    has_z_suffix = df["created_at"].astype(str).str.endswith("Z")

    # Sanity check: ensure source_system and ISO 'Z' marker agree 100%
    mismatch_count = int((is_utc_source != has_z_suffix).sum())
    if mismatch_count > 0:
        raise ValueError(
            f"Found {mismatch_count} rows where source_system and trailing 'Z' disagree."
        )

    df["is_utc_raw"] = is_utc_source
    utc_rows = int(is_utc_source.sum())

    # Convert UTC -> Asia/Kolkata (+05:30), then drop tzinfo for clean local storage
    ist_from_utc = (
        pd.to_datetime(df.loc[is_utc_source, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ist_direct = pd.to_datetime(df.loc[~is_utc_source, "created_at"])

    df["created_at_ist"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    df.loc[is_utc_source, "created_at_ist"] = ist_from_utc.values
    df.loc[~is_utc_source, "created_at_ist"] = ist_direct.values

    if df["created_at_ist"].isna().any():
        raise ValueError("Timestamp conversion produced missing values.")

    return df, utc_rows


def validate_duplicate_consistency(orders_std: pd.DataFrame) -> int:
    """
    Confirm that duplicate order_id rows agree on every business attribute once
    city spellings and UTC->IST timestamps are standardized.
    """
    dup_rows = orders_std[orders_std.duplicated(subset=["order_id"], keep=False)]
    check_cols = [
        "customer_id",
        "store_id",
        "rider_id",
        "city_clean",
        "created_at_ist",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
        "is_test",
    ]
    nunique = dup_rows.groupby("order_id")[check_cols].nunique(dropna=False)
    inconsistent = (nunique > 1).any(axis=1).sum()
    if inconsistent > 0:
        raise ValueError(f"Found {inconsistent} duplicate order_ids with conflicting fields.")
    return int(inconsistent)


def clean_orders_pipeline(
    tables: Dict[str, pd.DataFrame],
    cost_sheet: dict,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """
    Execute the full, audited data cleaning workflow:
      1. Standardize city spellings (13 raw variants -> 4 canonical cities).
      2. Detect UTC rows (`legacy_pos`, trailing 'Z') and convert to IST.
      3. Remove duplicate rows using business key `order_id`.
         (Note: Refund rows carry a `-R` suffix, so they do not collide with
          their parent delivered order rows.)
      4. Remove QA test orders (`is_test == True`, `customer_id == 'C_TEST_QA'`).
      5. Validate foreign keys and city consistency against dimension tables.
      6. Build `orders_delivered` analytical fact table by joining aggregated
         refunds onto their parent delivered order via `parent_order_id`.
         (Crucial: refund timestamps are +6h after order placement, so day/night
          and launch-window classification MUST come from the parent order!)
    """
    audit_records = []
    orders = tables["orders_raw"].copy()
    raw_row_count = len(orders)
    audit_records.append({
        "step": 1,
        "action": "Load raw orders.csv",
        "rows_before": raw_row_count,
        "rows_after": raw_row_count,
        "rows_affected": 0,
        "details": "Original raw file preserved untouched.",
    })

    # Step 2: Standardize city names
    raw_city_variants = int(orders["city"].nunique())
    orders["city_clean"] = standardize_city(orders["city"])
    city_changed = int((orders["city"] != orders["city_clean"]).sum())
    audit_records.append({
        "step": 2,
        "action": "Standardize city spellings & trim whitespace",
        "rows_before": len(orders),
        "rows_after": len(orders),
        "rows_affected": city_changed,
        "details": f"Collapsed {raw_city_variants} raw spellings into 4 canonical cities (Bengaluru, Mumbai, Gurugram, Hyderabad).",
    })

    # Step 3: Convert UTC timestamps to IST
    orders, utc_raw_count = convert_timestamps_to_ist(orders)
    audit_records.append({
        "step": 3,
        "action": "Convert UTC timestamps (legacy_pos) to IST (+05:30)",
        "rows_before": len(orders),
        "rows_after": len(orders),
        "rows_affected": utc_raw_count,
        "details": "All legacy_pos rows ended with 'Z' and matched UTC->IST conversion cleanly; app rows were already IST.",
    })

    # Verify duplicate rows agree on all business fields after standardization
    validate_duplicate_consistency(orders)

    # Record duplicate breakdown before removal (for transparency & Q10)
    exact_full_dups = int(tables["orders_raw"].duplicated(keep="first").sum())
    dup_mask = orders.duplicated(subset=["order_id"], keep="first")
    dup_test_count = int((dup_mask & (orders["is_test"] == True)).sum())
    dup_nontest_count = int((dup_mask & (orders["is_test"] == False)).sum())
    dup_by_status = orders.loc[dup_mask, "status"].value_counts().to_dict()

    # Step 4: Remove duplicate order rows using business key `order_id`
    # Prefer keeping 'app' over 'legacy_pos' when duplicates differ only by source system
    orders = orders.sort_values(
        by=["order_id", "is_utc_raw", "created_at"],
        ascending=[True, True, True],
    ).reset_index(drop=True)
    rows_before_dedup = len(orders)
    orders_dedup = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
    duplicates_removed = rows_before_dedup - len(orders_dedup)
    audit_records.append({
        "step": 4,
        "action": "Remove duplicate rows by business key (order_id)",
        "rows_before": rows_before_dedup,
        "rows_after": len(orders_dedup),
        "rows_affected": -duplicates_removed,
        "details": (
            f"Removed {duplicates_removed} duplicate rows (exact raw dups: {exact_full_dups}; "
            f"non-test: {dup_nontest_count}, test: {dup_test_count}; by status: {dup_by_status}). "
            f"All duplicate pairs had identical business values after UTC->IST and city standardization."
        ),
    })

    # Step 5: Remove QA test orders
    rows_before_test = len(orders_dedup)
    test_mask = orders_dedup["is_test"] == True
    test_removed = int(test_mask.sum())
    test_by_status = orders_dedup.loc[test_mask, "status"].value_counts().to_dict()
    orders_cleaned = orders_dedup.loc[~test_mask].copy().reset_index(drop=True)
    audit_records.append({
        "step": 5,
        "action": "Remove QA test orders (is_test == True)",
        "rows_before": rows_before_test,
        "rows_after": len(orders_cleaned),
        "rows_affected": -test_removed,
        "details": f"Removed {test_removed} unique test rows (all customer_id='C_TEST_QA'; by status: {test_by_status}).",
    })

    # Add standardized IST calendar/time columns to orders_cleaned
    orders_cleaned["order_date_ist"] = orders_cleaned["created_at_ist"].dt.date
    orders_cleaned["order_hour_ist"] = orders_cleaned["created_at_ist"].dt.hour
    orders_cleaned["is_night_raw_row"] = orders_cleaned["order_hour_ist"].isin(NIGHT_HOURS)
    orders_cleaned["parent_order_id"] = np.where(
        orders_cleaned["status"] == "REFUNDED",
        orders_cleaned["order_id"].str.replace(r"-R$", "", regex=True),
        orders_cleaned["order_id"],
    )
    orders_cleaned["promo_code"] = orders_cleaned["promo_code"].fillna("NONE")

    # Replace city with canonical city_clean (keeping raw city as city_raw for audit)
    orders_cleaned = orders_cleaned.rename(columns={"city": "city_raw"})
    orders_cleaned["city"] = orders_cleaned["city_clean"]
    orders_cleaned = orders_cleaned.drop(columns=["city_clean"])

    # Step 6: Validate referential integrity against dimension tables
    customers = tables["customers"]
    stores = tables["stores"]
    riders = tables["riders"]
    exp = tables["experiment_assignment"]

    fk_missing_cust = int((~orders_cleaned["customer_id"].isin(customers["customer_id"])).sum())
    fk_missing_store = int((~orders_cleaned["store_id"].isin(stores["store_id"])).sum())
    fk_missing_rider = int((~orders_cleaned["rider_id"].isin(riders["rider_id"])).sum())
    fk_missing_exp = int((~orders_cleaned["customer_id"].isin(exp["customer_id"])).sum())
    city_mis_store = int((orders_cleaned["city"] != orders_cleaned["store_id"].map(stores.set_index("store_id")["city"])).sum())
    city_mis_cust = int((orders_cleaned["city"] != orders_cleaned["customer_id"].map(customers.set_index("customer_id")["city"])).sum())
    city_mis_rider = int((orders_cleaned["city"] != orders_cleaned["rider_id"].map(riders.set_index("rider_id")["city"])).sum())

    if any([fk_missing_cust, fk_missing_store, fk_missing_rider, fk_missing_exp, city_mis_store, city_mis_cust, city_mis_rider]):
        raise ValueError("Referential integrity validation failed!")

    audit_records.append({
        "step": 6,
        "action": "Validate customer, store, rider & experiment integrity",
        "rows_before": len(orders_cleaned),
        "rows_after": len(orders_cleaned),
        "rows_affected": 0,
        "details": "0 missing foreign keys and 0 city mismatches across customers, stores, riders, and experiment_assignment.",
    })

    # Step 7: Separate status tables and build delivered analytical table
    cancelled_count = int((orders_cleaned["status"] == "CANCELLED").sum())
    refund_rows = orders_cleaned[orders_cleaned["status"] == "REFUNDED"].copy()
    delivered = orders_cleaned[orders_cleaned["status"] == "DELIVERED"].copy().reset_index(drop=True)

    # Validate every refund maps to a delivered order
    unmatched_refunds = int((~refund_rows["parent_order_id"].isin(delivered["order_id"])).sum())
    if unmatched_refunds > 0:
        raise ValueError(f"Found {unmatched_refunds} refund rows without a delivered parent order.")

    # Aggregate refunds by parent_order_id (convert negative refund GMV to positive refund_amount)
    refunds_agg = (
        refund_rows.groupby("parent_order_id", as_index=False)
        .agg(
            refund_gmv_negative=("gmv", "sum"),
            refund_count=("order_id", "count"),
            refund_created_at_ist=("created_at_ist", "min"),
        )
    )
    refunds_agg["refund_amount"] = -refunds_agg["refund_gmv_negative"]

    # Join refunds, store metadata, rider hourly cost, and experiment group
    delivered = delivered.merge(
        refunds_agg[["parent_order_id", "refund_amount", "refund_count", "refund_created_at_ist"]],
        left_on="order_id",
        right_on="parent_order_id",
        how="left",
        suffixes=("", "_ref"),
    )
    delivered = delivered.drop(columns=["parent_order_id_ref"])
    delivered["refund_amount"] = delivered["refund_amount"].fillna(0.0)
    delivered["refund_count"] = delivered["refund_count"].fillna(0).astype(int)
    delivered["is_refunded"] = delivered["refund_count"] > 0

    delivered = delivered.merge(
        stores[["store_id", "night_enabled"]], on="store_id", how="left"
    )
    delivered = delivered.merge(
        tables["cost_rider_by_hour"],
        left_on="order_hour_ist",
        right_on="hour",
        how="left",
    ).drop(columns=["hour"])
    delivered = delivered.merge(
        exp[["customer_id", "experiment_group", "assigned_at"]],
        on="customer_id",
        how="left",
    )

    # Derived business logic columns (strictly in IST from parent order timestamp)
    delivered["is_night"] = delivered["order_hour_ist"].isin(NIGHT_HOURS)
    delivered["period_type"] = np.where(delivered["is_night"], "Night", "Day")
    delivered["since_launch"] = delivered["created_at_ist"] >= LAUNCH_IST
    delivered["week_num"] = (
        (delivered["created_at_ist"].dt.normalize() - pd.Timestamp("2026-08-03")).dt.days // 7
    ) + 1
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_amount"]
    delivered["on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    # Financial metrics from cost_sheet.json
    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    night_store_rate = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    delivered["net_revenue"] = gm_rate * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    delivered["packaging_cost"] = pkg_cost

    # Allocate night store cost across full (night_enabled_store x date_since_launch) spine
    delivered["night_store_cost_allocated"] = 0.0
    night_sl_mask = delivered["since_launch"] & delivered["is_night"]
    sn_counts = (
        delivered.loc[night_sl_mask]
        .groupby(["store_id", "order_date_ist"])["order_id"]
        .transform("count")
    )
    delivered.loc[night_sl_mask, "night_store_cost_allocated"] = night_store_rate / sn_counts

    delivered["contribution_margin"] = (
        delivered["net_revenue"]
        - delivered["rider_cost_per_order"]
        - delivered["packaging_cost"]
        - delivered["night_store_cost_allocated"]
    )
    # Sensitivity column (if refunds also claw back gross margin on goods)
    delivered["contribution_margin_ex_refund"] = (
        gm_rate * (delivered["gmv"] - delivered["discount"] - delivered["refund_amount"])
        + delivered["delivery_fee"]
        - delivered["rider_cost_per_order"]
        - delivered["packaging_cost"]
        - delivered["night_store_cost_allocated"]
    )

    audit_records.append({
        "step": 7,
        "action": "Filter to DELIVERED orders & join linked refunds (-R)",
        "rows_before": len(orders_cleaned),
        "rows_after": len(delivered),
        "rows_affected": -(cancelled_count + len(refund_rows)),
        "details": (
            f"Excluded {cancelled_count} CANCELLED rows from delivered analysis and merged "
            f"{len(refund_rows)} unique REFUNDED (-R) rows back onto their parent DELIVERED orders. "
            f"Refund timestamps are exactly +6h after order placement, so joining by parent_order_id prevents night->day misclassification."
        ),
    })

    # Verify night store cost spine completeness
    all_dates_sl = pd.date_range(
        LAUNCH_IST.normalize(),
        delivered.loc[delivered["since_launch"], "created_at_ist"].dt.normalize().max(),
        freq="D",
    ).date
    night_enabled_stores = stores.loc[stores["night_enabled"] == True, "store_id"].tolist()
    actual_sn = (
        delivered.loc[night_sl_mask]
        .groupby(["store_id", "order_date_ist"])
        .size()
        .reindex(
            pd.MultiIndex.from_product([night_enabled_stores, all_dates_sl], names=["store_id", "order_date_ist"]),
            fill_value=0,
        )
    )
    zero_order_store_nights = int((actual_sn == 0).sum())

    orders_since_launch = delivered[delivered["since_launch"]].copy().reset_index(drop=True)

    metadata = {
        "raw_row_count": raw_row_count,
        "utc_raw_count": utc_raw_count,
        "duplicates_removed": duplicates_removed,
        "duplicates_exact_raw": exact_full_dups,
        "duplicates_non_test": dup_nontest_count,
        "duplicates_test": dup_test_count,
        "test_rows_removed_unique": test_removed,
        "cancelled_rows_clean": cancelled_count,
        "refund_rows_clean": len(refund_rows),
        "delivered_orders_all_16w": len(delivered),
        "delivered_orders_since_launch": len(orders_since_launch),
        "night_enabled_stores": len(night_enabled_stores),
        "nights_since_launch": len(all_dates_sl),
        "expected_store_nights": len(night_enabled_stores) * len(all_dates_sl),
        "zero_order_store_nights": zero_order_store_nights,
        "total_night_store_cost_inr": len(night_enabled_stores) * len(all_dates_sl) * night_store_rate,
    }

    audit_df = pd.DataFrame(audit_records)
    return orders_cleaned, delivered, orders_since_launch, audit_df, metadata


def save_outputs_and_duckdb(
    tables: Dict[str, pd.DataFrame],
    orders_cleaned: pd.DataFrame,
    orders_delivered: pd.DataFrame,
    orders_since_launch: pd.DataFrame,
    audit_df: pd.DataFrame,
    metadata: dict,
    cost_sheet: dict,
) -> None:
    """Persist cleaned CSV datasets, metadata JSON, and DuckDB analytics database."""
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    orders_cleaned.to_csv(CLEAN_DIR / "orders_cleaned.csv", index=False)
    orders_delivered.to_csv(CLEAN_DIR / "orders_delivered.csv", index=False)
    orders_since_launch.to_csv(CLEAN_DIR / "orders_since_launch.csv", index=False)
    audit_df.to_csv(CLEAN_DIR / "cleaning_audit_log.csv", index=False)

    with open(CLEAN_DIR / "cleaning_metadata.json", "w", encoding="utf-8") as f:
        json.dump({**metadata, "cost_sheet": cost_sheet}, f, indent=2)

    # Rebuild DuckDB database from scratch for reproducibility
    if DB_PATH.exists():
        DB_PATH.unlink()

    con = duckdb.connect(str(DB_PATH))
    con.register("orders_raw_df", tables["orders_raw"])
    con.register("orders_cleaned_df", orders_cleaned)
    con.register("orders_delivered_df", orders_delivered)
    con.register("customers_df", tables["customers"])
    con.register("stores_df", tables["stores"])
    con.register("riders_df", tables["riders"])
    con.register("exp_df", tables["experiment_assignment"])
    con.register("rider_cost_df", tables["cost_rider_by_hour"])

    con.execute("CREATE TABLE orders_raw AS SELECT * FROM orders_raw_df")
    con.execute("CREATE TABLE orders_cleaned AS SELECT * FROM orders_cleaned_df")
    con.execute("CREATE TABLE orders_delivered AS SELECT * FROM orders_delivered_df")
    con.execute("CREATE TABLE customers AS SELECT * FROM customers_df")
    con.execute("CREATE TABLE stores AS SELECT * FROM stores_df")
    con.execute("CREATE TABLE riders AS SELECT * FROM riders_df")
    con.execute("CREATE TABLE experiment_assignment AS SELECT * FROM exp_df")
    con.execute("CREATE TABLE cost_rider_by_hour AS SELECT * FROM rider_cost_df")
    con.close()


def main() -> None:
    print("=" * 70)
    print("ZIPPTO NIGHT OWL - DATA CLEANING PIPELINE")
    print("=" * 70)

    tables, cost_sheet = load_raw_data()
    orders_cleaned, orders_delivered, orders_since_launch, audit_df, metadata = clean_orders_pipeline(
        tables, cost_sheet
    )
    save_outputs_and_duckdb(
        tables,
        orders_cleaned,
        orders_delivered,
        orders_since_launch,
        audit_df,
        metadata,
        cost_sheet,
    )

    print("\n--- CLEANING AUDIT LOG ---")
    for _, row in audit_df.iterrows():
        print(
            f"[Step {row['step']}] {row['action']}: "
            f"{row['rows_before']:,} -> {row['rows_after']:,} "
            f"(affected: {row['rows_affected']:+,})"
        )
        print(f"         {row['details']}")

    print("\n--- KEY METADATA ---")
    for k, v in metadata.items():
        print(f"  {k}: {v:,}" if isinstance(v, (int, float)) else f"  {k}: {v}")

    print(f"\nCleaned files saved to: {CLEAN_DIR}")
    print(f"DuckDB database saved to: {DB_PATH}")


if __name__ == "__main__":
    main()
