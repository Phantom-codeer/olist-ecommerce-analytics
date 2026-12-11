-- Business question: How big is the business, and how well does it serve customers?
-- Scope: valid orders, Jan 2017 - Aug 2018 (see core.orders_in_scope).
SELECT
    count(*)                                              AS orders,
    round(sum(order_value), 2)                            AS gmv_brl,
    count(DISTINCT customer_unique_id)                    AS customers,
    round(sum(order_value) / count(*), 2)                 AS avg_order_value_brl,
    round(avg(item_count), 2)                             AS avg_items_per_order,
    round(sum(freight_value) / sum(order_value) * 100, 1) AS freight_share_pct,
    round(avg(review_score), 2)                           AS avg_review_score,
    round(avg(CASE WHEN review_score <= 2 THEN 1.0 ELSE 0 END) * 100, 1) AS bad_review_pct,
    round(median(delivery_days), 1)                       AS median_delivery_days,
    round(avg(CASE WHEN is_late THEN 1.0 ELSE 0 END) FILTER (WHERE is_delivered) * 100, 1) AS late_delivery_pct
FROM core.orders_in_scope;
