# Warehouse Dispatch and Last-Mile Delivery Optimization

An end-to-end logistics analytics project that uses the Olist Brazilian e-commerce dataset to analyze São Paulo deliveries, optimize warehouse dispatch waves, plan last-mile routes, and export data for a Power BI dashboard.

## Objectives

- Measure order, freight, delay, and on-time delivery performance.
- Identify high-risk product categories, states, weekdays, and delivery zones.
- Segment São Paulo delivery zones with K-Means.
- Compare warehouse dispatch policies using PuLP linear programming.
- Optimize last-mile routes with Google OR-Tools.
- Export KPIs and fact tables for Power BI.

## Project Stack

- Python and pandas
- SQLite and SQL
- scikit-learn
- Matplotlib
- PuLP
- Google OR-Tools
- Power BI

## Repository Structure

```text
.
├── data/
│   ├── raw/                 # Downloaded Olist CSV files
│   └── processed/           # SQLite database and analysis tables
├── docs/                    # Supporting project documentation
├── outputs/
│   ├── figures/             # EDA and model charts
│   ├── kpi/                 # SQL KPI exports
│   ├── powerbi/             # Power BI fact and dimension tables
│   └── other/               # Dispatch and route comparison outputs
├── sql/
│   ├── 02_kpi_queries.sql
│   └── 03_build_analysis_table.sql
├── src/
│   ├── 01_load_to_sqlite.py
│   ├── 02_run_kpis.py
│   ├── 03_build_and_eda.py
│   ├── 04_zone_clustering.py
│   ├── 05_dispatch_lp.py
│   ├── 05_dispatch_milp.py
│   ├── 06_routing_ortools.py
│   ├── 07_export_powerbi.py
│   ├── common.py
│   └── config.py
├── all_steps.py
├── requirements.txt
└── Step_by_Step_Build_Guide.md
```

## Setup

Python 3.11 or 3.12 is recommended.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Download the Olist Brazilian E-Commerce dataset from Kaggle and place these six files in `data/raw/`:

- `olist_orders_dataset.csv`
- `olist_order_items_dataset.csv`
- `olist_customers_dataset.csv`
- `olist_products_dataset.csv`
- `olist_sellers_dataset.csv`
- `olist_geolocation_dataset.csv`

## Run the Pipeline

Run every step in order:

```powershell
python src\01_load_to_sqlite.py
python src\02_run_kpis.py
python src\03_build_and_eda.py
python src\04_zone_clustering.py
python src\05_dispatch_lp.py
python src\06_routing_ortools.py
python src\07_export_powerbi.py
```

An alternative LP/MILP dispatch experiment is available:

```powershell
python src\05_dispatch_milp.py
```

The main dispatcher script is `05_dispatch_lp.py`; the MILP script writes separate experiment outputs under `outputs/other/`.

All assumptions and tunable parameters are centralized in [`src/config.py`](src/config.py). Re-run the affected downstream steps after changing them.

## Methodology

### Data and SQL

The raw CSV files are loaded into SQLite. SQL joins, aggregations, and derived delivery metrics support the KPI and analysis tables.

### Zone Segmentation

K-Means groups São Paulo delivery zones using order volume, delay, freight, route distance, and other analysis features. Zone clusters are used to understand operational patterns; they are not the routing method.

### Warehouse Dispatch

PuLP schedules packing and dispatch across configured warehouse waves under packing, overtime, staged-order, and fleet limits. Results compare a baseline dispatch policy against an optimized multi-wave policy.

### Last-Mile Routing

Google OR-Tools plans capacity-constrained routes with vehicle shift limits, service time, delivery windows, and depot returns. A nearest-neighbour policy provides the baseline for comparison.

### Power BI

The export step creates fact and dimension tables plus KPI summaries in `outputs/powerbi/`. Import these CSV files into a Power BI model and connect the zone cluster dimension to the order fact table.

## Important Data Labels

- **Actual:** calculated directly from the Olist dataset.
- **Simulated:** derived from assumptions in `src/config.py`, such as warehouse location, vehicle capacity, costs, route speeds, delivery windows, and packing capacity.

The Olist dataset contains historical delivery information but does not provide realistic route constraints or warehouse operations. Simulated values should be clearly labeled as assumptions in reports and interviews.

## Outputs

The pipeline produces:

- Delay and delivery analysis charts
- Zone cluster profiles and maps
- Dispatch policy comparisons
- Route and cost comparisons
- KPI CSV files
- Power BI-ready tables

Generated databases and files under `data/processed/` and `outputs/` are ignored by Git.

## Notes

- Keep raw Kaggle files out of source control.
- Do not commit API keys or credentials.
- The build guide in [`Step_by_Step_Build_Guide.md`](Step_by_Step_Build_Guide.md) explains the project step by step.