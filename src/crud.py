"""INSERT, SELECT, UPDATE və DELETE əməliyyatları (SQLAlchemy ORM və Core)."""
import logging
from datetime import datetime
from decimal import Decimal

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .config import RESULTS_DIR
from .models import Transaction, User, Wallet

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ CREATE
def create_user(session: Session, full_name: str, email: str, city: str,
                phone: str | None = None, currencies=("AZN",)) -> User:
    """Yeni istifadəçi və onun pul kisələrini yaradır (INSERT)."""
    user = User(full_name=full_name, email=email.strip().lower(), phone=phone, city=city,
                registered_at=datetime.now(), is_active=True)
    user.wallets = [Wallet(currency=c, balance=Decimal("0")) for c in currencies]
    session.add(user)
    session.flush()        # user_id və wallet_id verilənlər bazasından alınır
    return user


# -------------------------------------------------------------------- READ
def get_user(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def find_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.strip().lower()))


def users_by_city(session: Session, city: str, limit: int = 5) -> list[User]:
    stmt = select(User).where(User.city == city).order_by(User.user_id).limit(limit)
    return list(session.scalars(stmt))


def wallet_summary(session: Session, user_id: int) -> list[dict]:
    """İstifadəçinin pul kisələri və hər birində uğurlu əməliyyatların sayı (JOIN + GROUP BY)."""
    stmt = (select(Wallet.wallet_id, Wallet.currency, Wallet.balance,
                   func.count(Transaction.txn_id).label("txn_count"))
            .outerjoin(Transaction, (Transaction.wallet_id == Wallet.wallet_id)
                       & (Transaction.status == "success"))
            .where(Wallet.user_id == user_id)
            .group_by(Wallet.wallet_id)
            .order_by(Wallet.wallet_id))
    return [dict(r._mapping) for r in session.execute(stmt)]


# ------------------------------------------------------------------ UPDATE
def update_user_contact(session: Session, user_id: int, phone: str | None = None,
                        city: str | None = None) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise LookupError(f"İstifadəçi tapılmadı: {user_id}")
    if phone is not None:
        user.phone = phone
    if city is not None:
        user.city = city
    user.updated_at = datetime.now()
    return user


def deactivate_inactive_users(session: Session, since: datetime) -> int:
    """`since` tarixindən sonra heç bir əməliyyatı olmayan istifadəçiləri passiv edir (toplu UPDATE)."""
    active_wallets = select(Transaction.wallet_id).where(Transaction.created_at >= since)
    active_users = select(Wallet.user_id).where(Wallet.wallet_id.in_(active_wallets))
    stmt = (update(User)
            .where(User.is_active.is_(True), User.user_id.not_in(active_users))
            .values(is_active=False, updated_at=datetime.now()))
    return session.execute(stmt).rowcount


# ------------------------------------------------------------------ DELETE
def delete_user(session: Session, user_id: int) -> bool:
    """İstifadəçini silir; ON DELETE CASCADE sayəsində pul kisələri də silinir."""
    result = session.execute(delete(User).where(User.user_id == user_id))
    return result.rowcount == 1


# -------------------------------------------------------------------- DEMO
def run_demo(engine: Engine) -> list[str]:
    lines: list[str] = []

    def say(msg: str) -> None:
        log.info(msg)
        lines.append(msg)

    say("=== CRUD əməliyyatlarının nümayişi ===")
    with Session(engine) as s, s.begin():
        user = create_user(s, "Demo İstifadəçi", "Demo.User@Example.AZ", "Bakı",
                           phone="+994501112233", currencies=("AZN", "USD"))
        uid = user.user_id
        say(f"[INSERT] Yeni istifadəçi yaradıldı: id={uid}, e-poçt={user.email}, "
            f"pul kisələri={[w.currency for w in user.wallets]}")

    with Session(engine) as s:
        u = find_user_by_email(s, "demo.user@example.az")
        say(f"[SELECT] E-poçta görə tapıldı: {u}")
        baku = users_by_city(s, "Bakı", limit=3)
        say(f"[SELECT] Bakıdan ilk 3 istifadəçi: {[x.full_name for x in baku]}")
        summary = wallet_summary(s, 1)
        say(f"[SELECT] 1 nömrəli istifadəçinin pul kisələri: {summary}")

    with Session(engine) as s, s.begin():
        u = update_user_contact(s, uid, phone="+994709998877", city="Gəncə")
        say(f"[UPDATE] Əlaqə məlumatları yeniləndi: telefon={u.phone}, şəhər={u.city}")

    # Toplu UPDATE: nəticəni görüb geri qaytarırıq (ROLLBACK), dataset dəyişməsin
    with Session(engine) as s:
        s.begin()
        n = deactivate_inactive_users(s, datetime(2025, 10, 1))
        say(f"[UPDATE] 01.10.2025-dən sonra əməliyyatı olmayan {n} istifadəçi passiv edilərdi "
            f"(nümayiş üçün ROLLBACK edildi)")
        s.rollback()

    with Session(engine) as s, s.begin():
        ok = delete_user(s, uid)
        say(f"[DELETE] Demo istifadəçi silindi: {ok}")
    with engine.connect() as conn:
        left = conn.execute(text("SELECT COUNT(*) FROM wallets WHERE user_id = :u"), {"u": uid}).scalar_one()
        say(f"[DELETE] ON DELETE CASCADE yoxlaması: istifadəçinin qalan pul kisələri = {left}")

    (RESULTS_DIR / "crud_demo.txt").write_text("\n".join(lines), encoding="utf-8")
    return lines
