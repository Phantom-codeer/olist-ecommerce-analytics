-- Business question: When do customers shop? (Useful for timing campaigns and support staffing.)
SELECT
    isodow(purchase_ts)          AS weekday_number,   -- 1 = Monday
    dayname(purchase_ts)         AS weekday,
    hour(purchase_ts)            AS hour_of_day,
    count(*)                     AS orders,
    round(sum(order_value), 2)   AS gmv_brl
FROM core.orders_in_scope
GROUP BY ALL
ORDER BY weekday_number, hour_of_day;
