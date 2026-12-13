import sqlite3
import pandas as pd
import config as C

TABLES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
}


def main():
    missing = [f for f in TABLES.values() if not (C.RAW_DIR / f).exists()]
    if missing:
        raise SystemExit(
            f"Missing files in {C.RAW_DIR}:\n  " + "\n  ".join(missing) +
            "\nDownload the Olist dataset from Kaggle and place the CSVs there (see README, Step 1)."
        )
    if C.DB_PATH.exists():
        C.DB_PATH.unlink()
    con = sqlite3.connect(C.DB_PATH)
    for table, fname in TABLES.items():
        df = pd.read_csv(C.RAW_DIR / fname)
        df.to_sql(table, con, index=False, if_exists="replace")
        print(f"  {table:<12} {len(df):>9,} rows loaded")
    # indexes make the joins in later steps fast (geolocation has ~1M rows)
    con.executescript("""
        CREATE INDEX idx_orders_id        ON orders(order_id);
        CREATE INDEX idx_orders_cust      ON orders(customer_id);
        CREATE INDEX idx_items_order      ON order_items(order_id);
        CREATE INDEX idx_items_product    ON order_items(product_id);
        CREATE INDEX idx_cust_id          ON customers(customer_id);
        CREATE INDEX idx_geo_zip          ON geolocation(geolocation_zip_code_prefix);
    """)
    con.commit()
    con.close()
    print(f"Database created: {C.DB_PATH}")


if __name__ == "__main__":
    main()