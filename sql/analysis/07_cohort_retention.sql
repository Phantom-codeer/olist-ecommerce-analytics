-- Business question: Do customers come back after their first purchase?
-- Cohort = the month of a customer's FIRST ever valid order (full history, so a
-- 2016 customer is not mistaken for a new 2017 customer).
WITH activity AS (
    SELECT DISTINCT
        customer_unique_id,
        customer_first_month AS cohort_month,
        date_diff('month', customer_first_month, purchase_month) AS months_since_first
    FROM core.orders_in_scope
    WHERE customer_first_month >= DATE '{analysis_start}'
),
cohort_size AS (
    SELECT cohort_month, count(*) AS cohort_customers
    FROM activity
    WHERE months_since_first = 0
    GROUP BY cohort_month
)
SELECT
    a.cohort_month,
    c.cohort_customers,
    a.months_since_first,
    count(*)                                                  AS active_customers,
    round(count(*) * 100.0 / c.cohort_customers, 2)           AS retention_pct
FROM activity a
JOIN cohort_size c USING (cohort_month)
GROUP BY a.cohort_month, c.cohort_customers, a.months_since_first
ORDER BY a.cohort_month, a.months_since_first;
