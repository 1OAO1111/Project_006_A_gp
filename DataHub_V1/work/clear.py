import duckdb; c=duckdb.connect("data/duckdb/market.duckdb"); c.execute("DELETE FROM data_fetch_log WHERE symbol='000001.SZ' AND freq='5m'"); c.commit(); c.close(); print("done")
