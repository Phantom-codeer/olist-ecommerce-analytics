-- Business question: Who are our best customers, who is slipping away, and what should marketing do?
-- RFM = Recency (days since last order), Frequency (number of orders), Monetary (total spend).
--
-- Why the rules are adapted: 97% of Olist customers order only once, so splitting
-- Frequency into 5 equal groups (NTILE) is meaningless. Frequency becomes
-- "one-time vs repeat", and Recency + Monetary use quintiles (NTILE(5)).
WITH customer_stats AS (
    SELECT
        customer_unique_id,
        max(purchase_date)  AS last_purchase,
        count(*)            AS frequency,
        sum(order_value)    AS monetary
    FROM core.orders_in_scope
    GROUP BY customer_unique_id
),
scored AS (
    SELECT
        *,
        date_diff('day', last_purchase, (SELECT max(purchase_date) + 1 FROM core.orders_in_scope)) AS recency_days,
        ntile(5) OVER (ORDER BY last_purchase ASC,  customer_unique_id) AS r_score,  -- 5 = most recent
        ntile(5) OVER (ORDER BY monetary ASC,       customer_unique_id) AS m_score   -- 5 = top spenders
    FROM customer_stats
),
segmented AS (
    SELECT
        *,
        CASE
            WHEN frequency >= 2 AND r_score >= 4 THEN 'Champions'
            WHEN frequency >= 2                  THEN 'Loyal (going quiet)'
            WHEN m_score = 5 AND r_score >= 3    THEN 'High-value newcomers'
            WHEN m_score >= 4 AND r_score <= 2   THEN 'At risk (big spenders)'
            WHEN r_score >= 4                    THEN 'Recent one-timers'
            WHEN r_score = 3                     THEN 'Needs attention'
            ELSE                                      'Hibernating'
        END AS segment
    FROM scored
)
SELECT
    segment,
    count(*)                                                    AS customers,
    round(count(*) * 100.0 / sum(count(*)) OVER (), 1)          AS customer_share_pct,
    round(sum(monetary), 2)                                     AS gmv_brl,
    round(sum(monetary) * 100.0 / sum(sum(monetary)) OVER (), 1) AS gmv_share_pct,
    round(avg(recency_days), 0)                                 AS avg_recency_days,
    round(avg(frequency), 2)                                    AS avg_orders,
    round(avg(monetary), 2)                                     AS avg_spend_brl
FROM segmented
GROUP BY segment
ORDER BY gmv_brl DESC;
