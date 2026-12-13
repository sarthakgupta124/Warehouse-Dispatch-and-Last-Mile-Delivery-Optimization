import re
import sqlite3
import pandas as pd
import config as C


def main(path):
    sql_text = (C.SQL_DIR / path).read_text()
    blocks = re.split(r"--\s*name:\s*", sql_text)[1:]
    con = sqlite3.connect(C.DB_PATH)
    for block in blocks:
        name, _, body = block.partition("\n")
        name = name.strip()
        df = pd.read_sql_query(body.strip(), con)
        df.to_csv(C.OUT_DIR / "kpi" / f"{name}.csv", index=False)
        print(f"\n=== {name} ({len(df)} rows) ===")
        print(df.head(8).to_string(index=False))
    con.close()
    print(f"\nSaved KPI tables to {C.OUT_DIR / 'kpi'}")


if __name__ == "__main__":
    main("02_kpi_queries.sql")
    main("02_additional_query.sql")