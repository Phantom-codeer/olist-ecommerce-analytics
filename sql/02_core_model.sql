-- =====================================================================
-- 02_core_model.sql
-- Turn staging tables into an analysis-ready star schema:
--
--   dim_states        27 Brazilian states with name, region and map position
--   dim_products      product -> English category
--   dim_sellers       seller location
--   fact_orders       ONE row per order (value, payment, review, delivery metrics)
--   fact_order_items  ONE row per item sold (price, freight, category, seller)
--   dim_customers     ONE row per real customer (customer_unique_id)
--
-- plus two views that every analysis query uses:
--   orders_in_scope / items_in_scope = valid orders inside the analysis window
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS core;

-- ---------------------------------------------------------------------
-- dim_states: names and regions are fixed facts; the map position is the
-- average GPS point of each state's zip codes.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE core.dim_states AS
WITH names(state, state_name, region) AS (
    VALUES
    ('AC', 'Acre', 'North'), ('AL', 'Alagoas', 'Northeast'), ('AP', 'Amapá', 'North'),
    ('AM', 'Amazonas', 'North'), ('BA', 'Bahia', 'Northeast'), ('CE', 'Ceará', 'Northeast'),
    ('DF', 'Distrito Federal', 'Center-West'), ('ES', 'Espírito Santo', 'Southeast'),
    ('GO', 'Goiás', 'Center-West'), ('MA', 'Maranhão', 'Northeast'),
    ('MT', 'Mato Grosso', 'Center-West'), ('MS', 'Mato Grosso do Sul', 'Center-West'),
    ('MG', 'Minas Gerais', 'Southeast'), ('PA', 'Pará', 'North'), ('PB', 'Paraíba', 'Northeast'),
    ('PR', 'Paraná', 'South'), ('PE', 'Pernambuco', 'Northeast'), ('PI', 'Piauí', 'Northeast'),
    ('RJ', 'Rio de Janeiro', 'Southeast'), ('RN', 'Rio Grande do Norte', 'Northeast'),
    ('RS', 'Rio Grande do Sul', 'South'), ('RO', 'Rondônia', 'North'), ('RR', 'Roraima', 'North'),
    ('SC', 'Santa Catarina', 'South'), ('SP', 'São Paulo', 'Southeast'),
    ('SE', 'Sergipe', 'Northeast'), ('TO', 'Tocantins', 'North')
),
centroids AS (
    SELECT state, avg(lat) AS lat, avg(lng) AS lng
    FROM staging.geolocation
    GROUP BY state
)
SELECT n.state, n.state_name, n.region, c.lat, c.lng
FROM names n
LEFT JOIN centroids c USING (state);

-- ---------------------------------------------------------------------
-- dim_products: translate categories to English.
-- Two categories are missing from Olist's translation file, and 610 products
-- have no category at all ("Unknown").
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE core.dim_products AS
WITH translation AS (
    SELECT product_category_name, product_category_name_english FROM staging.category_translation
    UNION ALL
    SELECT * FROM (VALUES
        ('pc_gamer', 'pc_gamer'),
        ('portateis_cozinha_e_preparadores_de_alimentos', 'portable_kitchen_and_food_preparers')
    ) AS missing(product_category_name, product_category_name_english)
    WHERE product_category_name NOT IN (SELECT product_category_name FROM staging.category_translation)
),
english AS (
    SELECT
        p.*,
        coalesce(t.product_category_name_english, p.product_category_name, 'unknown') AS category_raw
    FROM staging.products p
    LEFT JOIN translation t USING (product_category_name)
)
SELECT
    product_id,
    product_category_name AS category_portuguese,
    -- "health_beauty" -> "Health beauty": readable labels for charts
    upper(left(category_raw, 1)) || replace(substr(category_raw, 2), '_', ' ') AS category,
    product_photos_qty,
    product_weight_g,
    product_length_cm * product_height_cm * product_width_cm AS product_volume_cm3
FROM english;

CREATE OR REPLACE TABLE core.dim_sellers AS
SELECT seller_id, seller_zip_code_prefix, seller_city, seller_state
FROM staging.sellers;

-- ---------------------------------------------------------------------
-- fact_orders: one row per order.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE core.fact_orders AS
WITH items AS (
    SELECT
        order_id,
        count(*)                   AS item_count,
        count(DISTINCT seller_id)  AS seller_count,
        sum(price)                 AS items_value,
        sum(freight_value)         AS freight_value
    FROM staging.order_items
    GROUP BY order_id
),
payments AS (
    SELECT
        order_id,
        sum(payment_value)                     AS payment_value,
        max(payment_installments)              AS installments,
        arg_max(payment_type, payment_value)   AS main_payment_type,  -- the method that paid the most
        count(*)                               AS payment_parts
    FROM staging.order_payments
    GROUP BY order_id
),
reviews AS (
    -- ~550 orders have more than one review: keep the latest answer.
    SELECT order_id, review_score, review_comment_message IS NOT NULL AS has_review_comment
    FROM staging.order_reviews
    QUALIFY row_number() OVER (
        PARTITION BY order_id
        ORDER BY review_answer_ts DESC NULLS LAST, review_creation_ts DESC NULLS LAST, review_id
    ) = 1
),
base AS (
    SELECT
        o.order_id,
        c.customer_unique_id,
        c.customer_zip_code_prefix,
        c.customer_city,
        c.customer_state,
        o.order_status,
        o.purchase_ts,
        CAST(o.purchase_ts AS DATE)                         AS purchase_date,
        CAST(date_trunc('month', o.purchase_ts) AS DATE)    AS purchase_month,
        o.approved_ts,
        o.delivered_carrier_ts,
        o.delivered_customer_ts,
        o.estimated_delivery_ts,
        coalesce(i.item_count, 0)                           AS item_count,
        coalesce(i.seller_count, 0)                         AS seller_count,
        coalesce(i.items_value, 0)                          AS items_value,
        coalesce(i.freight_value, 0)                        AS freight_value,
        coalesce(i.items_value, 0) + coalesce(i.freight_value, 0) AS order_value,
        p.payment_value,
        p.main_payment_type,
        p.installments,
        p.payment_parts,
        r.review_score,
        coalesce(r.has_review_comment, false)               AS has_review_comment,
        -- Valid = a real sale: not canceled/unavailable and has at least one item.
        o.order_status NOT IN ('canceled', 'unavailable') AND i.order_id IS NOT NULL AS is_valid_order,
        o.order_status = 'delivered' AND o.delivered_customer_ts IS NOT NULL         AS is_delivered
    FROM staging.orders o
    JOIN staging.customers c USING (customer_id)
    LEFT JOIN items    i USING (order_id)
    LEFT JOIN payments p USING (order_id)
    LEFT JOIN reviews  r USING (order_id)
)
SELECT
    row_number() OVER (ORDER BY purchase_ts, order_id) AS order_key,   -- compact integer key
    *,
    -- Delivery metrics (only for delivered orders)
    CASE WHEN is_delivered
         THEN date_diff('second', purchase_ts, delivered_customer_ts) / 86400.0 END     AS delivery_days,
    CASE WHEN is_delivered
         THEN date_diff('day', CAST(purchase_ts AS DATE), CAST(estimated_delivery_ts AS DATE)) END AS promised_days,
    -- positive = arrived late by N days, negative = arrived N days early
    CASE WHEN is_delivered
         THEN date_diff('day', CAST(estimated_delivery_ts AS DATE), CAST(delivered_customer_ts AS DATE)) END AS delay_days,
    CASE WHEN is_delivered
         THEN CAST(delivered_customer_ts AS DATE) > CAST(estimated_delivery_ts AS DATE) END AS is_late,
    -- Customer history (valid orders only, across ALL dates so "new vs returning" is true history)
    CASE WHEN is_valid_order THEN
         row_number() OVER (PARTITION BY customer_unique_id, is_valid_order ORDER BY purchase_ts, order_id) END
                                                                                          AS customer_order_seq,
    min(CASE WHEN is_valid_order THEN purchase_month END)
        OVER (PARTITION BY customer_unique_id)                                            AS customer_first_month
FROM base;

-- ---------------------------------------------------------------------
-- fact_order_items: one row per item, with order context copied in so
-- category / seller questions need no extra joins.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE core.fact_order_items AS
SELECT
    o.order_key,
    oi.order_id,
    oi.order_item_id,
    oi.product_id,
    p.category,
    oi.seller_id,
    s.seller_state,
    oi.price,
    oi.freight_value,
    oi.price + oi.freight_value AS item_value,
    o.purchase_ts,
    o.purchase_date,
    o.purchase_month,
    o.customer_unique_id,
    o.customer_state,
    o.order_status,
    o.is_valid_order,
    o.is_delivered
FROM staging.order_items oi
JOIN core.fact_orders  o USING (order_id)
LEFT JOIN core.dim_products p USING (product_id)
LEFT JOIN core.dim_sellers  s USING (seller_id);

-- ---------------------------------------------------------------------
-- dim_customers: one row per real person, from valid orders only.
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE core.dim_customers AS
SELECT
    customer_unique_id,
    arg_max(customer_state, purchase_ts) AS home_state,     -- state of the latest order
    arg_max(customer_city, purchase_ts)  AS home_city,
    min(purchase_ts)                     AS first_order_ts,
    max(purchase_ts)                     AS last_order_ts,
    count(*)                             AS order_count,
    sum(order_value)                     AS lifetime_value
FROM core.fact_orders
WHERE is_valid_order
GROUP BY customer_unique_id;

-- ---------------------------------------------------------------------
-- Analysis scope: valid orders in the complete months.
-- {analysis_start} / {analysis_end} are filled in from pipeline/config.py.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW core.orders_in_scope AS
SELECT * FROM core.fact_orders
WHERE is_valid_order
  AND purchase_date BETWEEN DATE '{analysis_start}' AND DATE '{analysis_end}';

CREATE OR REPLACE VIEW core.items_in_scope AS
SELECT * FROM core.fact_order_items
WHERE is_valid_order
  AND purchase_date BETWEEN DATE '{analysis_start}' AND DATE '{analysis_end}';
