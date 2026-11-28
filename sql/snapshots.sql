WITH queue_times AS (
    SELECT
        day::DATE AS queue_date,
        day + INTERVAL 9 HOURS AS queue_at
    FROM GENERATE_SERIES($start::TIMESTAMP, $end::TIMESTAMP, INTERVAL 1 DAY) AS dates(day)
)
SELECT
    q.queue_date,
    q.queue_at,
    o.order_id,
    o.approved_at,
    o.promised_date,
    o.deadline_at,
    o.destination_state,
    o.origin_states,
    o.origin_group,
    o.item_count,
    o.seller_count,
    o.category_count,
    DATE_DIFF('second', o.approved_at, q.queue_at) / 3600.0 AS order_age_hours,
    DATE_DIFF('second', q.queue_at, o.deadline_at) / 3600.0 AS hours_to_deadline,
    CAST(COALESCE(o.carrier_at BETWEEN o.approved_at AND q.queue_at, FALSE) AS INTEGER)
        AS handed_to_carrier
FROM queue_times q
JOIN order_mart o ON o.approved_at <= q.queue_at AND o.deadline_at > q.queue_at
WHERE o.approved_at >= o.purchased_at
    -- An observed delivery closes the order. A future delivery does not.
    AND (o.delivered_at IS NULL OR o.delivered_at > q.queue_at
         OR o.delivered_at < o.purchased_at);
