-- Business question: Is the business growing, and how fast?
-- Concepts: GROUP BY month, LAG() for month-over-month growth, moving average with a window frame.
WITH monthly AS (
    SELECT
        purchase_month,
        count(*)                           AS orders,
        sum(order_value)                   AS gmv,
        count(DISTINCT customer_unique_id) AS customers,
        sum(order_value) / count(*)        AS avg_order_value
    FROM core.orders_in_scope
    GROUP BY purchase_month
)
SELECT
    purchase_month,
    orders,
    round(gmv, 2)              AS gmv_brl,
    customers,
    round(avg_order_value, 2)  AS avg_order_value_brl,
    round((gmv / lag(gmv) OVER (ORDER BY purchase_month) - 1) * 100, 1) AS gmv_mom_growth_pct,
    round(avg(gmv) OVER (ORDER BY purchase_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS gmv_3m_moving_avg
FROM monthly
ORDER BY purchase_month;
