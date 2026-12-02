"""Təmizlənmiş Pandas DataFrame-lərin PostgreSQL cədvəllərinə ötürülməsi."""
import logging
import time

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from .config import CLEAN_DIR
from .db import create_schema

log = logging.getLogger(__name__)

# Xarici açarlara görə yükləmə ardıcıllığı vacibdir: əvvəl valideyn, sonra övlad cədvəl
LOAD_ORDER = [
    ("users", "user_id"),
    ("wallets", "wallet_id"),
    ("transfers", "transfer_id"),
    ("transactions", None),
]


def read_clean() -> dict[str, pd.DataFrame]:
    parse = {"users": ["registered_at"], "wallets": [], "transfers": ["created_at"],
             "transactions": ["created_at"]}
    frames = {name: pd.read_csv(CLEAN_DIR / f"{name}.csv", parse_dates=parse[name])
              for name, _ in LOAD_ORDER}
    frames["transactions"]["transfer_id"] = frames["transactions"]["transfer_id"].astype("Int64")
    return frames


def load_all(engine: Engine, frames: dict[str, pd.DataFrame] | None = None) -> dict:
    """Sxemi yenidən yaradır və bütün cədvəlləri doldurur. Təkrar icra etmək təhlükəsizdir."""
    frames = frames or read_clean()
    create_schema(engine)
    stats = {}
    with engine.begin() as conn:            # hamısı bir tranzaksiyada: ya hamısı, ya heç biri
        for table, id_col in LOAD_ORDER:
            df = frames[table]
            t0 = time.perf_counter()
            df.to_sql(table, conn, if_exists="append", index=False, method="multi", chunksize=2000)
            elapsed = time.perf_counter() - t0
            if id_col:
                # ID-ləri özümüz verdiyimiz üçün IDENTITY ardıcıllığını sonuncu ID-yə çəkirik
                conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', '{id_col}'), "
                    f"(SELECT MAX({id_col}) FROM {table}))"))
            stats[table] = {"rows": len(df), "seconds": round(elapsed, 2)}
            log.info("%-12s cədvəlinə %6d sətir yazıldı (%.2f san)", table, len(df), elapsed)
    with engine.begin() as conn:
        conn.exec_driver_sql("ANALYZE")
    return stats


def table_counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
                for t, _ in LOAD_ORDER}
