import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
import config as C
from common import road_distance_matrix_km, travel_time_matrix_min

CAP_G = int(C.VEHICLE_CAPACITY_KG * 1000)

# --------------------------------------------------------------------------
# 1. Data preparation
# --------------------------------------------------------------------------
def assign_slots(plan: pd.DataFrame) -> pd.DataFrame:
    """SIMULATED customer slot, chosen among slots that are still feasible when the van leaves."""
    rng = np.random.default_rng(C.RANDOM_SEED)
    lo, hi = [], []
    for w in plan["wave_hour"]:
        t0 = int(w) * 60
        elig = [(s, e) for s, e in C.SLOTS if e >= t0 + C.SLOT_MIN_BUFFER_MIN and s <= t0 + C.SLOT_MAX_LEAD_MIN]
        s, e = elig[rng.integers(len(elig))] if elig else C.SLOTS[-1]
        lo.append(s); hi.append(e)
    plan["slot_start_min"], plan["slot_end_min"] = lo, hi
    return plan


def split_subareas(plan: pd.DataFrame) -> pd.DataFrame:
    """K-Means on coordinates inside each wave -> sub-area id (keeps problems small)."""
    plan["subarea"] = 0
    for w, g in plan.groupby("wave_hour"):
        k = max(1, math.ceil(len(g) / C.TARGET_STOPS_PER_SUBAREA))
        if k > 1:
            lab = KMeans(n_clusters=k, n_init=10, random_state=C.RANDOM_SEED).fit_predict(g[["lat", "lng"]])
            plan.loc[g.index, "subarea"] = lab
    plan["batch_id"] = "W" + plan["wave_hour"].astype(int).astype(str).str.zfill(2) + "-A" + plan["subarea"].astype(str)
    return plan


def build_batch(g: pd.DataFrame, wave_hour: int):
    """Matrices for one batch. Node 0 = depot, nodes 1..n = stops."""
    lats = np.r_[C.DEPOT_LAT, g["lat"].to_numpy()]
    lngs = np.r_[C.DEPOT_LNG, g["lng"].to_numpy()]
    dist = road_distance_matrix_km(lats, lngs)                       # km
    tmin = np.ceil(travel_time_matrix_min(dist)).astype(int)         # whole minutes
    t0 = wave_hour * 60
    lo = np.r_[0, np.maximum(0, g["slot_start_min"].to_numpy() - t0)].astype(int)   # relative to departure
    hi = np.r_[0, g["slot_end_min"].to_numpy() - t0].astype(int)
    service = np.r_[0, np.full(len(g), C.SERVICE_MIN)].astype(int)
    demand = np.r_[0, np.round(g["chargeable_kg"].to_numpy() * 1000)].astype(int)
    return dict(dist=dist, tmin=tmin, lo=lo, hi=hi, service=service, demand=demand,
                lats=lats, lngs=lngs, n=len(g))


def infeasible_alone(b):
    """Stops that no vehicle could ever serve (too heavy / window unreachable / shift too short)."""
    bad = []
    for j in range(1, b["n"] + 1):
        earliest = max(b["lo"][j], b["tmin"][0][j])
        ok = (b["demand"][j] <= CAP_G and earliest <= b["hi"][j]
              and b["tmin"][0][j] + b["service"][j] + b["tmin"][j][0] <= C.MAX_ROUTE_MIN)
        if not ok:
            bad.append(j)
    return set(bad)

# --------------------------------------------------------------------------
# 2. OR-Tools solver
# --------------------------------------------------------------------------
def solve_ortools(b, feasible_nodes, n_vehicles, time_limit):
    N = b["n"] + 1
    manager = pywrapcp.RoutingIndexManager(N, n_vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)

    # cost = distance cost (INR x100 to stay integer)
    def cost_cb(i, j):
        a, c = manager.IndexToNode(i), manager.IndexToNode(j)
        return int(round(b["dist"][a][c] * C.COST_PER_KM * 100))
    cost_idx = routing.RegisterTransitCallback(cost_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(cost_idx)
    routing.SetFixedCostOfAllVehicles(int(C.FIXED_COST_PER_VEHICLE * 100))

    # capacity dimension
    def dem_cb(i):
        return int(b["demand"][manager.IndexToNode(i)])
    dem_idx = routing.RegisterUnaryTransitCallback(dem_cb)
    routing.AddDimensionWithVehicleCapacity(dem_idx, 0, [CAP_G] * n_vehicles, True, "Capacity")

    # time dimension (travel + service at the origin node); end cumul <= MAX_ROUTE_MIN = max route duration
    def time_cb(i, j):
        a, c = manager.IndexToNode(i), manager.IndexToNode(j)
        return int(b["tmin"][a][c] + b["service"][a])
    time_idx = routing.RegisterTransitCallback(time_cb)
    horizon = int(b["hi"][1:].max() + C.MAX_ROUTE_MIN) if b["n"] else C.MAX_ROUTE_MIN
    # vans may leave any time after the wave release time -> start cumul is NOT fixed to zero
    routing.AddDimension(time_idx, C.SLACK_MAX_MIN, horizon, False, "Time")
    time_dim = routing.GetDimensionOrDie("Time")
    for v in range(n_vehicles):   # MAX ROUTE DURATION = return time - departure time
        routing.solver().Add(time_dim.CumulVar(routing.End(v)) - time_dim.CumulVar(routing.Start(v)) <= C.MAX_ROUTE_MIN)
        routing.AddVariableMaximizedByFinalizer(time_dim.CumulVar(routing.Start(v)))   # leave as late as possible (no idle at depot)
    for node in range(1, N):
        if node in feasible_nodes:
            time_dim.CumulVar(manager.NodeToIndex(node)).SetRange(int(b["lo"][node]), int(b["hi"][node]))

    # every stop may be dropped, at a penalty (failed delivery)
    penalty = int(C.FAILED_DELIVERY_PENALTY * 100)
    for node in range(1, N):
        routing.AddDisjunction([manager.NodeToIndex(node)], penalty)
    # stops that are infeasible by construction are simply not allowed to be visited
    for node in range(1, N):
        if node not in feasible_nodes:
            routing.solver().Add(routing.ActiveVar(manager.NodeToIndex(node)) == 0)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromSeconds(int(time_limit))
    sol = routing.SolveWithParameters(params)
    if sol is None:
        return [], set(range(1, N))

    routes, served = [], set()
    for v in range(n_vehicles):
        idx = routing.Start(v)
        t_start = sol.Min(time_dim.CumulVar(idx))
        seq, times = [], []
        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            if node != 0:
                seq.append(node)
                times.append(sol.Min(time_dim.CumulVar(idx)))
            idx = sol.Value(routing.NextVar(idx))
        if seq:
            routes.append(dict(seq=seq, times=times, start=t_start, end=sol.Min(time_dim.CumulVar(idx))))
            served.update(seq)
    return routes, set(range(1, N)) - served

### 6.3 The baseline (nearest neighbour)

# --------------------------------------------------------------------------
# 3. Nearest-neighbour baseline (same constraints, no optimisation)
# --------------------------------------------------------------------------
def solve_nearest_neighbour(b, feasible_nodes, n_vehicles):
    """Greedy: a van leaves just in time for its first stop, then always drives to the nearest
    stop that still satisfies capacity, time window, max waiting and max route duration."""
    unserved = set(feasible_nodes)
    routes = []
    for _ in range(n_vehicles):
        if not unserved:
            break
        loc, t, load, seq, times, r_start = 0, 0, 0, [], [], 0
        while True:
            best, best_d, best_start = None, 1e18, None
            for j in unserved:
                if load + b["demand"][j] > CAP_G:
                    continue
                if not seq:
                    start_j = max(b["tmin"][0][j], b["lo"][j]); dep = start_j - b["tmin"][0][j]
                else:
                    arrive = t + b["tmin"][loc][j]
                    wait = max(0, b["lo"][j] - arrive)
                    if wait > C.SLACK_MAX_MIN:
                        continue
                    start_j = arrive + wait; dep = r_start
                if start_j > b["hi"][j]:
                    continue
                if start_j + b["service"][j] + b["tmin"][j][0] - dep > C.MAX_ROUTE_MIN:
                    continue
                if b["dist"][loc][j] < best_d:
                    best, best_d, best_start = j, b["dist"][loc][j], (start_j, dep)
            if best is None:
                break
            start_j, dep = best_start
            if not seq:
                r_start = dep
            seq.append(best); times.append(start_j)
            load += b["demand"][best]
            t = start_j + b["service"][best]
            loc = best
            unserved.discard(best)
        if not seq:
            break
        routes.append(dict(seq=seq, times=times, start=r_start, end=t + b["tmin"][loc][0]))
    failed = set(range(1, b["n"] + 1)) - {j for r in routes for j in r["seq"]}
    return routes, failed
### 6.4 Metrics
# --------------------------------------------------------------------------
# 4. Metrics
# --------------------------------------------------------------------------
def route_km(b, seq):
    path = [0] + list(seq) + [0]
    return float(sum(b["dist"][path[i]][path[i + 1]] for i in range(len(path) - 1)))


def batch_metrics(b, routes, failed):
    n = b["n"]
    km = sum(route_km(b, r["seq"]) for r in routes)
    veh = len(routes)
    op_cost = veh * C.FIXED_COST_PER_VEHICLE + km * C.COST_PER_KM
    pen = len(failed) * C.FAILED_DELIVERY_PENALTY
    delivered = n - len(failed)
    load_u = [sum(b["demand"][j] for j in r["seq"]) / CAP_G for r in routes]
    time_u = [(r["end"] - r["start"]) / C.MAX_ROUTE_MIN for r in routes]
    return dict(stops=n, delivered=delivered, failed=len(failed), vehicles=veh, distance_km=km,
                operating_cost=op_cost, failure_penalty=pen, total_cost=op_cost + pen,
                avg_load_util=float(np.mean(load_u)) if load_u else 0.0,
                avg_time_util=float(np.mean(time_u)) if time_u else 0.0)


def clock(rel_min, wave_hour):
    m = int(wave_hour * 60 + rel_min)
    return f"{m // 60:02d}:{m % 60:02d}"

### 6.5 Main: run every batch, compare, save outputs
# --------------------------------------------------------------------------
# 5. Main
# --------------------------------------------------------------------------
def main():
    plan = pd.read_csv(C.WORK_DIR / "planning_orders.csv")
    plan = split_subareas(assign_slots(plan))
    print(f"{len(plan)} stops, batches: {plan.groupby('batch_id').size().to_dict()}")

    batch_rows, stop_rows = [], []
    store = {}
    for bid, g in plan.groupby("batch_id"):
        g = g.reset_index(drop=True)
        wave = int(g["wave_hour"].iloc[0])
        b = build_batch(g, wave)
        bad = infeasible_alone(b)
        feasible = set(range(1, b["n"] + 1)) - bad
        V = min(b["n"], math.ceil(b["n"] / 2) + 2)   # generous fleet: both policies may use up to V vehicles
        print(f"  {bid}: {b['n']} stops, {len(bad)} infeasible alone, up to {V} vehicles ...", end=" ", flush=True)

        r_opt, f_opt = solve_ortools(b, feasible, V, C.ROUTING_TIME_LIMIT_SEC)
        r_nn, f_nn = solve_nearest_neighbour(b, feasible, V)
        f_opt |= bad; f_nn |= bad
        for pol, routes, failed in [("OR-Tools optimized", r_opt, f_opt), ("Nearest-neighbour baseline", r_nn, f_nn)]:
            m = batch_metrics(b, routes, failed)
            batch_rows.append(dict(batch_id=bid, wave_hour=wave, policy=pol, **m))
            depot_row = dict(policy=pol, batch_id=bid, wave_hour=wave, order_id="DEPOT", lat=C.DEPOT_LAT, lng=C.DEPOT_LNG)
            for r_i, r in enumerate(routes, 1):
                rid = f"{bid}-V{r_i}"
                stop_rows.append(dict(depot_row, route_id=rid, sequence=0, status="depot", arrival_clock=clock(r["start"], wave)))
                for k, (node, tm) in enumerate(zip(r["seq"], r["times"]), 1):
                    row = g.iloc[node - 1]
                    stop_rows.append(dict(policy=pol, batch_id=bid, wave_hour=wave, route_id=rid, sequence=k,
                                          order_id=row["order_id"], lat=row["lat"], lng=row["lng"], status="delivered",
                                          arrival_clock=clock(tm, wave), load_kg=round(row["chargeable_kg"], 2),
                                          slot=f"{row['slot_start_min']//60:02d}:00-{row['slot_end_min']//60:02d}:00"))
                stop_rows.append(dict(depot_row, route_id=rid, sequence=len(r["seq"]) + 1, status="depot",
                                      arrival_clock=clock(r["end"], wave)))
            for node in failed:
                row = g.iloc[node - 1]
                stop_rows.append(dict(policy=pol, batch_id=bid, wave_hour=wave, route_id="FAILED", sequence=0,
                                      order_id=row["order_id"], lat=row["lat"], lng=row["lng"], status="failed",
                                      load_kg=round(row["chargeable_kg"], 2),
                                      slot=f"{row['slot_start_min']//60:02d}:00-{row['slot_end_min']//60:02d}:00"))
        store[bid] = (g, b, r_opt, r_nn)
        o = next(x for x in batch_rows[::-1] if x["batch_id"] == bid and x["policy"].startswith("OR"))
        n_ = next(x for x in batch_rows[::-1] if x["batch_id"] == bid and x["policy"].startswith("Near"))
        print(f"cost/delivered: baseline {n_['total_cost']/max(1,n_['delivered']):.0f} -> OR-Tools {o['total_cost']/max(1,o['delivered']):.0f}")

    batches = pd.DataFrame(batch_rows)
    stops = pd.DataFrame(stop_rows)

    # ---- overall summary per policy ----
    agg = batches.groupby("policy").agg(
        stops=("stops", "sum"), delivered=("delivered", "sum"), failed=("failed", "sum"),
        vehicles=("vehicles", "sum"), distance_km=("distance_km", "sum"),
        operating_cost=("operating_cost", "sum"), failure_penalty=("failure_penalty", "sum"),
        total_cost=("total_cost", "sum")).reset_index()
    w = batches.assign(lu=batches.avg_load_util * batches.vehicles, tu=batches.avg_time_util * batches.vehicles)
    util = w.groupby("policy")[["lu", "tu", "vehicles"]].sum()
    agg["avg_load_utilization_pct"] = (agg["policy"].map(util.lu / util.vehicles) * 100).round(1).values
    agg["avg_time_utilization_pct"] = (agg["policy"].map(util.tu / util.vehicles) * 100).round(1).values
    agg["service_level_pct"] = (100 * agg["delivered"] / agg["stops"]).round(1)
    agg["operating_cost_per_delivered"] = (agg["operating_cost"] / agg["delivered"]).round(2)
    agg["total_cost_per_order"] = (agg["total_cost"] / agg["stops"]).round(2)
    agg["km_per_delivered"] = (agg["distance_km"] / agg["delivered"]).round(2)
    agg = agg.round(2)

    batches.round(3).to_csv(C.OUT_DIR / "powerbi" / "routing_batches.csv", index=False)
    stops.to_csv(C.OUT_DIR / "powerbi" / "route_stops.csv", index=False)
    agg.to_csv(C.OUT_DIR / "powerbi" / "routing_summary.csv", index=False)
    print("\n" + agg.T.to_string(header=False))

    base = agg[agg.policy.str.startswith("Near")].iloc[0]
    opt = agg[agg.policy.str.startswith("OR")].iloc[0]
    imp = pd.Series({
        "cost_per_order_reduction_pct": 100 * (base.total_cost_per_order - opt.total_cost_per_order) / base.total_cost_per_order,
        "operating_cost_per_delivered_reduction_pct": 100 * (base.operating_cost_per_delivered - opt.operating_cost_per_delivered) / base.operating_cost_per_delivered,
        "distance_reduction_pct": 100 * (base.distance_km - opt.distance_km) / base.distance_km,
        "vehicle_reduction_pct": 100 * (base.vehicles - opt.vehicles) / base.vehicles,
        "service_level_gain_pts": opt.service_level_pct - base.service_level_pct}).round(1)
    imp.to_csv(C.OUT_DIR / "powerbi" / "routing_improvement.csv", header=["value"], index_label="metric")
    print("\nImprovement OR-Tools vs baseline:\n" + imp.to_string())

    # ---- chart: biggest batch, baseline vs optimized ----
    bid = max(store, key=lambda k: store[k][1]["n"])
    g, b, r_opt, r_nn = store[bid]
    fig, axes = plt.subplots(1, 2, figsize=(13, 6), sharex=True, sharey=True)
    for ax, (ttl, routes) in zip(axes, [("Nearest-neighbour baseline", r_nn), ("OR-Tools optimized", r_opt)]):
        cmap = plt.get_cmap("tab10")
        for i, r in enumerate(routes):
            path = [0] + r["seq"] + [0]
            ax.plot(b["lngs"][path], b["lats"][path], "-o", ms=3, lw=1.2, color=cmap(i % 10))
        ax.scatter([C.DEPOT_LNG], [C.DEPOT_LAT], marker="*", s=300, c="black", zorder=5)
        km = sum(route_km(b, r["seq"]) for r in routes)
        ax.set(title=f"{ttl}\n{len(routes)} vehicles, {km:.0f} km", xlabel="lng", ylabel="lat"); ax.grid(alpha=0.3)
    fig.suptitle(f"Batch {bid}: {b['n']} stops", y=1.0)
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "routes_baseline_vs_optimized.png"); plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8))
    for ax, col, ttl in zip(axes, ["distance_km", "vehicles", "total_cost"], ["Distance (km)", "Vehicles used", "Total cost incl. failures (INR)"]):
        ax.bar(agg["policy"].str.replace(" ", "\n", n=1), agg[col], color=["#2b6cb0", "#a0aec0"] if agg.policy.iloc[0].startswith("OR") else ["#a0aec0", "#2b6cb0"])
        ax.set_title(ttl); ax.grid(alpha=0.3, axis="y")
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "routing_kpi_comparison.png"); plt.close(fig)


if __name__ == "__main__":
    main()