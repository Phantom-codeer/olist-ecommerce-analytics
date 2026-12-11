-- Business question: How concentrated is revenue among sellers, and does seller quality differ?
-- Concepts: NTILE(10) deciles, PERCENT_RANK-style concentration, HAVING.
WITH seller_stats AS (
    SELECT
        i.seller_id,
        any_value(i.seller_state)          AS seller_state,
        count(DISTINCT i.order_key)        AS orders,
        sum(i.item_value)                  AS gmv
    FROM core.items_in_scope i
    GROUP BY i.seller_id
),
seller_quality AS (
    SELECT
        i.seller_id,
        avg(o.review_score)                                                     AS avg_review,
        avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) FILTER (WHERE o.is_delivered) AS late_rate
    FROM (SELECT DISTINCT seller_id, order_key FROM core.items_in_scope) i
    JOIN core.orders_in_scope o USING (order_key)
    GROUP BY i.seller_id
),
ranked AS (
    SELECT s.*, q.avg_review, q.late_rate, ntile(10) OVER (ORDER BY s.gmv DESC) AS gmv_decile
    FROM seller_stats s JOIN seller_quality q USING (seller_id)
)
SELECT
    gmv_decile,
    count(*)                                               AS sellers,
    round(sum(gmv), 2)                                     AS gmv_brl,
    round(sum(gmv) * 100.0 / sum(sum(gmv)) OVER (), 1)     AS gmv_share_pct,
    round(sum(sum(gmv)) OVER (ORDER BY gmv_decile) * 100.0 / sum(sum(gmv)) OVER (), 1) AS cumulative_share_pct,
    round(median(orders), 0)                               AS median_orders_per_seller,
    round(avg(avg_review), 2)                              AS avg_review_score,
    round(avg(late_rate) * 100, 1)                         AS avg_late_delivery_pct
FROM ranked
GROUP BY gmv_decile
ORDER BY gmv_decile;
