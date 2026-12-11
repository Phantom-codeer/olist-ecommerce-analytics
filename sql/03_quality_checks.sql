-- =====================================================================
-- 03_quality_checks.sql
-- Data quality tests. Each check is one query that returns a single number:
-- how many rows FAIL the rule. 0 = pass.
--
--   severity "error" -> the pipeline stops (the numbers can't be trusted)
--   severity "warn"  -> a known data issue: reported, handled in the model
--
-- Format: a "-- check:" line, then the query, ending with a semicolon.
-- =====================================================================

-- check: orders_primary_key_unique | error | Each order_id appears once in fact_orders
SELECT count(*) - count(DISTINCT order_id) FROM core.fact_orders;

-- check: order_items_primary_key_unique | error | (order_id, order_item_id) is unique
SELECT count(*) - count(DISTINCT (order_id, order_item_id)) FROM core.fact_order_items;

-- check: customers_primary_key_unique | error | Each real customer appears once in dim_customers
SELECT count(*) - count(DISTINCT customer_unique_id) FROM core.dim_customers;

-- check: no_orders_lost_in_model | error | Every raw order made it into fact_orders (the customer join lost nothing)
SELECT (SELECT count(*) FROM staging.orders) - (SELECT count(*) FROM core.fact_orders);

-- check: no_items_lost_in_model | error | Every raw order item made it into fact_order_items
SELECT (SELECT count(*) FROM staging.order_items) - (SELECT count(*) FROM core.fact_order_items);

-- check: revenue_reconciles_to_source | error | Item value in the model equals price + freight in the raw file (to the cent)
SELECT CASE WHEN abs(
    (SELECT sum(item_value) FROM core.fact_order_items) -
    (SELECT sum(price + freight_value) FROM staging.order_items)
) < 0.01 THEN 0 ELSE 1 END;

-- check: order_value_matches_items | error | Order-level value equals the sum of its items
SELECT count(*) FROM core.fact_orders o
JOIN (SELECT order_id, sum(item_value) AS v FROM core.fact_order_items GROUP BY 1) i USING (order_id)
WHERE abs(o.order_value - i.v) > 0.01;

-- check: no_negative_money | error | No negative prices or freight
SELECT count(*) FROM staging.order_items WHERE price < 0 OR freight_value < 0;

-- check: purchase_timestamp_present | error | Every order has a purchase timestamp
SELECT count(*) FROM core.fact_orders WHERE purchase_ts IS NULL;

-- check: review_score_in_range | error | Review scores are between 1 and 5
SELECT count(*) FROM staging.order_reviews WHERE review_score NOT BETWEEN 1 AND 5;

-- check: customer_state_known | error | Every customer state exists in dim_states
SELECT count(*) FROM core.fact_orders WHERE customer_state NOT IN (SELECT state FROM core.dim_states);

-- check: delivered_without_date | warn | Orders marked delivered but missing a delivery date (excluded from delivery metrics)
SELECT count(*) FROM core.fact_orders WHERE order_status = 'delivered' AND delivered_customer_ts IS NULL;

-- check: delivered_before_carrier_pickup | warn | Customer delivery date earlier than carrier pickup (bad timestamps in source)
SELECT count(*) FROM core.fact_orders WHERE delivered_customer_ts < delivered_carrier_ts;

-- check: duplicate_reviews_per_order | warn | Orders with more than one review (model keeps the latest)
SELECT count(*) FROM (SELECT order_id FROM staging.order_reviews GROUP BY 1 HAVING count(*) > 1);

-- check: payment_differs_from_order_value | warn | Valid orders where payments differ from price + freight by more than R$1 (interest on instalments, vouchers)
SELECT count(*) FROM core.fact_orders WHERE is_valid_order AND abs(payment_value - order_value) > 1;

-- check: orders_without_payment | warn | Orders with no payment record
SELECT count(*) FROM core.fact_orders WHERE payment_value IS NULL;

-- check: valid_orders_without_review | warn | Valid orders with no review score
SELECT count(*) FROM core.fact_orders WHERE is_valid_order AND review_score IS NULL;

-- check: products_without_category | warn | Products with no category (labelled "Unknown")
SELECT count(*) FROM core.dim_products WHERE category_portuguese IS NULL;

-- check: geolocation_points_outside_brazil | warn | Raw GPS points dropped because they fall outside Brazil
SELECT (SELECT count(*) FROM read_csv('{raw_dir}/olist_geolocation_dataset.csv', header = true, all_varchar = true))
     - (SELECT count(*) FROM staging.geolocation);
