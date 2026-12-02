"""Pandas təmizləmə funksiyalarının testləri (verilənlər bazası tələb etmir)."""
import pandas as pd
import pytest

from src.clean import clean_transactions, clean_users, normalize_city, normalize_phone


@pytest.mark.parametrize("raw, expected", [
    ("+994 50 123 45 67", "+994501234567"),
    ("0501234567", "+994501234567"),
    ("994501234567", "+994501234567"),
    ("(50) 123-4567", "+994501234567"),
    ("123", None),
    (None, None),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw, expected", [
    ("Baku", "Bakı"), ("BAKI", "Bakı"), (" bakı ", "Bakı"), ("Gence", "Gəncə"),
    ("", "Naməlum"), (None, "Naməlum"), ("Quba", "Quba"),
])
def test_normalize_city(raw, expected):
    assert normalize_city(raw) == expected


def test_clean_users_removes_duplicates_and_normalizes_email():
    df = pd.DataFrame([
        {"user_id": 1, "full_name": "A", "email": "  A@Mail.AZ ", "phone": "0501234567",
         "city": "Baku", "registered_at": "2024-01-01 10:00:00", "is_active": True},
        {"user_id": 1, "full_name": "A", "email": "  A@Mail.AZ ", "phone": "0501234567",
         "city": "Baku", "registered_at": "2024-01-01 10:00:00", "is_active": True},
    ])
    out, report = clean_users(df)
    assert len(out) == 1
    assert out.loc[0, "email"] == "a@mail.az"
    assert out.loc[0, "city"] == "Bakı"
    assert report["exact_duplicates_removed"] == 1


def test_clean_transactions_filters_invalid_rows():
    base = {"wallet_id": 1, "txn_type": "payment", "status": "success", "failure_reason": None,
            "merchant_category": "Market", "transfer_id": None, "created_at": "2025-03-01 10:00:00"}
    rows = [
        {**base, "external_id": "T1", "amount": "12,50"},                         # vergüllü məbləğ
        {**base, "external_id": "T1", "amount": "12,50"},                         # dublikat
        {**base, "external_id": "T2", "amount": None},                            # boş məbləğ
        {**base, "external_id": "T3", "amount": "-5"},                            # mənfi məbləğ
        {**base, "external_id": "T4", "amount": "5", "wallet_id": 999},           # yetim sətir
        {**base, "external_id": "T5", "amount": "5", "txn_type": "unknown"},      # naməlum növ
        {**base, "external_id": "T6", "amount": "7.00", "status": "SUCCESS",
         "created_at": "02.03.2025 11:30:00"},                                    # başqa tarix formatı
    ]
    out, report = clean_transactions(pd.DataFrame(rows), wallet_ids={1})
    assert list(out["external_id"]) == ["T1", "T6"]
    assert out["amount"].tolist() == [12.5, 7.0]
    assert out.loc[out["external_id"] == "T6", "status"].item() == "success"
    assert out.loc[out["external_id"] == "T6", "created_at"].item() == pd.Timestamp("2025-03-02 11:30:00")
    assert report["duplicates_removed"] == 1
    assert report["invalid_amount_removed"] == 2
