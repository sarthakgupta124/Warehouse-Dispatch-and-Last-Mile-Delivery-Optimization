"""
Central configuration. EVERY assumption of the project lives here.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


RAW_DIR = ROOT / "data" / "raw"
WORK_DIR = ROOT / "data" / "processed"
OUT_DIR = ROOT / "outputs"
FIG_DIR = OUT_DIR / "figures"
DB_PATH = WORK_DIR / "olist.db"
SQL_DIR = ROOT / "sql"
for directory in (WORK_DIR, OUT_DIR, FIG_DIR, OUT_DIR / "kpi", OUT_DIR / "powerbi"):
    directory.mkdir(parents=True, exist_ok=True)


RANDOM_SEED = 42


CITY = "sao paulo"
STATE = "SP"

# --------

PLANNING_WINDOW_DAYS = 7
WINDOW_MODE = "typical"     # "typical" = week closest to median volume, "peak" = busiest week
MAX_STOPS = 400

# # --------
DEPOT_LAT, DEPOT_LNG = -23.5258, -46.6676 #warehouse location

JITTER_M = 150
ROAD_FACTOR = 1.3
AVG_SPEED_KMH = 25.0

LAT_MIN, LAT_MAX = -24.0, -23.3
LNG_MIN, LNG_MAX = -47.0, -46.3

# --------
VEHICLE_CAPACITY_KG = 60
MAX_ROUTE_MIN = 480               # max route duration (driver shift) = 8 hours
SERVICE_MIN = 5                   # minutes spent at each customer
SLACK_MAX_MIN = 45                # max waiting allowed before a time window opens
COST_PER_KM = 12.0                # variable cost (energy + maintenance)
FIXED_COST_PER_VEHICLE = 900.0    # driver + vehicle per route
FAILED_DELIVERY_PENALTY = 3000.0  # cost of a stop that cannot be served (re-attempt + support)
VOLUMETRIC_DIVISOR = 5000         # cm3 per kg, standard courier volumetric weight

# --------
SLOTS = [(9 * 60, 13 * 60), (13 * 60, 17 * 60), (17 * 60, 21 * 60)]
SLOT_MIN_BUFFER_MIN = 60 
SLOT_MAX_LEAD_MIN = 240

# --------
WAVE_HOURS = [10,14,18] #[9, 13, 17, 21]best for low cost and min waiting time 16.29 avg cost per order
#[8,10,12,14,16,18] warehouse staging area or van dispatch bay has tight staging space
PACK_OPEN_HOURS = list(range(6, 20)) 
PACK_CAP_FACTOR = 1.25
OVERTIME_SHARE = 0.5 
WAVE_CAP_FACTOR = 0.6  
COST_WAIT_PER_ORDER_HOUR = 3.0   
COST_OVERTIME_PER_ORDER = 14.0    

# --------
# (OR-Tools)
TARGET_STOPS_PER_SUBAREA = 45     # K-Means splits each wave batch into sub-areas of ~this many stops
ROUTING_TIME_LIMIT_SEC = int(os.getenv("ROUTING_TIME_LIMIT_SEC", "20"))  # per batch