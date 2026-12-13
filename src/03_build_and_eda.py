import sqlite3
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
from common import haversine_km


def load_orders():
    con = sqlite3.connect(C.DB_PATH)
    sql = (C.SQL_DIR / "03_build_analysis_table.sql").read_text()
    df = pd.read_sql_query(sql, con, params={
        "city": C.CITY, "lat_min": C.LAT_MIN, "lat_max": C.LAT_MAX,
        "lng_min": C.LNG_MIN, "lng_max": C.LNG_MAX})
    con.close()
    return df


def clean(df):
    n0 = len(df)
    df = df.dropna(subset=["lat", "lng", "order_delivered_customer_date"]).copy()
    # weight / volume
    med_w = df["weight_g"].median()
    df["weight_g"] = df["weight_g"].fillna(med_w)
    df["volume_cm3"] = df["volume_cm3"].fillna(df["volume_cm3"].median())
    df["actual_kg"] = df["weight_g"] / 1000.0
    df["volumetric_kg"] = df["volume_cm3"] / C.VOLUMETRIC_DIVISOR
    df["chargeable_kg"] = np.maximum(df["actual_kg"], df["volumetric_kg"]).clip(lower=0.1)
    
    # jitter: ~JITTER_M metres in each direction (1 deg lat ~ 111 km)
    rng = np.random.default_rng(C.RANDOM_SEED)
    deg = C.JITTER_M / 111_000.0
    df["lat"] = df["lat"] + rng.normal(0, deg, len(df))
    df["lng"] = df["lng"] + rng.normal(0, deg, len(df))

    # derived fields
    df["purchase_ts"] = pd.to_datetime(df["order_purchase_timestamp"])
    df["purchase_hour"] = df["purchase_ts"].dt.hour + df["purchase_ts"].dt.minute / 60.0
    df["is_late"] = (df["delay_days"] > 0).astype(int)
    df["dist_to_depot_km"] = haversine_km(df["lat"], df["lng"], C.DEPOT_LAT, C.DEPOT_LNG) * C.ROAD_FACTOR
    print(f"Rows: {n0:,} -> {len(df):,} after cleaning")
    return df


def charts(df):
    plt.rcParams.update({"figure.dpi": 110, "axes.grid": True, "grid.alpha": 0.3})

    fig, ax = plt.subplots(figsize=(7, 4))
    df["delay_days"].clip(-30, 30).hist(bins=60, ax=ax, color="#2b6cb0")
    ax.axvline(0, color="red", ls="--", label="promised date")
    ax.set(title="Delivery delay vs promised date (days)", xlabel="delay days (negative = early)", ylabel="orders")
    ax.legend(); fig.tight_layout(); fig.savefig(C.FIG_DIR / "eda_delay_hist.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    df.groupby(df["purchase_ts"].dt.hour).size().plot.bar(ax=ax, color="#2f855a")
    ax.set(title="Orders by hour of day (demand profile)", xlabel="hour", ylabel="orders")
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "eda_orders_by_hour.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    m = df.groupby(df["purchase_ts"].dt.to_period("M")).agg(late=("is_late", "mean"), n=("is_late", "size"))
    (m["late"] * 100).plot(ax=ax, marker="o", color="#c53030")
    ax.set(title="Late-delivery % by month (São Paulo)", xlabel="month", ylabel="% late")
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "eda_late_by_month.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 6))
    sc = ax.scatter(df["lng"], df["lat"], c=df["delay_days"].clip(-15, 15), s=5, cmap="RdYlGn_r")
    ax.scatter([C.DEPOT_LNG], [C.DEPOT_LAT], marker="*", s=250, c="black", label="assumed depot")
    plt.colorbar(sc, label="delay days (clipped)")
    ax.set(title="Delivery locations coloured by delay", xlabel="lng", ylabel="lat")
    ax.legend(); fig.tight_layout(); fig.savefig(C.FIG_DIR / "eda_map_delay.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    df["chargeable_kg"].clip(upper=df["chargeable_kg"].quantile(0.99)).hist(bins=50, ax=ax, color="#805ad5")
    ax.set(title="Chargeable weight per order (kg)", xlabel="kg", ylabel="orders")
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "eda_weight_hist.png"); plt.close(fig)


def main():
    df = clean(load_orders())
    df.to_csv(C.WORK_DIR / "sp_orders.csv", index=False)
    charts(df)
    summary = pd.DataFrame({
        "metric": ["delivered_orders", "on_time_pct", "avg_delay_days", "avg_lead_time_days",
                   "median_chargeable_kg", "avg_dist_to_depot_km", "avg_freight_value", "pct_orders_with_missing_weight"],
        "value": [len(df), 100 * (1 - df["is_late"].mean()), df["delay_days"].mean(), df["lead_time_days"].mean(),
                  df["chargeable_kg"].median(), df["dist_to_depot_km"].mean(), df["freight_value"].mean(),
                  100 * (df["n_items_missing_weight"] > 0).mean()]}).round(2)
    summary.to_csv(C.OUT_DIR / "eda_summary.csv", index=False)
    print(summary.to_string(index=False))
    print(f"\nSaved {C.WORK_DIR / 'sp_orders.csv'} and charts in {C.FIG_DIR}")


if __name__ == "__main__":
    main()
