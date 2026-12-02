"""Python-dan PostgreSQL-ə məlumat yazmağın beş üsulunun sürət müqayisəsi."""
import logging
import statistics
import time

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)

BENCH_DDL = """
DROP TABLE IF EXISTS bench_txn;
CREATE TABLE bench_txn (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    wallet_id   BIGINT        NOT NULL,
    txn_type    TEXT          NOT NULL,
    amount      NUMERIC(14,2) NOT NULL,
    created_at  TIMESTAMP     NOT NULL
);
"""
INSERT_SQL = text("INSERT INTO bench_txn (wallet_id, txn_type, amount, created_at) "
                  "VALUES (:wallet_id, :txn_type, :amount, :created_at)")
COLS = ["wallet_id", "txn_type", "amount", "created_at"]

METHODS = {
    "row_commit": "Hər sətir ayrıca COMMIT",
    "row_single_tx": "Sətir-sətir, bir tranzaksiya",
    "executemany": "executemany (toplu)",
    "to_sql_multi": "pandas.to_sql(method='multi')",
    "copy": "COPY FROM STDIN",
}


def make_rows(n: int, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "wallet_id": rng.integers(1, 6000, n),
        "txn_type": rng.choice(["deposit", "payment", "withdrawal"], n),
        "amount": np.round(rng.lognormal(3, 1, n), 2),
        "created_at": pd.Timestamp("2025-06-01") + pd.to_timedelta(rng.integers(0, 86400 * 30, n), unit="s"),
    })


def _row_commit(engine, df):
    rows = df.to_dict(orient="records")
    with engine.connect() as conn:
        for r in rows:
            conn.execute(INSERT_SQL, r)
            conn.commit()


def _row_single_tx(engine, df):
    rows = df.to_dict(orient="records")
    with engine.begin() as conn:
        for r in rows:
            conn.execute(INSERT_SQL, r)


def _executemany(engine, df):
    with engine.begin() as conn:
        conn.execute(INSERT_SQL, df.to_dict(orient="records"))


def _to_sql_multi(engine, df):
    df.to_sql("bench_txn", engine, if_exists="append", index=False, method="multi", chunksize=1000)


def _copy(engine, df):
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            with cur.copy("COPY bench_txn (wallet_id, txn_type, amount, created_at) FROM STDIN") as cp:
                for rec in df[COLS].to_dict(orient="records"):   # numpy tiplərini Python tiplərinə çevirir
                    cp.write_row(tuple(rec.values()))
        raw.commit()
    finally:
        raw.close()


FUNCS = {"row_commit": _row_commit, "row_single_tx": _row_single_tx, "executemany": _executemany,
         "to_sql_multi": _to_sql_multi, "copy": _copy}


def run(engine: Engine, sizes=(1_000, 5_000, 20_000), repeats: int = 3) -> pd.DataFrame:
    with engine.begin() as conn:
        conn.exec_driver_sql(BENCH_DDL)
    records = []
    for n in sizes:
        df = make_rows(n)
        for key, func in FUNCS.items():
            times = []
            for _ in range(repeats):
                with engine.begin() as conn:
                    conn.exec_driver_sql("TRUNCATE bench_txn")
                t0 = time.perf_counter()
                func(engine, df)
                times.append(time.perf_counter() - t0)
            with engine.connect() as conn:
                count = conn.execute(text("SELECT COUNT(*) FROM bench_txn")).scalar_one()
            assert count == n, f"{key}: {count} != {n}"
            med = statistics.median(times)
            records.append({"method": key, "label": METHODS[key], "rows": n,
                            "seconds_median": round(med, 4), "rows_per_sec": round(n / med)})
            log.info("Benchmark %-14s n=%6d  %.3f san  (%d sətir/san)", key, n, med, n / med)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS bench_txn")
    return pd.DataFrame(records)
