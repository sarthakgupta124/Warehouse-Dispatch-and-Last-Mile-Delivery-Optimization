#shared helpers
import math
import numpy as np
import pandas as pd
from . import config as C


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lng2) - np.radians(lng1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def road_distance_matrix_km(lats, lngs):
    lats = np.asarray(lats, dtype=float)
    lngs = np.asarray(lngs, dtype=float)
    d = haversine_km(lats[:, None], lngs[:, None], lats[None, :], lngs[None, :])
    return d * C.ROAD_FACTOR


def travel_time_matrix_min(dist_km):
    return dist_km / C.AVG_SPEED_KMH * 60.0


def select_planning_window(orders: pd.DataFrame) -> pd.DataFrame:
    o = orders.copy()
    o["purchase_ts"] = pd.to_datetime(o["order_purchase_timestamp"])
    o["date"] = o["purchase_ts"].dt.normalize()
    daily = o.groupby("date").size()
    full_idx = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(full_idx, fill_value=0)
    roll = daily.rolling(C.PLANNING_WINDOW_DAYS).sum().dropna()
    roll = roll[roll > 0]
    if C.WINDOW_MODE == "peak":
        end = roll.idxmax()
    else:
        med = roll.median()
        end = (roll - med).abs().idxmin()
    start = end - pd.Timedelta(days=C.PLANNING_WINDOW_DAYS - 1)
    sel = o[(o["date"] >= start) & (o["date"] <= end)].copy()
    if len(sel) > C.MAX_STOPS:
        sel = sel.sample(C.MAX_STOPS, random_state=C.RANDOM_SEED)
    sel.attrs["window"] = (start.date(), end.date())
    return sel.reset_index(drop=True)


def fmt_inr(x):
    return f"INR {x:,.0f}"