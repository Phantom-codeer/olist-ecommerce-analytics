-- Business question: Do late deliveries hurt customer satisfaction? By how much?
-- Concepts: CASE bucketing, conditional aggregation, share of total with a window function.
WITH bucketed AS (
    SELECT
        review_score,
        CASE
            WHEN delay_days <= -15 THEN '1. 15+ days early'
            WHEN delay_days <= -8  THEN '2. 8-14 days early'
            WHEN delay_days <= -1  THEN '3. 1-7 days early'
            WHEN delay_days = 0    THEN '4. On the promised day'
            WHEN delay_days <= 3   THEN '5. 1-3 days late'
            WHEN delay_days <= 7   THEN '6. 4-7 days late'
            WHEN delay_days <= 14  THEN '7. 8-14 days late'
            ELSE                        '8. 15+ days late'
        END AS delivery_bucket
    FROM core.orders_in_scope
    WHERE is_delivered AND review_score IS NOT NULL
)
SELECT
    delivery_bucket,
    count(*)                                                       AS orders,
    round(count(*) * 100.0 / sum(count(*)) OVER (), 2)             AS share_of_orders_pct,
    round(avg(review_score), 2)                                    AS avg_review_score,
    round(avg(CASE WHEN review_score <= 2 THEN 1.0 ELSE 0 END) * 100, 1) AS bad_review_pct,
    round(avg(CASE WHEN review_score = 5 THEN 1.0 ELSE 0 END) * 100, 1)  AS five_star_pct
FROM bucketed
GROUP BY delivery_bucket
ORDER BY delivery_bucket;
