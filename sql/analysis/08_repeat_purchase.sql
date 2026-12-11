-- Business question: How many customers buy again, and how long do they take?
WITH per_customer AS (
    SELECT
        customer_unique_id,
        count(*)                                    AS orders,
        min(purchase_ts)                            AS first_ts,
        -- second order date: the 2nd smallest purchase timestamp
        list_sort(list(purchase_ts))[2]             AS second_ts
    FROM core.orders_in_scope
    GROUP BY customer_unique_id
)
SELECT
    count(*)                                                        AS customers,
    count(*) FILTER (WHERE orders >= 2)                             AS repeat_customers,
    round(count(*) FILTER (WHERE orders >= 2) * 100.0 / count(*), 2) AS repeat_rate_pct,
    round(median(date_diff('day', first_ts, second_ts)) FILTER (WHERE orders >= 2), 0) AS median_days_to_2nd_order,
    round(count(*) FILTER (WHERE orders >= 2 AND date_diff('day', first_ts, second_ts) = 0) * 100.0
          / count(*) FILTER (WHERE orders >= 2), 1)                 AS same_day_repeat_pct
FROM per_customer;
