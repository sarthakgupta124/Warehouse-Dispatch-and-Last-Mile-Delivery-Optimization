WITH geo AS (
    SELECT geolocation_zip_code_prefix AS zip_prefix,
           AVG(geolocation_lat)        AS lat,
           AVG(geolocation_lng)        AS lng
    FROM geolocation
    WHERE geolocation_lat BETWEEN :lat_min AND :lat_max
      AND geolocation_lng BETWEEN :lng_min AND :lng_max
    GROUP BY geolocation_zip_code_prefix
),
order_load AS (
    SELECT i.order_id,
           COUNT(*)                                                       AS n_items,
           SUM(p.product_weight_g)                                        AS weight_g,
           SUM(p.product_length_cm * p.product_height_cm * p.product_width_cm) AS volume_cm3,
           SUM(CASE WHEN p.product_weight_g IS NULL THEN 1 ELSE 0 END)    AS n_items_missing_weight,
           SUM(i.freight_value)                                           AS freight_value,
           SUM(i.price)                                                   AS price
    FROM order_items i
    LEFT JOIN products p ON p.product_id = i.product_id
    GROUP BY i.order_id
)
SELECT
    o.order_id,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    c.customer_zip_code_prefix              AS zip_prefix,
    c.customer_city,
    g.lat, g.lng,
    l.n_items, l.weight_g, l.volume_cm3, l.n_items_missing_weight,
    l.freight_value, l.price,
    julianday(o.order_delivered_customer_date) - julianday(o.order_estimated_delivery_date) AS delay_days,
    julianday(o.order_delivered_customer_date) - julianday(o.order_purchase_timestamp)      AS lead_time_days
FROM orders o
JOIN customers  c ON c.customer_id = o.customer_id
JOIN geo        g ON g.zip_prefix  = c.customer_zip_code_prefix
JOIN order_load l ON l.order_id    = o.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND c.customer_city = :city;