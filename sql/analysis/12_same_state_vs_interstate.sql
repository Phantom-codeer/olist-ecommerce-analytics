-- Business question: Does distance between seller and customer explain slow, late deliveries?
-- An order is "same state" when every item ships from a seller in the customer's state.
WITH order_route AS (
    SELECT
        order_key,
        bool_and(seller_state = customer_state) AS same_state
    FROM core.items_in_scope
    GROUP BY order_key
)
SELECT
    CASE WHEN r.same_state THEN 'Same state' ELSE 'Different state' END   AS route,
    count(*)                                                              AS delivered_orders,
    round(avg(o.delivery_days), 1)                                        AS avg_delivery_days,
    round(avg(CASE WHEN o.is_late THEN 1.0 ELSE 0 END) * 100, 1)          AS late_delivery_pct,
    round(sum(o.freight_value) / sum(o.order_value) * 100, 1)             AS freight_share_pct,
    round(avg(o.review_score), 2)                                         AS avg_review_score
FROM core.orders_in_scope o
JOIN order_route r USING (order_key)
WHERE o.is_delivered
GROUP BY ALL
ORDER BY route DESC;
