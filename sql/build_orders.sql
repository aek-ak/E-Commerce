CREATE TEMP TABLE order_times AS
SELECT
    order_id,
    customer_id,
    TRY_CAST(order_purchase_timestamp AS TIMESTAMP) AS purchased_at,
    TRY_CAST(order_approved_at AS TIMESTAMP) AS approved_at,
    TRY_CAST(order_delivered_carrier_date AS TIMESTAMP) AS carrier_at,
    TRY_CAST(order_delivered_customer_date AS TIMESTAMP) AS delivered_at,
    TRY_CAST(order_estimated_delivery_date AS DATE) AS promised_date,
    order_delivered_customer_date IS NOT NULL
        AND TRY_CAST(order_delivered_customer_date AS TIMESTAMP) IS NULL AS malformed_delivery
FROM orders;

CREATE TEMP TABLE order_mart AS
WITH items_by_order AS (
    SELECT
        i.order_id,
        COUNT(*) AS item_count,
        COUNT(DISTINCT i.seller_id) AS seller_count,
        COUNT(DISTINCT p.product_category_name) AS category_count,
        STRING_AGG(DISTINCT s.seller_state, ', ' ORDER BY s.seller_state) AS origin_states,
        CASE COUNT(DISTINCT s.seller_state)
            WHEN 0 THEN 'Unknown'
            WHEN 1 THEN MIN(s.seller_state)
            ELSE 'Multiple'
        END AS origin_group
    FROM order_items i
    LEFT JOIN sellers s USING (seller_id)
    LEFT JOIN products p USING (product_id)
    GROUP BY i.order_id
)
SELECT
    o.order_id,
    o.purchased_at,
    o.approved_at,
    o.carrier_at,
    o.delivered_at,
    o.promised_date,
    o.promised_date + INTERVAL 1 DAY AS deadline_at,
    COALESCE(
        o.delivered_at < o.purchased_at OR o.delivered_at < o.approved_at,
        FALSE
    ) OR o.malformed_delivery AS invalid_delivery,
    COALESCE(c.customer_state, 'Unknown') AS destination_state,
    COALESCE(i.origin_states, 'Unknown') AS origin_states,
    COALESCE(i.origin_group, 'Unknown') AS origin_group,
    COALESCE(i.item_count, 0) AS item_count,
    COALESCE(i.seller_count, 0) AS seller_count,
    COALESCE(i.category_count, 0) AS category_count
FROM order_times o
LEFT JOIN customers c USING (customer_id)
LEFT JOIN items_by_order i USING (order_id);
