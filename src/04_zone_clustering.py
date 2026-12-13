import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler
import config as C

MIN_ORDERS_PER_ZONE = 5


def main():
    df = pd.read_csv(C.WORK_DIR / "sp_orders.csv")
    zones = df.groupby("zip_prefix").agg(
        orders=("order_id", "size"),
        late_rate=("is_late", "mean"),
        avg_delay_days=("delay_days", "mean"),
        avg_freight=("freight_value", "mean"),
        dist_to_depot_km=("dist_to_depot_km", "mean"),
        lat=("lat", "mean"), lng=("lng", "mean")).reset_index()
    zones = zones[zones["orders"] >= MIN_ORDERS_PER_ZONE].reset_index(drop=True)
    print(f"{len(zones)} zones with >= {MIN_ORDERS_PER_ZONE} orders")

    feats = ["orders", "late_rate", "avg_delay_days", "dist_to_depot_km", "avg_freight"]
    X = StandardScaler().fit_transform(zones[feats])

    # --- choose k: elbow (inertia) + silhouette ---
    ks = range(3, 8)   # start at 3: k=2 is rarely useful for business segments
    inertia, sil = [], []
    for k in ks:
        km = KMeans(n_clusters=k, n_init=10, random_state=C.RANDOM_SEED).fit(X)
        inertia.append(km.inertia_)
        sil.append(silhouette_score(X, km.labels_))
    best_k = list(ks)[int(np.argmax(sil))]
    print("silhouette by k:", {k: round(s, 3) for k, s in zip(ks, sil)}, "-> chosen k =", best_k)

    fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
    ax[0].plot(list(ks), inertia, marker="o"); ax[0].set(title="Elbow (inertia)", xlabel="k")
    ax[1].plot(list(ks), sil, marker="o", color="green"); ax[1].set(title="Silhouette score", xlabel="k")
    for a in ax: a.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "cluster_k_selection.png"); plt.close(fig)

    km = KMeans(n_clusters=best_k, n_init=10, random_state=C.RANDOM_SEED).fit(X)
    zones["cluster"] = km.labels_

    # --- business labels from medians (rule based, easy to explain) ---
    med = zones[["orders", "late_rate", "dist_to_depot_km"]].median()
    prof = zones.groupby("cluster").agg(
        zones=("zip_prefix", "size"), orders=("orders", "sum"),
        avg_orders_per_zone=("orders", "mean"), late_rate=("late_rate", "mean"),
        avg_delay_days=("avg_delay_days", "mean"), dist_to_depot_km=("dist_to_depot_km", "mean"),
        avg_freight=("avg_freight", "mean")).reset_index()

    def label(r):
        vol = "High-volume" if r["avg_orders_per_zone"] > med["orders"] else "Low-volume"
        dly = "high-delay" if r["late_rate"] > med["late_rate"] else "low-delay"
        far = "far" if r["dist_to_depot_km"] > med["dist_to_depot_km"] else "near"
        return f"{vol}, {dly}, {far}"

    
    prof["label"] = prof.apply(label, axis=1)

    zones = zones.merge(prof[["cluster", "label"]], on="cluster")
    prof = prof.round(3)

    prof.to_csv(C.OUT_DIR / "zone_cluster_profile.csv", index=False)
    zones.round(5).to_csv(C.OUT_DIR / "zone_clusters.csv", index=False)
    print(prof.to_string(index=False))
    
    fig, ax = plt.subplots(figsize=(7, 6))
    for c, g in zones.groupby("cluster"):
        ax.scatter(g["lng"], g["lat"], s=12 + g["orders"] * 1.2, alpha=0.7, label=f"{c}: {g['label'].iloc[0]}")
    ax.scatter([C.DEPOT_LNG], [C.DEPOT_LAT], marker="*", s=250, c="black", label="depot")
    ax.set(title="Zone clusters (bubble size = orders)", xlabel="lng", ylabel="lat")
    ax.legend(fontsize=7); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "cluster_map.png"); plt.close(fig)


if __name__ == "__main__":
    main()