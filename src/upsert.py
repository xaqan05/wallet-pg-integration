"""UPSERT: INSERT ... ON CONFLICT mexanizmi.

İki ssenari:
1. İstifadəçi sinxronizasiyası (ON CONFLICT DO UPDATE): xarici sistemdən gələn
   paketdə yeni istifadəçilər əlavə olunur, mövcud olanlar yenilənir. Dəyişməyən
   sətirlərə toxunulmur (WHERE ... IS DISTINCT FROM).
2. Əməliyyatların təkrar idxalı (ON CONFLICT DO NOTHING): eyni fayl ikinci dəfə
   yüklənəndə dublikat yaranmır.
"""
import logging
from datetime import datetime

import pandas as pd
from sqlalchemy import literal_column, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from .models import Transaction, User

log = logging.getLogger(__name__)


def upsert_users(engine: Engine, df: pd.DataFrame) -> dict:
    """İstifadəçiləri e-poçta görə UPSERT edir. Neçəsinin əlavə, neçəsinin yeniləndiyini qaytarır.

    `xmax = 0` PostgreSQL-də sətrin yeni yaradıldığını göstərir (yenilənən sətirdə xmax > 0).
    """
    records = df.to_dict(orient="records")
    if not records:
        return {"inserted": 0, "updated": 0, "unchanged": 0}
    stmt = pg_insert(User).values(records)
    excluded = stmt.excluded
    stmt = stmt.on_conflict_do_update(
        index_elements=[User.email],
        set_={"full_name": excluded.full_name, "phone": excluded.phone,
              "city": excluded.city, "updated_at": datetime.now()},
        # Heç nə dəyişməyibsə sətri yenidən yazmırıq
        where=or_(User.phone.is_distinct_from(excluded.phone),
                  User.city.is_distinct_from(excluded.city),
                  User.full_name.is_distinct_from(excluded.full_name)),
    ).returning(literal_column("(xmax = 0)").label("inserted"))
    with engine.begin() as conn:
        flags = [row.inserted for row in conn.execute(stmt)]
    inserted = sum(flags)
    updated = len(flags) - inserted
    return {"inserted": inserted, "updated": updated, "unchanged": len(records) - len(flags)}


def import_transactions_idempotent(engine: Engine, df: pd.DataFrame) -> int:
    """Əməliyyatları external_id-yə görə ON CONFLICT DO NOTHING ilə yazır, yeni sətirlərin sayını qaytarır."""
    cols = ["external_id", "wallet_id", "txn_type", "amount", "status", "failure_reason",
            "merchant_category", "created_at"]
    records = df[cols].astype(object).where(df[cols].notna(), None).to_dict(orient="records")
    stmt = (pg_insert(Transaction).values(records)
            .on_conflict_do_nothing(index_elements=[Transaction.external_id])
            .returning(Transaction.txn_id))
    with engine.begin() as conn:
        return len(conn.execute(stmt).all())


def build_sync_batch(engine: Engine, n_changed: int = 400, n_same: int = 300,
                     n_new: int = 300, seed: int = 7) -> pd.DataFrame:
    """Xarici CRM sistemindən gələn paketi simulyasiya edir: dəyişən, dəyişməyən və yeni istifadəçilər."""
    with engine.connect() as conn:
        existing = pd.read_sql(select(User.full_name, User.email, User.phone, User.city,
                                      User.registered_at, User.is_active)
                               .order_by(User.user_id).limit(n_changed + n_same), conn)
    changed = existing.iloc[:n_changed].copy()
    changed["city"] = changed["city"].map(lambda c: "Gəncə" if c != "Gəncə" else "Bakı")
    same = existing.iloc[n_changed:n_changed + n_same].copy()
    new = pd.DataFrame({
        "full_name": [f"Yeni Müştəri {i}" for i in range(n_new)],
        "email": [f"new.customer{seed}_{i}@box.az" for i in range(n_new)],
        "phone": [f"+99455{1000000 + i}" for i in range(n_new)],
        "city": "Bakı",
        "registered_at": datetime(2026, 1, 15, 10, 0, 0),
        "is_active": True,
    })
    return pd.concat([changed, same, new], ignore_index=True)


def run_demo(engine: Engine) -> dict:
    batch = build_sync_batch(engine)
    first = upsert_users(engine, batch)
    second = upsert_users(engine, batch)
    log.info("UPSERT 1-ci icra: %s", first)
    log.info("UPSERT 2-ci icra (eyni paket): %s", second)

    with engine.connect() as conn:
        sample = pd.read_sql("SELECT external_id, wallet_id, txn_type, amount, status, failure_reason, "
                             "merchant_category, created_at FROM transactions ORDER BY txn_id LIMIT 1000",
                             conn)
    reimported = import_transactions_idempotent(engine, sample)
    log.info("Mövcud 1000 əməliyyatın təkrar idxalı: %d yeni sətir (gözlənilən 0)", reimported)
    return {"batch_size": len(batch), "first_run": first, "second_run": second,
            "transactions_reimport_new_rows": reimported}
