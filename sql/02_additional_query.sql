--**Your turn:** write 3 new queries: (a) late rate by product category, (b) average freight by weight band, (c) the day of week with the most orders. Save each as a new block in the SQL file.


-- name: q08_late_rate_by_product_category
select
    p.product_category_name as category,
    count(distinct o.order_id) as orders,
    round(100.0 * avg(case when o.order_delivered_customer_date > o.order_estimated_delivery_date then 1 else 0 end), 2) as late_pct
    from orders o
    join order_items i on i.order_id = o.order_id
    join products p on p.product_id = i.product_id
    where o.order_status = 'delivered' and o.order_delivered_customer_date is not null and o.order_estimated_delivery_date is not null
    group by category
    order by late_pct desc;

    
--name: q09_average_freight_by_weight_band
select case 
    when p.product_weight_g <500 then '<500g'
    when p.product_weight_g <1000 then '500-999g'
    when p.product_weight_g <2000 then '1000-1999g'
    else '>=2000g' end as weight_band,
    round(avg(i.freight_value), 2) as avg_freight
    from order_items i
    join orders o on o.order_id = i.order_id
    join products p on p.product_id = i.product_id
    where o.order_status='delivered' and o.order_approved_at is not null
    group by weight_band
    order by weight_band;

--name: q10_day_of_week_with_most_orders
with cte as (
select
    CASE CAST(strftime('%w', order_approved_at) AS INTEGER)
        WHEN 0 THEN '7-Sun' 
        WHEN 1 THEN '1-Mon' 
        WHEN 2 THEN '2-Tue' 
        WHEN 3 THEN '3-Wed'
        WHEN 4 THEN '4-Thu' 
        WHEN 5 THEN '5-Fri' 
        ELSE '6-Sat' END AS weekday,
    count(*) as orders,
    rank() over (order by count(*) desc) as rnk
    from orders
    where order_status='delivered' and order_approved_at is not null
    group by weekday
)
select * from cte where rnk=1