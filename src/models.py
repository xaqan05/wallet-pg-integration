"""SQLAlchemy ORM modelləri. Cədvəllərin özü sql/01_schema.sql ilə yaradılır;
modellər Python kodundan həmin cədvəllərlə obyekt kimi işləmək üçündür."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    full_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, unique=True)
    phone: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    registered_at: Mapped[datetime]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now)

    wallets: Mapped[list["Wallet"]] = relationship(back_populates="user")

    def __repr__(self) -> str:
        return f"User(id={self.user_id}, email={self.email!r}, city={self.city!r})"


class Wallet(Base):
    __tablename__ = "wallets"

    wallet_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"))
    currency: Mapped[str] = mapped_column(String(3))
    balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    user: Mapped[User] = relationship(back_populates="wallets")

    def __repr__(self) -> str:
        return f"Wallet(id={self.wallet_id}, {self.currency} {self.balance})"


class Transfer(Base):
    __tablename__ = "transfers"

    transfer_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    external_id: Mapped[str] = mapped_column(Text, unique=True)
    from_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.wallet_id"))
    to_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.wallet_id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class Transaction(Base):
    __tablename__ = "transactions"

    txn_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    external_id: Mapped[str] = mapped_column(Text, unique=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.wallet_id"))
    txn_type: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    merchant_category: Mapped[str | None] = mapped_column(Text)
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.transfer_id"))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
