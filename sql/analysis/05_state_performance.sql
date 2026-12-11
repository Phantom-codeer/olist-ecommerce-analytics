-- Business question: Where are our customers, and which regions get a worse experience?
WITH by_state AS (
    SELECT
        customer_state AS state,
        count(*)                                     AS orders,
        sum(order_value)                             AS gmv,
        sum(freight_value) / sum(order_value)        AS freight_share,
        avg(delivery_days)                           AS avg_delivery_days,
        avg(CASE WHEN is_late THEN 1.0 ELSE 0 END) FILTER (WHERE is_delivered) AS late_rate,
        avg(review_score)                            AS avg_review
    FROM core.orders_in_scope
    GROUP BY customer_state
)
SELECT
    s.state,
    d.state_name,
    d.region,
    s.orders,
    round(s.gmv, 2)                                  AS gmv_brl,
    round(s.gmv / sum(s.gmv) OVER () * 100, 2)       AS gmv_share_pct,
    round(s.freight_share * 100, 1)                  AS freight_share_pct,
    round(s.avg_delivery_days, 1)                    AS avg_delivery_days,
    round(s.late_rate * 100, 1)                      AS late_delivery_pct,
    round(s.avg_review, 2)                           AS avg_review_score
FROM by_state s
JOIN core.dim_states d USING (state)
ORDER BY s.gmv DESC;
