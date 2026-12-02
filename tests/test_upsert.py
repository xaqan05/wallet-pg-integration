"""UPSERT (INSERT ... ON CONFLICT) testləri."""
from datetime import datetime

import pandas as pd

from src.upsert import import_transactions_idempotent, upsert_users


def _users(city: str) -> pd.DataFrame:
    return pd.DataFrame([
        {"full_name": f"İstifadəçi {i}", "email": f"u{i}@box.az", "phone": None, "city": city,
         "registered_at": datetime(2025, 1, 1), "is_active": True}
        for i in range(5)
    ])


def test_upsert_inserts_then_updates_then_skips(clean_db):
    assert upsert_users(clean_db, _users("Bakı")) == {"inserted": 5, "updated": 0, "unchanged": 0}
    assert upsert_users(clean_db, _users("Quba")) == {"inserted": 0, "updated": 5, "unchanged": 0}
    assert upsert_users(clean_db, _users("Quba")) == {"inserted": 0, "updated": 0, "unchanged": 5}


def test_transaction_reimport_creates_no_duplicates(two_wallets):
    engine, a, _ = two_wallets
    df = pd.DataFrame([{"external_id": f"IMP-{i}", "wallet_id": a, "txn_type": "deposit", "amount": 5,
                        "status": "success", "failure_reason": None, "merchant_category": None,
                        "created_at": datetime(2025, 5, 1)} for i in range(10)])
    assert import_transactions_idempotent(engine, df) == 10
    assert import_transactions_idempotent(engine, df) == 0
