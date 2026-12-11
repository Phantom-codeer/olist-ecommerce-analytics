-- Business question: How do customers pay, and do instalments mean bigger baskets?
SELECT
    main_payment_type,
    CASE
        WHEN installments IS NULL OR installments <= 1 THEN '1 (paid in full)'
        WHEN installments <= 3  THEN '2-3'
        WHEN installments <= 6  THEN '4-6'
        ELSE '7+'
    END                                                  AS installment_band,
    count(*)                                             AS orders,
    round(count(*) * 100.0 / sum(count(*)) OVER (), 2)   AS share_of_orders_pct,
    round(avg(order_value), 2)                           AS avg_order_value_brl
FROM core.orders_in_scope
GROUP BY ALL
ORDER BY main_payment_type, installment_band;
