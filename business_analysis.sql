-- =============================================================================
-- ZIPPTO NIGHT OWL BUSINESS IMPACT ANALYSIS
-- File: sql/business_analysis.sql
-- Engine: DuckDB SQL (database: data/cleaned/zippto_analytics.duckdb)
--
-- Key Business Definitions (IST = Asia/Kolkata):
--   * Night orders  : 00:00 <= hour(created_at_ist) < 04:00 IST
--   * Day orders    : All other hours (04:00 - 23:59 IST)
--   * Since launch  : created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' (Weeks 9-16)
--   * Main analysis : Cleaned, non-test, deduplicated DELIVERED orders
--   * Refunds       : Linked to parent DELIVERED order via parent_order_id (order_id minus '-R')
--                     because refund timestamps are stamped exactly +6 hours after order placement.
--   * Cost sheet    : Gross margin on goods = 22% of (GMV - discount) + delivery_fee
--                     Packaging cost = INR 7.00 per order
--                     Night store fixed cost = INR 2,300 per night-enabled store per night
-- =============================================================================


-- -----------------------------------------------------------------------------
-- Q1: How many delivered orders are there after cleaning across all 16 weeks?
-- -----------------------------------------------------------------------------
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks,
    MIN(created_at_ist) AS min_order_ist,
    MAX(created_at_ist) AS max_order_ist
FROM orders_cleaned
WHERE status = 'DELIVERED';


-- -----------------------------------------------------------------------------
-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked highest to lowest
-- -----------------------------------------------------------------------------
WITH delivered_sl AS (
    SELECT
        order_id,
        city,
        gmv
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
),
refunds_by_order AS (
    SELECT
        parent_order_id,
        SUM(-gmv) AS refund_amount
    FROM orders_cleaned
    WHERE status = 'REFUNDED'
    GROUP BY parent_order_id
),
city_summary AS (
    SELECT
        d.city,
        COUNT(*) AS delivered_orders,
        ROUND(SUM(d.gmv), 2) AS gross_gmv_inr,
        ROUND(SUM(COALESCE(r.refund_amount, 0)), 2) AS refunded_gmv_inr,
        ROUND(SUM(d.gmv - COALESCE(r.refund_amount, 0)), 2) AS net_gmv_inr
    FROM delivered_sl d
    LEFT JOIN refunds_by_order r
        ON d.order_id = r.parent_order_id
    GROUP BY d.city
)
SELECT
    RANK() OVER (ORDER BY net_gmv_inr DESC) AS city_rank,
    city,
    delivered_orders,
    gross_gmv_inr,
    refunded_gmv_inr,
    net_gmv_inr,
    ROUND(100.0 * net_gmv_inr / SUM(net_gmv_inr) OVER (), 2) AS net_gmv_share_pct
FROM city_summary
ORDER BY city_rank;


-- -----------------------------------------------------------------------------
-- Q3: Percentage share of night orders among all delivered orders since launch
-- -----------------------------------------------------------------------------
WITH classified AS (
    SELECT
        CASE
            WHEN EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3 THEN 'Night'
            ELSE 'Day'
        END AS period_type
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
)
SELECT
    period_type,
    COUNT(*) AS delivered_orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS order_share_pct
FROM classified
GROUP BY period_type
ORDER BY period_type DESC;


-- -----------------------------------------------------------------------------
-- Q4: Average Order Value (GMV) separately for Night and Day since launch
-- -----------------------------------------------------------------------------
WITH classified AS (
    SELECT
        CASE
            WHEN EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3 THEN 'Night'
            ELSE 'Day'
        END AS period_type,
        gmv,
        discount,
        delivery_fee
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
)
SELECT
    period_type,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_gmv_inr,
    ROUND(MEDIAN(gmv), 2) AS median_order_value_gmv_inr,
    ROUND(AVG(discount), 2) AS avg_discount_inr,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee_inr
FROM classified
GROUP BY period_type
ORDER BY period_type DESC;


-- -----------------------------------------------------------------------------
-- Q5: On-time delivery percentage separately for Night and Day since launch
--     Definition: delivered_minutes <= promised_minutes
-- -----------------------------------------------------------------------------
WITH classified AS (
    SELECT
        CASE
            WHEN EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3 THEN 'Night'
            ELSE 'Day'
        END AS period_type,
        promised_minutes,
        delivered_minutes,
        CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END AS is_on_time
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
)
SELECT
    period_type,
    COUNT(*) AS delivered_orders,
    SUM(is_on_time) AS on_time_orders,
    ROUND(100.0 * SUM(is_on_time) / NULLIF(COUNT(*), 0), 2) AS on_time_pct,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_mins,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_mins
FROM classified
GROUP BY period_type
ORDER BY period_type DESC;


-- -----------------------------------------------------------------------------
-- Q6: Contribution margin per order for Night and Day orders since launch
--     Includes ALL night-enabled store-nights (even zero-order nights) via a
--     full CROSS JOIN spine so fixed night store costs are never omitted or
--     double-counted.
--     Formula (per cost_sheet.json):
--       Net Revenue = 0.22 * (GMV - discount) + delivery_fee
--       Variable Costs = rider_cost_per_order + 7.00 (packaging)
--       Night Store Cost = INR 2,300 * (# night-enabled stores) * (# nights)
-- -----------------------------------------------------------------------------
WITH launch_dates AS (
    SELECT CAST(gs AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(gs)
),
night_store_spine AS (
    SELECT
        s.store_id,
        s.city,
        ld.night_date,
        2300.0 AS fixed_night_cost_inr
    FROM stores s
    CROSS JOIN launch_dates ld
    WHERE s.night_enabled = TRUE
),
delivered_sl AS (
    SELECT
        o.order_id,
        o.store_id,
        o.city,
        CAST(o.created_at_ist AS DATE) AS order_date,
        EXTRACT(HOUR FROM o.created_at_ist) AS order_hour,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 0 AND 3 THEN 'Night'
            ELSE 'Day'
        END AS period_type,
        0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue_inr,
        r.rider_cost_per_order AS rider_cost_inr,
        7.0 AS packaging_cost_inr
    FROM orders_cleaned o
    JOIN cost_rider_by_hour r
        ON EXTRACT(HOUR FROM o.created_at_ist) = r.hour
    WHERE o.status = 'DELIVERED'
      AND o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
),
night_orders_per_store_night AS (
    SELECT
        sns.store_id,
        sns.night_date,
        sns.fixed_night_cost_inr,
        COUNT(d.order_id) AS orders_in_store_night
    FROM night_store_spine sns
    LEFT JOIN delivered_sl d
        ON sns.store_id = d.store_id
       AND sns.night_date = d.order_date
       AND d.period_type = 'Night'
    GROUP BY sns.store_id, sns.night_date, sns.fixed_night_cost_inr
),
night_cost_totals AS (
    SELECT
        COUNT(*) AS total_store_nights,
        SUM(CASE WHEN orders_in_store_night = 0 THEN 1 ELSE 0 END) AS zero_order_store_nights,
        SUM(fixed_night_cost_inr) AS total_night_store_cost_inr
    FROM night_orders_per_store_night
),
period_totals AS (
    SELECT
        period_type,
        COUNT(*) AS orders,
        SUM(net_revenue_inr) AS total_net_revenue_inr,
        SUM(rider_cost_inr) AS total_rider_cost_inr,
        SUM(packaging_cost_inr) AS total_packaging_cost_inr
    FROM delivered_sl
    GROUP BY period_type
)
SELECT
    p.period_type,
    p.orders,
    ROUND(p.total_net_revenue_inr / NULLIF(p.orders, 0), 2) AS net_revenue_per_order_inr,
    ROUND(p.total_rider_cost_inr / NULLIF(p.orders, 0), 2) AS rider_cost_per_order_inr,
    ROUND(p.total_packaging_cost_inr / NULLIF(p.orders, 0), 2) AS packaging_cost_per_order_inr,
    ROUND(
        CASE WHEN p.period_type = 'Night' THEN nc.total_night_store_cost_inr ELSE 0.0 END
        / NULLIF(p.orders, 0),
        2
    ) AS night_store_cost_per_order_inr,
    ROUND(
        (
            p.total_net_revenue_inr
            - p.total_rider_cost_inr
            - p.total_packaging_cost_inr
            - CASE WHEN p.period_type = 'Night' THEN nc.total_night_store_cost_inr ELSE 0.0 END
        ) / NULLIF(p.orders, 0),
        2
    ) AS contribution_margin_per_order_inr,
    nc.total_store_nights,
    nc.zero_order_store_nights,
    CASE WHEN p.period_type = 'Night' THEN nc.total_night_store_cost_inr ELSE 0.0 END AS total_night_store_cost_inr
FROM period_totals p
CROSS JOIN night_cost_totals nc
ORDER BY p.period_type DESC;


-- -----------------------------------------------------------------------------
-- Q7: Which city has the most negative contribution margin per night order?
-- -----------------------------------------------------------------------------
WITH launch_dates AS (
    SELECT CAST(gs AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(gs)
),
night_store_spine AS (
    SELECT
        s.store_id,
        s.city,
        ld.night_date,
        2300.0 AS fixed_night_cost_inr
    FROM stores s
    CROSS JOIN launch_dates ld
    WHERE s.night_enabled = TRUE
),
city_fixed_night_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(fixed_night_cost_inr) AS total_night_store_cost_inr
    FROM night_store_spine
    GROUP BY city
),
night_orders AS (
    SELECT
        o.city,
        o.order_id,
        0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue_inr,
        r.rider_cost_per_order AS rider_cost_inr,
        7.0 AS packaging_cost_inr
    FROM orders_cleaned o
    JOIN cost_rider_by_hour r
        ON EXTRACT(HOUR FROM o.created_at_ist) = r.hour
    WHERE o.status = 'DELIVERED'
      AND o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 0 AND 3
),
city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue_inr) AS total_net_revenue_inr,
        SUM(rider_cost_inr) AS total_rider_cost_inr,
        SUM(packaging_cost_inr) AS total_packaging_cost_inr
    FROM night_orders
    GROUP BY city
)
SELECT
    c.city,
    c.night_orders,
    f.store_nights,
    ROUND(c.night_orders * 1.0 / NULLIF(f.store_nights, 0), 2) AS avg_orders_per_store_night,
    ROUND(c.total_net_revenue_inr / NULLIF(c.night_orders, 0), 2) AS net_rev_per_order_inr,
    ROUND(c.total_rider_cost_inr / NULLIF(c.night_orders, 0), 2) AS rider_cost_per_order_inr,
    ROUND(c.total_packaging_cost_inr / NULLIF(c.night_orders, 0), 2) AS packaging_per_order_inr,
    ROUND(f.total_night_store_cost_inr / NULLIF(c.night_orders, 0), 2) AS store_cost_per_order_inr,
    ROUND(
        (
            c.total_net_revenue_inr
            - c.total_rider_cost_inr
            - c.total_packaging_cost_inr
            - f.total_night_store_cost_inr
        ) / NULLIF(c.night_orders, 0),
        2
    ) AS cm_per_night_order_inr,
    ROUND(
        c.total_net_revenue_inr
        - c.total_rider_cost_inr
        - c.total_packaging_cost_inr
        - f.total_night_store_cost_inr,
        2
    ) AS total_night_cm_inr
FROM city_orders c
JOIN city_fixed_night_cost f
    ON c.city = f.city
ORDER BY cm_per_night_order_inr ASC;


-- -----------------------------------------------------------------------------
-- Q8: Night repeat rate since launch
--     Definition: % of customers with >= 1 night order who placed >= 2 night orders
-- -----------------------------------------------------------------------------
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_order_count
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS total_night_customers,
    SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers_2plus,
    SUM(CASE WHEN night_order_count = 1 THEN 1 ELSE 0 END) AS one_time_night_customers,
    ROUND(
        100.0 * SUM(CASE WHEN night_order_count >= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
        2
    ) AS night_repeat_rate_pct,
    ROUND(AVG(night_order_count), 2) AS avg_night_orders_per_night_customer
FROM customer_night_orders;


-- -----------------------------------------------------------------------------
-- Q9: Refund rate (refunded GMV / GMV * 100) for Night and Day since launch
--     Note: Joins refunds to parent delivered order via parent_order_id so the
--           +6h refund timestamp does not misclassify night refunds as day.
-- -----------------------------------------------------------------------------
WITH delivered_sl AS (
    SELECT
        order_id,
        CASE
            WHEN EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3 THEN 'Night'
            ELSE 'Day'
        END AS period_type,
        gmv
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
),
refunds_by_order AS (
    SELECT
        parent_order_id,
        SUM(-gmv) AS refund_amount
    FROM orders_cleaned
    WHERE status = 'REFUNDED'
    GROUP BY parent_order_id
)
SELECT
    d.period_type,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN COALESCE(r.refund_amount, 0) > 0 THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(100.0 * SUM(CASE WHEN COALESCE(r.refund_amount, 0) > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS refunded_order_count_pct,
    ROUND(SUM(d.gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(COALESCE(r.refund_amount, 0)), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(COALESCE(r.refund_amount, 0)) / NULLIF(SUM(d.gmv), 0), 2) AS refund_rate_gmv_pct
FROM delivered_sl d
LEFT JOIN refunds_by_order r
    ON d.order_id = r.parent_order_id
GROUP BY d.period_type
ORDER BY d.period_type DESC;


-- -----------------------------------------------------------------------------
-- Q10: Number of duplicate order rows removed during cleaning
--      Business key: order_id (verified identical business fields after
--      city spelling and UTC->IST standardization).
-- -----------------------------------------------------------------------------
WITH ranked_raw AS (
    SELECT
        order_id,
        status,
        is_test,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END, created_at
        ) AS rn
    FROM orders_raw
)
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN rn = 1 THEN 1 ELSE 0 END) AS unique_order_id_rows,
    SUM(CASE WHEN rn > 1 THEN 1 ELSE 0 END) AS duplicate_rows_removed_total,
    SUM(CASE WHEN rn > 1 AND is_test = FALSE THEN 1 ELSE 0 END) AS duplicate_rows_non_test,
    SUM(CASE WHEN rn > 1 AND is_test = TRUE THEN 1 ELSE 0 END) AS duplicate_rows_test
FROM ranked_raw;


-- -----------------------------------------------------------------------------
-- Q11: Number of raw rows containing UTC timestamps
-- -----------------------------------------------------------------------------
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1 ELSE 0 END) AS utc_raw_rows,
    SUM(CASE WHEN source_system = 'app' AND created_at NOT LIKE '%Z' THEN 1 ELSE 0 END) AS ist_raw_rows,
    ROUND(
        100.0 * SUM(CASE WHEN source_system = 'legacy_pos' OR created_at LIKE '%Z' THEN 1 ELSE 0 END)
        / NULLIF(COUNT(*), 0),
        2
    ) AS utc_share_pct
FROM orders_raw;


-- -----------------------------------------------------------------------------
-- Q12: Free-delivery experiment analysis
--      Night orders per assigned user (control vs free_delivery) and % lift.
--      Uses DISTINCT experiment_assignment users as denominator (including users
--      with 0 night orders).
-- -----------------------------------------------------------------------------
WITH assigned_users AS (
    SELECT DISTINCT
        customer_id,
        experiment_group
    FROM experiment_assignment
),
night_orders_per_user AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_cleaned
    WHERE status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) BETWEEN 0 AND 3
    GROUP BY customer_id
),
group_stats AS (
    SELECT
        u.experiment_group,
        COUNT(u.customer_id) AS assigned_users,
        SUM(COALESCE(n.night_orders, 0)) AS total_night_orders,
        SUM(CASE WHEN COALESCE(n.night_orders, 0) > 0 THEN 1 ELSE 0 END) AS active_night_users,
        SUM(COALESCE(n.night_orders, 0)) * 1.0 / NULLIF(COUNT(u.customer_id), 0) AS night_orders_per_assigned_user
    FROM assigned_users u
    LEFT JOIN night_orders_per_user n
        ON u.customer_id = n.customer_id
    GROUP BY u.experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    active_night_users,
    ROUND(100.0 * active_night_users / NULLIF(assigned_users, 0), 2) AS night_adoption_pct,
    ROUND(night_orders_per_assigned_user, 4) AS night_orders_per_assigned_user,
    ROUND(
        100.0 * (
            MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_assigned_user END) OVER ()
            - MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) OVER ()
        ) / NULLIF(MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_assigned_user END) OVER (), 0),
        2
    ) AS lift_pct
FROM group_stats
ORDER BY experiment_group DESC;
