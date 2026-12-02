"""Test mühiti: hər test sessiyası PostgreSQL-də ayrıca, müvəqqəti sxemdə işləyir.

Beləliklə testlər əsas məlumatlara toxunmur və sonda sxem tamamilə silinir.
"""
import uuid
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.config import DATABASE_URL
from src.db import create_schema, get_engine
from src.models import User, Wallet


@pytest.fixture(scope="session")
def engine():
    schema = f"test_{uuid.uuid4().hex[:8]}"
    admin = get_engine(pool_size=1, max_overflow=0)
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    eng = get_engine(DATABASE_URL, connect_args={"options": f"-csearch_path={schema}"})
    create_schema(eng)
    yield eng
    eng.dispose()
    with admin.begin() as conn:
        conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
    admin.dispose()


@pytest.fixture()
def clean_db(engine):
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE transactions, transfers, wallets, users RESTART IDENTITY CASCADE"))
    return engine


@pytest.fixture()
def two_wallets(clean_db):
    """Hər biri 100 AZN balanslı iki pul kisəsi."""
    with Session(clean_db) as s, s.begin():
        users = []
        for i in range(2):
            u = User(full_name=f"Test {i}", email=f"test{i}@example.az", city="Bakı",
                     registered_at=datetime(2025, 1, 1), is_active=True)
            u.wallets = [Wallet(currency="AZN", balance=Decimal("100.00"))]
            s.add(u)
            users.append(u)
        s.flush()
        ids = [u.wallets[0].wallet_id for u in users]
    return clean_db, ids[0], ids[1]
