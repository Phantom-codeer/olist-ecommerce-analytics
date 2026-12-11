-- Business question: Which product categories drive revenue? Does the 80/20 rule hold?
-- Concepts: CTE, window SUM() for running total, RANK(), join back to orders for quality metrics.
WITH category_sales AS (
    SELECT
        i.category,
        count(DISTINCT i.order_key) AS orders,
        count(*)                    AS items_sold,
        sum(i.item_value)           AS gmv,
        avg(i.price)                AS avg_item_price
    FROM core.items_in_scope i
    GROUP BY i.category
),
category_quality AS (
    -- review and delivery are order-level: count each order once per category
    SELECT
        i.category,
        avg(o.review_score) AS avg_review,
        avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) FILTER (WHERE o.is_delivered) AS late_rate
    FROM (SELECT DISTINCT category, order_key FROM core.items_in_scope) i
    JOIN core.orders_in_scope o USING (order_key)
    GROUP BY i.category
)
SELECT
    rank() OVER (ORDER BY s.gmv DESC)                                        AS gmv_rank,
    s.category,
    s.orders,
    s.items_sold,
    round(s.gmv, 2)                                                          AS gmv_brl,
    round(s.gmv / sum(s.gmv) OVER () * 100, 2)                               AS gmv_share_pct,
    round(sum(s.gmv) OVER (ORDER BY s.gmv DESC) / sum(s.gmv) OVER () * 100, 2) AS cumulative_share_pct,
    round(s.avg_item_price, 2)                                               AS avg_item_price_brl,
    round(q.avg_review, 2)                                                   AS avg_review_score,
    round(q.late_rate * 100, 1)                                              AS late_delivery_pct
FROM category_sales s
JOIN category_quality q USING (category)
ORDER BY gmv_rank;
