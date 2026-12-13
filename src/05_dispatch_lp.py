# STEP 5 - Warehouse dispatch planning with Linear Programming (PuLP).

# Question answered: "Given hourly order arrivals, limited packing capacity and a limited
# fleet, when should orders be packed and in which dispatch WAVES should vans leave so that
# customer waiting + overtime cost is minimal?"

# Model (steady-state daily cycle, 24 hourly periods, t-1 of hour 0 = hour 23):
#   a_t   arrivals (orders)                         -> data (pooled planning day)
#   base_t, ot_t  packed in regular / overtime      -> variables
#   q_t   orders waiting to be packed at end of t   -> variable
#   s_t   packed orders staged (waiting for a van)  -> variable
#   d_t   orders dispatched at the START of hour t  -> variable (only at wave hours)
#   q_t = q_{t-1} + a_t - base_t - ot_t
#   s_t = s_{t-1} + base_t + ot_t - d_t
#   base_t <= BASE_CAP (only in packing hours),  ot_t <= OT_CAP
#   d_t <= s_{t-1},  d_t <= WAVE_CAP,  d_t = 0 outside wave hours
#   minimise  COST_WAIT * sum(q_t + s_t)  +  COST_OT * sum(ot_t)

# Policies compared (same packing capacity and overtime option):
#   baseline  : ONE dispatch wave at the last wave hour (end-of-day batch)
#   optimized : WAVE_HOURS (e.g. 10:00, 14:00, 18:00)
# Sensitivity: packing capacity -20 % and -40 % (the classic "what if capacity drops?" interview question)

# Outputs: outputs/<mode>/powerbi/dispatch_hourly.csv, dispatch_summary.csv
#          data/processed/planning_orders.csv  (each order assigned to a wave)  -> used by step 6
#          figures/dispatch_*.png

import math
import numpy as np
import pandas as pd
import pulp
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
from common import select_planning_window
T = 24


def solve_dispatch(arrivals, wave_hours, base_cap, ot_cap, wave_cap):
    a = np.asarray(arrivals, dtype=float)
    prob = pulp.LpProblem("dispatch", pulp.LpMinimize)
    open_h = set(C.PACK_OPEN_HOURS)
    base = [pulp.LpVariable(f"base_{t}", lowBound=0, upBound=base_cap if t in open_h else 0) for t in range(T)]
    ot = [pulp.LpVariable(f"ot_{t}", lowBound=0, upBound=ot_cap if t in open_h else 0) for t in range(T)]
    q = [pulp.LpVariable(f"q_{t}", lowBound=0) for t in range(T)]
    s = [pulp.LpVariable(f"s_{t}", lowBound=0) for t in range(T)]
    d = [pulp.LpVariable(f"d_{t}", lowBound=0, upBound=wave_cap if t in wave_hours else 0) for t in range(T)]
    prob += (C.COST_WAIT_PER_ORDER_HOUR * pulp.lpSum(q[t] + s[t] for t in range(T))
             + C.COST_OVERTIME_PER_ORDER * pulp.lpSum(ot))
    for t in range(T):
        p = (t - 1) % T                      # previous hour (cyclic)
        prob += q[t] == q[p] + a[t] - base[t] - ot[t]
        prob += s[t] == s[p] + base[t] + ot[t] - d[t]
        prob += d[t] <= s[p]
    status = prob.solve(pulp.PULP_CBC_CMD(msg=0))
    if pulp.LpStatus[status] != "Optimal":
        raise RuntimeError(f"Dispatch LP not optimal: {pulp.LpStatus[status]}")
    v = lambda arr: np.array([x.value() for x in arr])
    return dict(base=v(base), ot=v(ot), q=v(q), s=v(s), d=v(d), obj=pulp.value(prob.objective))


def summarize(res, a, scenario, policy):
    n = a.sum()
    wait_oh = res["q"].sum() + res["s"].sum()
    return dict(
        scenario=scenario, policy=policy, daily_orders=int(n),
        avg_wait_hours=round(wait_oh / n, 2),
        peak_packing_backlog=round(res["q"].max(), 1),
        peak_staged_orders=round(res["s"].max(), 1),
        overtime_orders=round(res["ot"].sum(), 1),
        overtime_cost_inr=round(res["ot"].sum() * C.COST_OVERTIME_PER_ORDER, 0),
        waiting_cost_inr=round(wait_oh * C.COST_WAIT_PER_ORDER_HOUR, 0),
        total_cost_inr=round(res["obj"], 0),
        total_cost_per_order_inr=round(res["obj"] / n, 2),
        waves=int((res["d"] > 1e-6).sum()))


def largest_remainder(values, total):
    values = np.asarray(values, float)
    base = np.floor(values).astype(int)
    rem = total - base.sum()
    order = np.argsort(-(values - base))
    for i in order[:rem]:
        base[i] += 1
    return base


def main():
    sp = pd.read_csv(C.WORK_DIR / "sp_orders.csv")
    plan = select_planning_window(sp)
    start, end = plan.attrs["window"]
    N = len(plan)
    print(f"Planning day = pooled orders {start} to {end} ({C.WINDOW_MODE} window): {N} orders")
    plan["purchase_ts"] = pd.to_datetime(plan["order_purchase_timestamp"])
    a = np.bincount(plan["purchase_ts"].dt.hour, minlength=T).astype(float)   # hourly arrivals

    summaries, hourly = [], []
    for scen, cap_mult in [("base case", 1.0), ("packing capacity -20%", 0.8), ("packing capacity -40%", 0.6)]:
        base_cap = math.ceil(C.PACK_CAP_FACTOR * N / len(C.PACK_OPEN_HOURS) * cap_mult)
        ot_cap = math.ceil(C.OVERTIME_SHARE * base_cap)
        for policy, waves, wcap in [("baseline: single end-of-day wave", [max(C.WAVE_HOURS)], N),
                                    ("optimized: multi-wave LP", C.WAVE_HOURS, math.ceil(C.WAVE_CAP_FACTOR * N))]:
            res = solve_dispatch(a, waves, base_cap, ot_cap, wcap)
            summaries.append(summarize(res, a, scen, policy))
            for t in range(T):
                hourly.append(dict(scenario=scen, policy=policy, hour=t, arrivals=a[t],
                                   packed_regular=res["base"][t], packed_overtime=res["ot"][t],
                                   dispatched=res["d"][t], packing_backlog=res["q"][t], staged=res["s"][t]))
            if scen == "base case" and policy.startswith("optimized"):
                opt_res = res

    summ = pd.DataFrame(summaries)
    hr = pd.DataFrame(hourly).round(3)
    summ.to_csv(C.OUT_DIR / "powerbi" / "dispatch_summary.csv", index=False)
    hr.to_csv(C.OUT_DIR / "powerbi" / "dispatch_hourly.csv", index=False)
    print(summ.to_string(index=False))

    # ---- assign orders to waves (FIFO in cyclic order starting after the last wave) ----
    wave_hours = sorted(C.WAVE_HOURS)
    quotas = largest_remainder([opt_res["d"][h] for h in wave_hours], N)
    plan["purchase_ts"] = pd.to_datetime(plan["order_purchase_timestamp"])
    plan["arrival_hour"] = plan["purchase_ts"].dt.hour + plan["purchase_ts"].dt.minute / 60
    plan["fifo_key"] = (plan["arrival_hour"] - max(wave_hours)) % 24
    plan = plan.sort_values("fifo_key").reset_index(drop=True)
    wave_col = np.repeat(wave_hours, quotas)
    plan["wave_hour"] = wave_col
    plan.to_csv(C.WORK_DIR / "planning_orders.csv", index=False)
    print("Orders per wave:", dict(zip(wave_hours, quotas)))

    # ---- charts ----
    plt.rcParams.update({"figure.dpi": 110, "axes.grid": True, "grid.alpha": 0.3})
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
    for ax, pol in zip(axes, hr["policy"].unique()):
        h = hr[(hr.scenario == "base case") & (hr.policy == pol)]
        ax.bar(h["hour"], h["arrivals"], color="#cbd5e0", label="arrivals")
        ax.plot(h["hour"], h["packing_backlog"] + h["staged"], color="#c53030", marker="o", ms=3, label="orders waiting (pack + staged)")
        ax.step(h["hour"], h["dispatched"], where="mid", color="#2b6cb0", label="dispatched")
        ax.set(title=pol, xlabel="hour of day")
        ax.legend(fontsize=8)
    axes[0].set_ylabel("orders")
    fig.tight_layout(); fig.savefig(C.FIG_DIR / "dispatch_policy_comparison.png"); plt.close(fig)
if __name__ == "__main__":
    main()