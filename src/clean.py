"""Pandas ilə məlumatların təmizlənməsi və ilkin emalı.

Hər funksiya "təmiz" funksiyadır: DataFrame alır, yeni DataFrame və hesabat qaytarır.
Bu, onları verilənlər bazası olmadan test etməyə imkan verir (tests/test_cleaning.py).
"""
import json
import logging
import re

import pandas as pd

from .config import CLEAN_DIR, RAW_DIR, RESULTS_DIR

log = logging.getLogger(__name__)

CITY_MAP = {
    "baku": "Bakı", "bakı": "Bakı", "baki": "Bakı",
    "gence": "Gəncə", "gəncə": "Gəncə",
    "sumqayit": "Sumqayıt", "sumqayıt": "Sumqayıt",
    "sheki": "Şəki", "şəki": "Şəki",
    "lenkeran": "Lənkəran", "lənkəran": "Lənkəran",
}
VALID_TYPES = {"deposit", "withdrawal", "payment", "transfer_in", "transfer_out"}
VALID_STATUS = {"success", "failed", "pending"}
VALID_CURRENCY = {"AZN", "USD", "EUR"}


def normalize_phone(value) -> str | None:
    """Müxtəlif formatlı nömrələri vahid +994XXXXXXXXX formatına salır."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    digits = re.sub(r"\D", "", str(value))
    if digits.startswith("994") and len(digits) == 12:
        return "+" + digits
    if digits.startswith("0") and len(digits) == 10:
        return "+994" + digits[1:]
    if len(digits) == 9:
        return "+994" + digits
    return None


def normalize_city(value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)) or not str(value).strip():
        return "Naməlum"
    key = str(value).strip().lower()
    key = key.replace("i̇", "i")  # "İ".lower() bəzən birləşən nöqtə verir
    if key in CITY_MAP:
        return CITY_MAP[key]
    s = str(value).strip()
    return s[:1].upper() + s[1:].lower()


def clean_users(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    report = {"rows_in": len(df)}
    out = df.drop_duplicates().copy()
    report["exact_duplicates_removed"] = len(df) - len(out)
    out = out.drop_duplicates(subset="user_id", keep="first")

    out["email"] = out["email"].astype(str).str.strip().str.lower()
    before = len(out)
    out = out.drop_duplicates(subset="email", keep="first")
    report["duplicate_emails_removed"] = before - len(out)

    raw_phone = out["phone"].copy()
    out["phone"] = out["phone"].map(normalize_phone)
    report["phones_reformatted"] = int((raw_phone.notna() & (raw_phone != out["phone"])).sum())
    report["phones_missing"] = int(out["phone"].isna().sum())

    raw_city = out["city"].copy()
    out["city"] = out["city"].map(normalize_city)
    report["cities_normalized"] = int((raw_city.fillna("") != out["city"]).sum())

    out["registered_at"] = pd.to_datetime(out["registered_at"])
    out["is_active"] = out["is_active"].astype(str).str.lower().isin(["true", "1", "yes"])
    out["full_name"] = out["full_name"].str.strip()
    out = out.sort_values("user_id").reset_index(drop=True)
    report["rows_out"] = len(out)
    return out, report


def clean_wallets(df: pd.DataFrame, user_ids: set) -> tuple[pd.DataFrame, dict]:
    report = {"rows_in": len(df)}
    out = df.drop_duplicates(subset="wallet_id").copy()
    raw_cur = out["currency"].copy()
    out["currency"] = out["currency"].astype(str).str.strip().str.upper()
    report["currency_case_fixed"] = int((raw_cur != out["currency"]).sum())
    out = out[out["currency"].isin(VALID_CURRENCY) & out["user_id"].isin(user_ids)]
    out["balance"] = pd.to_numeric(out["balance"]).round(2)
    report["rows_out"] = len(out)
    return out.sort_values("wallet_id").reset_index(drop=True), report


def parse_mixed_datetime(series: pd.Series) -> pd.Series:
    """ISO (2025-03-01 10:00:00) və Avropa (01.03.2025 10:00:00) formatlarını birlikdə oxuyur."""
    s = series.astype(str).str.strip()
    iso = s.str.match(r"^\d{4}-\d{2}-\d{2}")
    result = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    result[iso] = pd.to_datetime(s[iso], format="%Y-%m-%d %H:%M:%S", errors="coerce")
    result[~iso] = pd.to_datetime(s[~iso], format="%d.%m.%Y %H:%M:%S", errors="coerce")
    return result


def clean_transactions(df: pd.DataFrame, wallet_ids: set) -> tuple[pd.DataFrame, dict]:
    report = {"rows_in": len(df)}
    out = df.copy()

    before = len(out)
    out = out.drop_duplicates(subset="external_id", keep="first")
    report["duplicates_removed"] = before - len(out)

    amount_str = out["amount"].astype(str).str.strip()
    report["decimal_comma_fixed"] = int(amount_str.str.contains(",", regex=False).sum())
    out["amount"] = pd.to_numeric(amount_str.str.replace(",", ".", regex=False), errors="coerce")
    bad_amount = out["amount"].isna() | (out["amount"] <= 0)
    report["invalid_amount_removed"] = int(bad_amount.sum())
    out = out[~bad_amount]

    out["status"] = out["status"].astype(str).str.strip().str.lower()
    out["txn_type"] = out["txn_type"].astype(str).str.strip().str.lower()
    bad_type = ~out["txn_type"].isin(VALID_TYPES) | ~out["status"].isin(VALID_STATUS)
    report["invalid_type_removed"] = int(bad_type.sum())
    out = out[~bad_type]

    orphan = ~out["wallet_id"].isin(wallet_ids)
    report["orphan_wallet_removed"] = int(orphan.sum())
    out = out[~orphan]

    out["created_at"] = parse_mixed_datetime(out["created_at"])
    report["dates_reformatted"] = int((~df.loc[out.index, "created_at"].astype(str)
                                       .str.match(r"^\d{4}-")).sum())
    bad_date = out["created_at"].isna()
    report["invalid_date_removed"] = int(bad_date.sum())
    out = out[~bad_date]

    out["amount"] = out["amount"].round(2)
    out["transfer_id"] = pd.to_numeric(out["transfer_id"], errors="coerce").astype("Int64")
    out["failure_reason"] = out["failure_reason"].where(out["failure_reason"].notna(), None)
    out = out.sort_values(["created_at", "external_id"]).reset_index(drop=True)
    report["rows_out"] = len(out)
    return out, report


def clean_transfers(df: pd.DataFrame, wallet_ids: set) -> tuple[pd.DataFrame, dict]:
    report = {"rows_in": len(df)}
    out = df.drop_duplicates(subset="external_id", keep="first").copy()
    report["duplicates_removed"] = len(df) - len(out)
    out = out[out["from_wallet_id"].isin(wallet_ids) & out["to_wallet_id"].isin(wallet_ids)]
    out["created_at"] = pd.to_datetime(out["created_at"])
    report["rows_out"] = len(out)
    return out.sort_values("transfer_id").reset_index(drop=True), report


def run() -> dict:
    users_raw = pd.read_csv(RAW_DIR / "users.csv", dtype={"phone": "string"})
    with open(RAW_DIR / "wallets.json", encoding="utf-8") as f:
        wallets_raw = pd.DataFrame(json.load(f))
    txns_raw = pd.read_csv(RAW_DIR / "transactions.csv", dtype={"amount": "string"})
    transfers_raw = pd.read_csv(RAW_DIR / "transfers.csv")
    log.info("Xam məlumatlar oxundu: users=%d, wallets=%d, transactions=%d, transfers=%d",
             len(users_raw), len(wallets_raw), len(txns_raw), len(transfers_raw))

    # İlkin keyfiyyət yoxlaması: hər sütunda boş dəyərlərin sayı
    missing = {name: df.isna().sum()[lambda s: s > 0].to_dict()
               for name, df in [("users", users_raw), ("transactions", txns_raw)]}

    users, r_users = clean_users(users_raw)
    wallets, r_wallets = clean_wallets(wallets_raw, set(users["user_id"]))
    wallet_ids = set(wallets["wallet_id"])
    transfers, r_transfers = clean_transfers(transfers_raw, wallet_ids)
    txns, r_txns = clean_transactions(txns_raw, wallet_ids)

    users.to_csv(CLEAN_DIR / "users.csv", index=False)
    wallets.to_csv(CLEAN_DIR / "wallets.csv", index=False)
    transfers.to_csv(CLEAN_DIR / "transfers.csv", index=False)
    txns.to_csv(CLEAN_DIR / "transactions.csv", index=False)

    report = {"missing_values_raw": {k: {c: int(v) for c, v in d.items()} for k, d in missing.items()},
              "dtypes_after": {c: str(t) for c, t in txns.dtypes.items()},
              "users": r_users, "wallets": r_wallets, "transfers": r_transfers, "transactions": r_txns}
    with open(RESULTS_DIR / "cleaning_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    log.info("Təmizləmə bitdi: users %d→%d, transactions %d→%d",
             r_users["rows_in"], r_users["rows_out"], r_txns["rows_in"], r_txns["rows_out"])
    return report
