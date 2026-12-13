
import pandas as pd
import config as C

PB = C.OUT_DIR / "powerbi"

def main():
    orders = pd.read_csv(C.WORK_DIR / "sp_orders.csv")
    zones = pd.read_csv(C.OUT_DIR / "zone_clusters.csv")[["zip_prefix", "cluster", "label"]]
    fact = orders.merge(zones, on="zip_prefix", how="left")
    keep = ["order_id", "order_purchase_timestamp", "order_estimated_delivery_date", "order_delivered_customer_date",
            "zip_prefix", "lat", "lng", "n_items", "chargeable_kg", "freight_value", "price", "delay_days",
            "lead_time_days", "is_late", "dist_to_depot_km", "cluster", "label"]
    fact[keep].round(4).to_csv(PB / "fact_orders.csv", index=False)
    zones.to_csv(PB / "dim_zone.csv", index=False)

    ds = pd.read_csv(PB / "dispatch_summary.csv")
    rs = pd.read_csv(PB / "routing_summary.csv")
    imp = pd.read_csv(PB / "routing_improvement.csv").set_index("metric")["value"]
    base_d = ds[(ds.scenario == "base case") & ds.policy.str.startswith("baseline")].iloc[0]
    opt_d = ds[(ds.scenario == "base case") & ds.policy.str.startswith("optimized")].iloc[0]
    wait_red = 100 * (base_d.avg_wait_hours - opt_d.avg_wait_hours) / base_d.avg_wait_hours
    cost_red_d = 100 * (base_d.total_cost_inr - opt_d.total_cost_inr) / base_d.total_cost_inr
    eda = pd.read_csv(C.OUT_DIR / "eda_summary.csv").set_index("metric")["value"]
    opt = rs[rs.policy.str.startswith("OR")].iloc[0]
    base = rs[rs.policy.str.startswith("Near")].iloc[0]

    head = pd.DataFrame([
        ("delivered_orders_sao_paulo (actual)", eda["delivered_orders"]),
        ("historical_on_time_pct (actual, vs promised date)", eda["on_time_pct"]),
        ("planning_day_orders (simulated scaling)", opt["stops"]),
        ("dispatch_avg_wait_hours_baseline (simulated)", base_d.avg_wait_hours),
        ("dispatch_avg_wait_hours_optimized (simulated)", opt_d.avg_wait_hours),
        ("dispatch_wait_reduction_pct (simulated)", round(wait_red, 1)),
        ("dispatch_cost_reduction_pct (simulated)", round(cost_red_d, 1)),
        ("routing_distance_km_baseline (simulated)", base.distance_km),
        ("routing_distance_km_optimized (simulated)", opt.distance_km),
        ("routing_distance_reduction_pct (simulated)", imp["distance_reduction_pct"]),
        ("routing_cost_per_delivered_baseline_inr (simulated)", base.operating_cost_per_delivered),
        ("routing_cost_per_delivered_optimized_inr (simulated)", opt.operating_cost_per_delivered),
        ("routing_cost_per_order_reduction_pct (simulated)", imp["operating_cost_per_delivered_reduction_pct"]),
        ("vehicles_baseline / optimized", f"{int(base.vehicles)} / {int(opt.vehicles)}"),
        ("service_level_pct_baseline / optimized", f"{base.service_level_pct} / {opt.service_level_pct}"),
        ("avg_load_utilization_pct_optimized", opt.avg_load_utilization_pct),
    ], columns=["metric", "value"])
    head.to_csv(PB / "headline_kpis.csv", index=False)
    print(head.to_string(index=False))

    print("\n================ RESUME BULLETS (filled with your results) ================")
    print(f"""
Warehouse Dispatch and Last-Mile Delivery Optimization | Python, SQL, Power BI, Scikit-learn, PuLP, Google OR-Tools
- Analyzed {int(eda['delivered_orders']):,} delivered Olist e-commerce orders in Sao Paulo using SQL and Python to identify high-delay,
  high-cost delivery zones and operational bottlenecks ({eda['on_time_pct']:.1f}% historical on-time delivery).
- Segmented delivery zones with K-Means (order volume, delay, distance, freight) to prioritise zones for routing and service improvement.
- Built a Linear Programming model (PuLP) for warehouse dispatch scheduling under packing and fleet capacity constraints;
  multi-wave dispatch cut average order waiting time by {wait_red:.0f}% vs end-of-day dispatch (simulated).
- Optimised last-mile routes with Google OR-Tools (capacity, 8-hour route limit, delivery time windows), reducing total distance
  by {imp['distance_reduction_pct']:.0f}% and cost per delivered order by {imp['operating_cost_per_delivered_reduction_pct']:.0f}% vs a nearest-neighbour baseline (simulated).
- Built an interactive Power BI dashboard tracking on-time delivery, cost per order, delays and vehicle utilization.
""")
    print("NOTE: say 'simulated' in interviews for every number that depends on assumptions in src/config.py.")


if __name__ == "__main__":
    main()