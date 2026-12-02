"""Pul köçürməsi: Transaction, Commit, Rollback, sətir kilidi və idempotentlik.

Köçürmə iki pul kisəsini dəyişir. Bu iki dəyişiklik bölünməzdir (atomicity):
ya ikisi də yazılır (COMMIT), ya heç biri (ROLLBACK). Əks halda pul "yox olar"
və ya "havadan yaranar".
"""
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Transaction, Transfer, Wallet

log = logging.getLogger(__name__)
CENT = Decimal("0.01")


class TransferError(Exception):
    """Köçürmənin biznes qaydasına görə rədd edilməsi."""


class InsufficientFunds(TransferError):
    pass


class CurrencyMismatch(TransferError):
    pass


class SimulatedCrash(RuntimeError):
    """Debit-dən sonra, kredit-dən əvvəl sistemin çökməsini simulyasiya edir."""


@dataclass
class TransferResult:
    transfer_id: int | None
    status: str
    replayed: bool = False      # eyni external_id ilə təkrar sorğu gəldi


def _to_money(amount) -> Decimal:
    value = Decimal(str(amount)).quantize(CENT)
    if value <= 0:
        raise ValueError("Məbləğ müsbət olmalıdır")
    return value


def _existing(session: Session, external_id: str) -> Transfer | None:
    return session.scalar(select(Transfer).where(Transfer.external_id == external_id))


def transfer_funds(engine: Engine, from_wallet_id: int, to_wallet_id: int, amount,
                   external_id: str | None = None, *, fail_after_debit: bool = False,
                   delay: float = 0.0) -> TransferResult:
    """Təhlükəsiz köçürmə.

    1. Eyni external_id artıq varsa, köçürmə təkrar icra olunmur (idempotentlik).
    2. Hər iki pul kisəsi SELECT ... FOR UPDATE ilə kilidlənir. Kilid həmişə kiçik
       ID-dən başlayır ki, iki əks köçürmə bir-birini gözləyib deadlock yaratmasın.
    3. Balans yoxlanılır, iki UPDATE və üç INSERT bir tranzaksiyada icra olunur.
    4. İstənilən xəta olduqda `with session.begin()` bloku avtomatik ROLLBACK edir.
    """
    if from_wallet_id == to_wallet_id:
        raise ValueError("Göndərən və alan pul kisəsi eyni ola bilməz")
    amount = _to_money(amount)
    external_id = external_id or f"API-{uuid.uuid4()}"

    try:
        with Session(engine) as s, s.begin():
            found = _existing(s, external_id)
            if found:
                return TransferResult(found.transfer_id, found.status, replayed=True)

            ids = sorted([from_wallet_id, to_wallet_id])
            locked = {w.wallet_id: w for w in s.scalars(
                select(Wallet).where(Wallet.wallet_id.in_(ids))
                .order_by(Wallet.wallet_id).with_for_update())}
            if len(locked) != 2:
                raise TransferError("Pul kisəsi tapılmadı")
            src, dst = locked[from_wallet_id], locked[to_wallet_id]
            if src.currency != dst.currency:
                raise CurrencyMismatch(f"{src.currency} → {dst.currency} köçürməsi dəstəklənmir")
            if delay:
                time.sleep(delay)          # real sistemdəki şəbəkə/emal gecikməsinin simulyasiyası
            if src.balance < amount:
                raise InsufficientFunds(f"Balans kifayət etmir: {src.balance} < {amount}")

            src.balance -= amount
            s.flush()                      # UPDATE artıq bazaya göndərildi, amma COMMIT olunmayıb
            if fail_after_debit:
                raise SimulatedCrash("Simulyasiya: pul çıxıldıqdan sonra sistem xətası")
            dst.balance += amount

            now = datetime.now().replace(microsecond=0)
            transfer = Transfer(external_id=external_id, from_wallet_id=from_wallet_id,
                                to_wallet_id=to_wallet_id, amount=amount, status="success",
                                created_at=now)
            s.add(transfer)
            s.flush()
            s.add_all([
                Transaction(external_id=f"{external_id}-out", wallet_id=from_wallet_id,
                            txn_type="transfer_out", amount=amount, status="success",
                            transfer_id=transfer.transfer_id, created_at=now),
                Transaction(external_id=f"{external_id}-in", wallet_id=to_wallet_id,
                            txn_type="transfer_in", amount=amount, status="success",
                            transfer_id=transfer.transfer_id, created_at=now),
            ])
            transfer_id = transfer.transfer_id
        return TransferResult(transfer_id, "success")          # blokdan çıxanda COMMIT olundu
    except InsufficientFunds:
        _record_failed(engine, from_wallet_id, to_wallet_id, amount, external_id, "insufficient_funds")
        raise
    except IntegrityError:
        # Eyni external_id ilə iki paralel sorğu: biri yazdı, digəri unikal açara dəydi
        with Session(engine) as s:
            found = _existing(s, external_id)
            if found:
                return TransferResult(found.transfer_id, found.status, replayed=True)
        raise


def _record_failed(engine: Engine, from_id: int, to_id: int, amount: Decimal,
                   external_id: str, reason: str) -> None:
    """Uğursuz cəhd ayrıca, yeni tranzaksiyada audit üçün yazılır."""
    now = datetime.now().replace(microsecond=0)
    with Session(engine) as s, s.begin():
        if _existing(s, external_id):
            return
        t = Transfer(external_id=external_id, from_wallet_id=from_id, to_wallet_id=to_id,
                     amount=amount, status="failed", failure_reason=reason, created_at=now)
        s.add(t)
        s.flush()
        s.add(Transaction(external_id=f"{external_id}-out", wallet_id=from_id, txn_type="transfer_out",
                          amount=amount, status="failed", failure_reason=reason,
                          transfer_id=t.transfer_id, created_at=now))


def naive_transfer(engine: Engine, from_wallet_id: int, to_wallet_id: int, amount,
                   delay: float = 0.0) -> bool:
    """YANLIŞ yanaşma (müqayisə üçün): balans Python-da oxunur, hesablanır və geri yazılır.

    Kilid olmadığı üçün paralel sorğular eyni köhnə balansı oxuyur və bir-birinin
    yazdığını üstələyir ("lost update" problemi).
    """
    amount = _to_money(amount)
    with engine.connect() as conn:
        q = text("SELECT balance FROM wallets WHERE wallet_id = :id")
        src = conn.execute(q, {"id": from_wallet_id}).scalar_one()
        dst = conn.execute(q, {"id": to_wallet_id}).scalar_one()
        if delay:
            time.sleep(delay)
        if src < amount:
            conn.rollback()
            return False
        upd = text("UPDATE wallets SET balance = :b WHERE wallet_id = :id")
        conn.execute(upd, {"b": src - amount, "id": from_wallet_id})
        conn.execute(upd, {"b": dst + amount, "id": to_wallet_id})
        conn.commit()
        return True


def balances(engine: Engine, *wallet_ids: int) -> dict[int, Decimal]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT wallet_id, balance FROM wallets WHERE wallet_id = ANY(:ids)"),
                            {"ids": list(wallet_ids)})
        return {r.wallet_id: r.balance for r in rows}


def set_balance(engine: Engine, wallet_id: int, value) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE wallets SET balance = :b WHERE wallet_id = :id"),
                     {"b": Decimal(str(value)), "id": wallet_id})


def concurrency_experiment(engine: Engine, from_id: int, to_id: int, *, threads: int = 50,
                           amount: Decimal = Decimal("10.00"), start: Decimal = Decimal("1000.00"),
                           delay: float = 0.02) -> dict:
    """50 paralel köçürmə: kilidsiz (naive) və kilidli (FOR UPDATE) variantların müqayisəsi."""
    results = {}
    expected_from = start - threads * amount
    for mode in ("naive", "locked"):
        set_balance(engine, from_id, start)
        set_balance(engine, to_id, 0)

        def job(i: int) -> bool:
            if mode == "naive":
                return naive_transfer(engine, from_id, to_id, amount, delay=delay)
            transfer_funds(engine, from_id, to_id, amount, external_id=f"CONC-{uuid.uuid4()}", delay=delay)
            return True

        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=threads) as pool:
            done = list(pool.map(job, range(threads)))
        elapsed = time.perf_counter() - t0
        b = balances(engine, from_id, to_id)
        results[mode] = {
            "threads": threads, "successful_calls": sum(done),
            "expected_from": float(expected_from), "actual_from": float(b[from_id]),
            "expected_to": float(threads * amount), "actual_to": float(b[to_id]),
            "money_total_after": float(b[from_id] + b[to_id]), "money_total_before": float(start),
            "seconds": round(elapsed, 2),
        }
        log.info("Paralel təcrübə [%s]: gözlənilən %.2f / faktiki %.2f, alıcı %.2f, %.2f san",
                 mode, expected_from, b[from_id], b[to_id], elapsed)
    return results
