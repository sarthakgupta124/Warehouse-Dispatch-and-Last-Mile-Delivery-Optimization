# STEP 5 - Warehouse dispatch planning with Linear Programming / MILP (PuLP).

# Question answered: "Given hourly order arrivals, limited packing capacity and a limited
# fleet, when should orders be packed and in which dispatch WAVES should vans leave so that
# customer waiting + overtime cost is minimal?"

# Model (steady-state daily cycle, 24 hourly periods, t-1 of hour 0 = hour 23):
#   a_t   arrivals (orders)                         -> data (pooled planning day)
#   base_t, ot_t  packed in regular / overtime      -> variables
#   q_t   orders waiting to be packed at end of t   -> variable
#   s_t   packed orders staged (waiting for a van)  -> variable
#   d_t   orders dispatched at the START of hour t  -> variable (only at wave hours)
#   y_t   binary wave indicator (1 if wave at t)    -> MILP variable (restricted to 7..17)
#   q_t = q_{t-1} + a_t - base_t - ot_t
#   s_t = s_{t-1} + base_t + ot_t - d_t
#   base_t <= BASE_CAP (only in packing hours),  ot_t <= OT_CAP
#   d_t <= s_{t-1},  d_t <= WAVE_CAP,  d_t = 0 outside wave hours
#   LP minimise   COST_WAIT * sum(q_t + s_t)  +  COST_OT * sum(ot_t)
#   MILP minimise COST_WAIT * sum(q_t + s_t)  +  COST_OT * sum(ot_t)  +  COST_WAVE * sum(y_t)

# Policies compared (same packing capacity and overtime option):
#   baseline  : ONE dispatch wave at the last allowed hour in 7..17 (17:00)
#   optimized : MILP selects optimal wave hours & count within [7..17] (with optional fixed wave cost)
# Sensitivity: packing capacity -20 % and -40 %

# Test outputs (single folder for easy one-click cleanup during testing):
#   <OUT_DIR>/other/dispatch_summary_milp.csv
#   <OUT_DIR>/other/dispatch_hourly_milp.csv
#   <OUT_DIR>/other/planning_orders_milp.csv
#   <OUT_DIR>/other/dispatch_comparison_milp.png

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
ALLOWED_WAVE_HOURS = tuple(range(7, 18))  # 7..17 inclusive (no night waves)
COST_PER_WAVE = getattr(C, "COST_WAVE_PER_DISPATCH", 100.0)
MIN_WAVES = getattr(C, "MIN_WAVES", 1)
MAX_WAVES = getattr(C, "MAX_WAVES", 6)
MIN_WAVE_GAP_HOURS = getattr(C, "MIN_WAVE_GAP_HOURS", 2)


def solve_dispatch(arrivals, wave_hours, base_cap, ot_cap, wave_cap):
    a = np.asarray(arrivals, dtype=float)
    prob = pulp.LpProblem("dispatch", pulp.LpMinimize)
    open_h = set(C.PACK_OPEN_HOURS)
    wave_h = set(wave_hours)
    base = [pulp.LpVariable(f"base_{t}", lowBound=0, upBound=base_cap if t in open_h else 0) for t in range(T)]
    ot = [pulp.LpVariable(f"ot_{t}", lowBound=0, upBound=ot_cap if t in open_h else 0) for t in range(T)]
    q = [pulp.LpVariable(f"q_{t}", lowBound=0) for t in range(T)]
    s = [pulp.LpVariable(f"s_{t}", lowBound=0) for t in range(T)]
    d = [pulp.LpVariable(f"d_{t}", lowBound=0, upBound=wave_cap if t in wave_h else 0) for t in range(T)]
    prob += (
        C.COST_WAIT_PER_ORDER_HOUR * pulp.lpSum(q[t] + s[t] for t in range(T))
        + C.COST_OVERTIME_PER_ORDER * pulp.lpSum(ot)
    )
    for t in range(T):
        p = (t - 1) % T  # previous hour (cyclic)
        prob += q[t] == q[p] + a[t] - base[t] - ot[t]
        prob += s[t] == s[p] + base[t] + ot[t] - d[t]
        prob += d[t] <= s[p]
    status = prob.solve(pulp.PULP_CBC_CMD(msg=0))
    if pulp.LpStatus[status] != "Optimal":
        raise RuntimeError(f"Dispatch LP not optimal: {pulp.LpStatus[status]}")
    v = lambda arr: np.array([x.value() for x in arr])
    return dict(base=v(base), ot=v(ot), q=v(q), s=v(s), d=v(d), obj=pulp.value(prob.objective))


def solve_dispatch_milp(
    arrivals,
    base_cap,
    ot_cap,
    wave_cap,
    cost_per_wave=COST_PER_WAVE,
    allowed_wave_hours=ALLOWED_WAVE_HOURS,
    min_waves=MIN_WAVES,
    max_waves=MAX_WAVES,
    min_gap_hours=MIN_WAVE_GAP_HOURS,
):
    a = np.asarray(arrivals, dtype=float)
    prob = pulp.LpProblem("dispatch_milp", pulp.LpMinimize)
    open_h = set(C.PACK_OPEN_HOURS)
    allowed_h = set(allowed_wave_hours)

    base = [pulp.LpVariable(f"base_{t}", lowBound=0, upBound=base_cap if t in open_h else 0) for t in range(T)]
    ot = [pulp.LpVariable(f"ot_{t}", lowBound=0, upBound=ot_cap if t in open_h else 0) for t in range(T)]
    q = [pulp.LpVariable(f"q_{t}", lowBound=0) for t in range(T)]
    s = [pulp.LpVariable(f"s_{t}", lowBound=0) for t in range(T)]
    d = [pulp.LpVariable(f"d_{t}", lowBound=0) for t in range(T)]
    y = [pulp.LpVariable(f"y_{t}", cat="Binary", upBound=1 if t in allowed_h else 0) for t in range(T)]

    prob += (
        C.COST_WAIT_PER_ORDER_HOUR * pulp.lpSum(q[t] + s[t] for t in range(T))
        + C.COST_OVERTIME_PER_ORDER * pulp.lpSum(ot)
        + cost_per_wave * pulp.lpSum(y)
    )

    for t in range(T):
        p = (t - 1) % T  # previous hour (cyclic)
        prob += q[t] == q[p] + a[t] - base[t] - ot[t]
        prob += s[t] == s[p] + base[t] + ot[t] - d[t]
        prob += d[t] <= s[p]
        prob += d[t] <= wave_cap * y[t]

    prob += pulp.lpSum(y) >= min_waves
    prob += pulp.lpSum(y) <= max_waves

    if min_gap_hours > 1:
        for t in range(T):
            prob += pulp.lpSum(y[(t + k) % T] for k in range(min_gap_hours)) <= 1

    status = prob.solve(pulp.PULP_CBC_CMD(msg=0))
    if pulp.LpStatus[status] != "Optimal":
        raise RuntimeError(f"Dispatch MILP not optimal: {pulp.LpStatus[status]}")

    v = lambda arr: np.array([x.value() for x in arr])
    y_val = v(y)
    chosen_wave_hours = sorted([t for t in range(T) if y_val[t] > 0.5])

    return dict(
        base=v(base),
        ot=v(ot),
        q=v(q),
        s=v(s),
        d=v(d),
        y=y_val,
        wave_hours=chosen_wave_hours,
        num_waves=len(chosen_wave_hours),
        obj=pulp.value(prob.objective),
    )


def summarize(res, a, scenario, policy):
    n = a.sum()
    wait_oh = res["q"].sum() + res["s"].sum()
    return dict(
        scenario=scenario,
        policy=policy,
        daily_orders=int(n),
        avg_wait_hours=round(wait_oh / n, 2),
        peak_packing_backlog=round(res["q"].max(), 1),
        peak_staged_orders=round(res["s"].max(), 1),
        overtime_orders=round(res["ot"].sum(), 1),
        overtime_cost_inr=round(res["ot"].sum() * C.COST_OVERTIME_PER_ORDER, 0),
        waiting_cost_inr=round(wait_oh * C.COST_WAIT_PER_ORDER_HOUR, 0),
        total_cost_inr=round(res["obj"], 0),
        total_cost_per_order_inr=round(res["obj"] / n, 2),
        waves=int((res["d"] > 1e-6).sum()),
    )


def largest_remainder(values, total):
    values = np.asarray(values, float)
    base = np.floor(values).astype(int)
    rem = total - base.sum()
    order = np.argsort(-(values - base))
    for i in order[:rem]:
        base[i] += 1
    return base


def main():
    # ---- single test folder for easy one-click deletion ----
    test_dir = C.OUT_DIR / "other"
    test_dir.mkdir(parents=True, exist_ok=True)

    summary_file = test_dir / "dispatch_summary_milp.csv"
    hourly_file = test_dir / "dispatch_hourly_milp.csv"
    orders_file = test_dir / "planning_orders_milp.csv"
    comparison_file = test_dir / "dispatch_comparison_milp.png"

    sp = pd.read_csv(C.WORK_DIR / "sp_orders.csv")
    plan = select_planning_window(sp)
    start, end = plan.attrs["window"]
    N = len(plan)
    print(f"Planning day = pooled orders {start} to {end} ({C.WINDOW_MODE} window): {N} orders")
    plan["purchase_ts"] = pd.to_datetime(plan["order_purchase_timestamp"])
    a = np.bincount(plan["purchase_ts"].dt.hour, minlength=T).astype(float)

    baseline_last_hour = max(ALLOWED_WAVE_HOURS)  # 17:00
    summaries, hourly = [], []
    opt_res = None

    for scen, cap_mult in [
        ("base case", 1.0),
        ("packing capacity -20%", 0.8),
        ("packing capacity -40%", 0.6),
    ]:
        base_cap = math.ceil(C.PACK_CAP_FACTOR * N / len(C.PACK_OPEN_HOURS) * cap_mult)
        ot_cap = math.ceil(C.OVERTIME_SHARE * base_cap)
        for policy, mode_type in [
            ("baseline: single end-of-day wave (17h)", "baseline"),
            ("optimized: MILP waves (7..17h)", "milp"),
        ]:
            if mode_type == "baseline":
                res = solve_dispatch(a, [baseline_last_hour], base_cap, ot_cap, N)
            else:
                res = solve_dispatch_milp(
                    a,
                    base_cap=base_cap,
                    ot_cap=ot_cap,
                    wave_cap=math.ceil(C.WAVE_CAP_FACTOR * N),
                    cost_per_wave=COST_PER_WAVE,
                    allowed_wave_hours=ALLOWED_WAVE_HOURS,
                    min_waves=MIN_WAVES,
                    max_waves=MAX_WAVES,
                    min_gap_hours=MIN_WAVE_GAP_HOURS,
                )

            summaries.append(summarize(res, a, scen, policy))
            for t in range(T):
                hourly.append(
                    dict(
                        scenario=scen,
                        policy=policy,
                        hour=t,
                        arrivals=a[t],
                        packed_regular=res["base"][t],
                        packed_overtime=res["ot"][t],
                        dispatched=res["d"][t],
                        packing_backlog=res["q"][t],
                        staged=res["s"][t],
                    )
                )
            if scen == "base case" and mode_type == "milp":
                opt_res = res

    summ = pd.DataFrame(summaries)
    hr = pd.DataFrame(hourly).round(3)

    summ.to_csv(summary_file, index=False)
    hr.to_csv(hourly_file, index=False)
    print(summ.to_string(index=False))

    # ---- assign orders to MILP-selected waves (FIFO in cyclic order starting after the last wave) ----
    wave_hours = sorted(opt_res["wave_hours"])
    quotas = largest_remainder([opt_res["d"][h] for h in wave_hours], N)
    plan["purchase_ts"] = pd.to_datetime(plan["order_purchase_timestamp"])
    plan["arrival_hour"] = plan["purchase_ts"].dt.hour + plan["purchase_ts"].dt.minute / 60
    plan["fifo_key"] = (plan["arrival_hour"] - max(wave_hours)) % 24
    plan = plan.sort_values("fifo_key").reset_index(drop=True)
    plan["wave_hour"] = np.repeat(wave_hours, quotas)
    plan.to_csv(orders_file, index=False)
    print("MILP chosen wave hours (7..17):", wave_hours)
    print("Orders per wave:", dict(zip(wave_hours, quotas)))

    # ---- comparison chart ----
    plt.rcParams.update({"figure.dpi": 110, "axes.grid": True, "grid.alpha": 0.3})
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
    for ax, pol in zip(axes, hr["policy"].unique()):
        h = hr[(hr.scenario == "base case") & (hr.policy == pol)]
        ax.bar(h["hour"], h["arrivals"], color="#cbd5e0", label="arrivals")
        ax.plot(
            h["hour"],
            h["packing_backlog"] + h["staged"],
            color="#c53030",
            marker="o",
            ms=3,
            label="orders waiting (pack + staged)",
        )
        ax.step(h["hour"], h["dispatched"], where="mid", color="#2b6cb0", label="dispatched")
        ax.set(title=pol, xlabel="hour of day")
        ax.legend(fontsize=8)
    axes[0].set_ylabel("orders")
    fig.tight_layout()
    fig.savefig(comparison_file)
    plt.close(fig)

    print("All test files saved to:", test_dir)


if __name__ == "__main__":
    main()