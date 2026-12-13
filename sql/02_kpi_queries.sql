-- name: q01_overall_kpis
SELECT
    COUNT(*) AS delivered_orders,
    ROUND(100.0 * AVG(CASE WHEN order_delivered_customer_date <= order_estimated_delivery_date
                           THEN 1 ELSE 0 END), 2) AS on_time_pct,
    ROUND(AVG(julianday(order_delivered_customer_date)
              - julianday(order_estimated_delivery_date)), 2) AS avg_delay_days_vs_promise,
    ROUND(AVG(julianday(order_delivered_customer_date)
              - julianday(order_purchase_timestamp)), 2) AS avg_total_lead_time_days
FROM orders
WHERE order_status = 'delivered'
  AND order_delivered_customer_date IS NOT NULL;



-- name: q02_on_time_by_state
SELECT
    c.customer_state AS state,
    COUNT(*) AS orders,
    ROUND(100.0 * AVG(CASE WHEN o.order_delivered_customer_date <= o.order_estimated_delivery_date
                           THEN 1 ELSE 0 END), 2) AS on_time_pct,
    ROUND(AVG(julianday(o.order_delivered_customer_date)
              - julianday(o.order_estimated_delivery_date)), 2) AS avg_delay_days
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
GROUP BY c.customer_state
HAVING COUNT(*) >= 50
ORDER BY on_time_pct ASC;




-- name: q03_freight_share_by_state
-- Freight as % of the order value: where is logistics cost heavy?
SELECT
    c.customer_state AS state,
    COUNT(DISTINCT o.order_id) AS orders,
    ROUND(AVG(i.freight_value), 2) AS avg_freight_per_item,
    ROUND(100.0 * SUM(i.freight_value) / SUM(i.price + i.freight_value), 2) AS freight_share_pct
FROM orders o
JOIN customers   c ON c.customer_id = o.customer_id
JOIN order_items i ON i.order_id    = o.order_id
WHERE o.order_status = 'delivered'
GROUP BY c.customer_state
HAVING COUNT(DISTINCT o.order_id) >= 50
ORDER BY freight_share_pct DESC;




-- name: q04_monthly_trend_sao_paulo
-- CTE + window function (LAG) : month-over-month change in on-time %
WITH monthly AS (
    SELECT
        strftime('%Y-%m', o.order_purchase_timestamp) AS month,
        COUNT(*) AS orders,
        100.0 * AVG(CASE WHEN o.order_delivered_customer_date <= o.order_estimated_delivery_date
                         THEN 1 ELSE 0 END) AS on_time_pct
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
      AND c.customer_city = 'sao paulo'
    GROUP BY 1
)
SELECT
    month,
    orders,
    ROUND(on_time_pct, 2) AS on_time_pct,
    ROUND(on_time_pct - LAG(on_time_pct) OVER (ORDER BY month), 2) AS change_vs_prev_month
FROM monthly
ORDER BY month;





-- name: q05_orders_by_hour_sao_paulo
-- Demand profile by hour of day: input for the dispatch model
SELECT
    CAST(strftime('%H', o.order_purchase_timestamp) AS INTEGER) AS hour_of_day,
    COUNT(*) AS orders
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
WHERE c.customer_city = 'sao paulo' AND o.order_status = 'delivered'
GROUP BY 1
ORDER BY 1;





-- name: q06_seller_late_rate_top20
-- Seller bottlenecks: late rate for the 20 sellers with most orders (RANK window function)
WITH seller_stats AS (
    SELECT
        i.seller_id,
        COUNT(DISTINCT o.order_id) AS orders,
        100.0 * AVG(CASE WHEN o.order_delivered_customer_date > o.order_estimated_delivery_date
                         THEN 1 ELSE 0 END) AS late_pct,
        AVG(julianday(o.order_delivered_carrier_date)
            - julianday(o.order_approved_at)) AS avg_handling_days
    FROM orders o
    JOIN order_items i ON i.order_id = o.order_id
    WHERE o.order_status = 'delivered' AND o.order_delivered_customer_date IS NOT NULL
    GROUP BY i.seller_id
)
SELECT
    seller_id, orders,
    ROUND(late_pct, 2) AS late_pct,
    ROUND(avg_handling_days, 2) AS avg_handling_days,
    RANK() OVER (ORDER BY orders DESC) AS volume_rank
FROM seller_stats
ORDER BY orders DESC
LIMIT 20;



-- name: q07_handling_time_by_weekday
-- Warehouse handling time (approval -> handed to carrier) by day of week
SELECT
    CASE CAST(strftime('%w', order_approved_at) AS INTEGER)
        WHEN 0 THEN '7-Sun' WHEN 1 THEN '1-Mon' WHEN 2 THEN '2-Tue' WHEN 3 THEN '3-Wed'
        WHEN 4 THEN '4-Thu' WHEN 5 THEN '5-Fri' ELSE '6-Sat' END AS weekday,
    COUNT(*) AS orders,
    ROUND(AVG(julianday(order_delivered_carrier_date) - julianday(order_approved_at)), 2) AS avg_handling_days
FROM orders
WHERE order_status = 'delivered'
  AND order_delivered_carrier_date IS NOT NULL AND order_approved_at IS NOT NULL
GROUP BY 1
ORDER BY 1;