"""Transaction, Commit, Rollback, idempotentlik və paralel köçürmə testləri."""
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src import transfer as tr


def test_successful_transfer_commits_both_sides(two_wallets):
    engine, a, b = two_wallets
    res = tr.transfer_funds(engine, a, b, "30.25", external_id="T-OK")
    assert res.status == "success"
    assert tr.balances(engine, a, b) == {a: Decimal("69.75"), b: Decimal("130.25")}
    with engine.connect() as conn:
        n = conn.execute(text("SELECT COUNT(*) FROM transactions WHERE transfer_id = :t"),
                         {"t": res.transfer_id}).scalar_one()
    assert n == 2


def test_insufficient_funds_rolls_back(two_wallets):
    engine, a, b = two_wallets
    with pytest.raises(tr.InsufficientFunds):
        tr.transfer_funds(engine, a, b, "500", external_id="T-NOFUNDS")
    assert tr.balances(engine, a, b) == {a: Decimal("100.00"), b: Decimal("100.00")}
    with engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM transfers WHERE external_id = 'T-NOFUNDS'")).scalar_one()
    assert status == "failed"          # uğursuz cəhd audit üçün yazılıb


def test_crash_after_debit_rolls_back(two_wallets):
    engine, a, b = two_wallets
    with pytest.raises(tr.SimulatedCrash):
        tr.transfer_funds(engine, a, b, "40", external_id="T-CRASH", fail_after_debit=True)
    # Pul çıxılmışdı (flush), amma COMMIT olmadığı üçün geri qaytarıldı
    assert tr.balances(engine, a, b) == {a: Decimal("100.00"), b: Decimal("100.00")}


def test_same_external_id_is_not_applied_twice(two_wallets):
    engine, a, b = two_wallets
    first = tr.transfer_funds(engine, a, b, "10", external_id="T-IDEM")
    second = tr.transfer_funds(engine, a, b, "10", external_id="T-IDEM")
    assert second.replayed and second.transfer_id == first.transfer_id
    assert tr.balances(engine, a, b)[a] == Decimal("90.00")


def test_check_constraint_blocks_negative_balance(two_wallets):
    engine, a, _ = two_wallets
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE wallets SET balance = -1 WHERE wallet_id = :w"), {"w": a})


def test_parallel_transfers_with_lock_keep_exact_balance(two_wallets):
    engine, a, b = two_wallets
    res = tr.concurrency_experiment(engine, a, b, threads=20, amount=Decimal("5"),
                                    start=Decimal("100"), delay=0.01)
    locked = res["locked"]
    assert locked["actual_from"] == locked["expected_from"] == 0.0
    assert locked["actual_to"] == locked["expected_to"] == 100.0
