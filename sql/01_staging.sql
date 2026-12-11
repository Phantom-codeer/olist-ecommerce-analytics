-- =====================================================================
-- 01_staging.sql
-- Load the 9 raw CSV files into typed, cleaned "staging" tables.
--
-- Rules for this layer:
--   * read every column as text first, then cast explicitly (no silent guessing)
--   * TRY_CAST turns bad values into NULL instead of crashing; the quality checks
--     in 03_quality_checks.sql then count those NULLs
--   * fix obvious issues: typos in column names, inconsistent casing,
--     zip codes that lost their leading zero
--   * no business logic here: that lives in 02_core_model.sql
--
-- {raw_dir} is replaced by the pipeline with the folder that holds the CSVs.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS staging;

-- One row per order. customer_id is NOT the person: every order gets a new customer_id.
CREATE OR REPLACE TABLE staging.customers AS
SELECT
    customer_id,
    customer_unique_id,                                            -- the real person
    lpad(trim(customer_zip_code_prefix), 5, '0') AS customer_zip_code_prefix,
    lower(trim(customer_city))                   AS customer_city,
    upper(trim(customer_state))                  AS customer_state
FROM read_csv('{raw_dir}/olist_customers_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE staging.orders AS
SELECT
    order_id,
    customer_id,
    lower(trim(order_status))                                AS order_status,
    TRY_CAST(order_purchase_timestamp      AS TIMESTAMP)     AS purchase_ts,
    TRY_CAST(order_approved_at             AS TIMESTAMP)     AS approved_ts,
    TRY_CAST(order_delivered_carrier_date  AS TIMESTAMP)     AS delivered_carrier_ts,
    TRY_CAST(order_delivered_customer_date AS TIMESTAMP)     AS delivered_customer_ts,
    TRY_CAST(order_estimated_delivery_date AS TIMESTAMP)     AS estimated_delivery_ts
FROM read_csv('{raw_dir}/olist_orders_dataset.csv', header = true, all_varchar = true);

-- One row per item in an order (an order with 3 items has 3 rows).
CREATE OR REPLACE TABLE staging.order_items AS
SELECT
    order_id,
    TRY_CAST(order_item_id AS INTEGER)            AS order_item_id,
    product_id,
    seller_id,
    TRY_CAST(shipping_limit_date AS TIMESTAMP)    AS shipping_limit_ts,
    TRY_CAST(price         AS DOUBLE)             AS price,
    TRY_CAST(freight_value AS DOUBLE)             AS freight_value
FROM read_csv('{raw_dir}/olist_order_items_dataset.csv', header = true, all_varchar = true);

-- An order can be paid in several parts (e.g. a voucher plus a credit card).
CREATE OR REPLACE TABLE staging.order_payments AS
SELECT
    order_id,
    TRY_CAST(payment_sequential   AS INTEGER) AS payment_sequential,
    lower(trim(payment_type))                 AS payment_type,
    TRY_CAST(payment_installments AS INTEGER) AS payment_installments,
    TRY_CAST(payment_value        AS DOUBLE)  AS payment_value
FROM read_csv('{raw_dir}/olist_order_payments_dataset.csv', header = true, all_varchar = true);

-- Reviews contain free text with line breaks and quotes, so the CSV is read carefully.
CREATE OR REPLACE TABLE staging.order_reviews AS
SELECT
    review_id,
    order_id,
    TRY_CAST(review_score AS INTEGER)              AS review_score,
    nullif(trim(review_comment_title), '')         AS review_comment_title,
    nullif(trim(review_comment_message), '')       AS review_comment_message,
    TRY_CAST(review_creation_date    AS TIMESTAMP) AS review_creation_ts,
    TRY_CAST(review_answer_timestamp AS TIMESTAMP) AS review_answer_ts
FROM read_csv('{raw_dir}/olist_order_reviews_dataset.csv',
              header = true, all_varchar = true, quote = '"', escape = '"');

-- The source file misspells "length" as "lenght"; fixed here.
CREATE OR REPLACE TABLE staging.products AS
SELECT
    product_id,
    nullif(trim(product_category_name), '')          AS product_category_name,
    TRY_CAST(product_name_lenght        AS INTEGER)  AS product_name_length,
    TRY_CAST(product_description_lenght AS INTEGER)  AS product_description_length,
    TRY_CAST(product_photos_qty         AS INTEGER)  AS product_photos_qty,
    TRY_CAST(product_weight_g           AS DOUBLE)   AS product_weight_g,
    TRY_CAST(product_length_cm          AS DOUBLE)   AS product_length_cm,
    TRY_CAST(product_height_cm          AS DOUBLE)   AS product_height_cm,
    TRY_CAST(product_width_cm           AS DOUBLE)   AS product_width_cm
FROM read_csv('{raw_dir}/olist_products_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE staging.sellers AS
SELECT
    seller_id,
    lpad(trim(seller_zip_code_prefix), 5, '0') AS seller_zip_code_prefix,
    lower(trim(seller_city))                   AS seller_city,
    upper(trim(seller_state))                  AS seller_state
FROM read_csv('{raw_dir}/olist_sellers_dataset.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE staging.category_translation AS
SELECT
    trim(product_category_name)         AS product_category_name,
    trim(product_category_name_english) AS product_category_name_english
FROM read_csv('{raw_dir}/product_category_name_translation.csv', header = true, all_varchar = true);

-- ~1M rows: many GPS points per zip code. Points outside Brazil's bounding box are
-- data-entry errors (some land in Europe or the ocean) and are dropped here.
CREATE OR REPLACE TABLE staging.geolocation AS
SELECT
    lpad(trim(geolocation_zip_code_prefix), 5, '0') AS zip_code_prefix,
    TRY_CAST(geolocation_lat AS DOUBLE)             AS lat,
    TRY_CAST(geolocation_lng AS DOUBLE)             AS lng,
    upper(trim(geolocation_state))                  AS state
FROM read_csv('{raw_dir}/olist_geolocation_dataset.csv', header = true, all_varchar = true)
WHERE TRY_CAST(geolocation_lat AS DOUBLE) BETWEEN -33.75 AND 5.27
  AND TRY_CAST(geolocation_lng AS DOUBLE) BETWEEN -73.99 AND -34.79;
