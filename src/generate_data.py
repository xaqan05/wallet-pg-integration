"""Sintetik, amma real davranışa yaxın e-wallet dataset-inin yaradılması.

Real bank məlumatları məxfi olduğu üçün dataset simulyasiya ilə yaradılır:
- 5 000 istifadəçi, ~6 700 pul kisəsi, ~60 000 əməliyyat (2025-ci il);
- hər əməliyyat ardıcıl simulyasiya olunur: balans çatmayanda əməliyyat
  "insufficient_funds" səbəbi ilə uğursuz olur, yəni balanslar məntiqli qalır;
- sonra məlumatlara real sistemlərdə rast gəlinən "çirk" əlavə olunur
  (dublikatlar, fərqli formatlar, boş və səhv dəyərlər) ki, təmizləmə mərhələsi
  real iş görsün.

Fayllar üç formatda saxlanılır: users.csv, wallets.json, transactions.csv, transfers.csv.
"""
import json
import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .config import RAW_DIR, SEED

log = logging.getLogger(__name__)

N_USERS = 5_000
N_EVENTS = 52_000           # köçürmələr iki sətir yaratdığı üçün cəmi ~60 000 əməliyyat olur
YEAR_START = datetime(2025, 1, 1)
YEAR_END = datetime(2025, 12, 31, 23, 59, 59)

MALE = ["Əli", "Vüsal", "Rəşad", "Elvin", "Kamran", "Orxan", "Tural", "Fərid", "Nicat", "Murad",
        "Elçin", "Səbuhi", "Ramil", "Anar", "Ceyhun", "Ruslan", "Emil", "Nurlan", "Samir", "Fuad"]
FEMALE = ["Aysel", "Günel", "Nərmin", "Leyla", "Səbinə", "Aynur", "Fidan", "Lalə", "Nigar", "Ülviyyə",
          "Sevinc", "Aytən", "Könül", "Gülnar", "Zəhra", "Mələk", "Nurlana", "Şəbnəm", "Xədicə", "İlahə"]
SURNAMES = ["Məmmədov", "Əliyev", "Həsənov", "Hüseynov", "Quliyev", "İsmayılov", "Abdullayev",
            "Cəfərov", "Rəhimov", "Kərimov", "Nəsirov", "Babayev", "Orucov", "Səfərov", "Qasımov",
            "Vəliyev", "Mustafayev", "Əhmədov", "Süleymanov", "Zeynalov"]
CITIES = ["Bakı", "Sumqayıt", "Gəncə", "Mingəçevir", "Şirvan", "Lənkəran", "Şəki", "Naxçıvan",
          "Quba", "Xırdalan"]
CITY_P = [0.55, 0.10, 0.09, 0.04, 0.03, 0.04, 0.04, 0.04, 0.03, 0.04]
# Real sistemlərdə eyni şəhər müxtəlif yazılışlarla gəlir
CITY_VARIANTS = {"Bakı": ["Baku", "BAKI", " bakı "], "Gəncə": ["Gence", "GƏNCƏ"],
                 "Sumqayıt": ["Sumqayit", "sumqayıt"], "Şəki": ["Sheki"], "Lənkəran": ["Lenkeran"]}
DOMAINS = ["gmail.com", "mail.ru", "box.az", "outlook.com", "yahoo.com"]
OPERATORS = ["50", "51", "55", "70", "77", "99", "10"]
MERCHANTS = ["Market", "Restoran", "Nəqliyyat", "Kommunal", "Onlayn alış-veriş",
             "Mobil rabitə", "Əyləncə", "Səhiyyə"]
MERCHANT_P = [0.27, 0.14, 0.15, 0.10, 0.13, 0.09, 0.07, 0.05]

TRANSLIT = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ş": "sh", "ç": "ch",
                          "ğ": "g", "İ": "i", "Ə": "e", "Ş": "sh", "Ç": "ch", "Ü": "u", "Ö": "o"})

# Əməliyyat növləri və məbləğ paylanmaları (loq-normal: kiçik məbləğlər çox, böyüklər az)
TYPE_P = {"deposit": 0.30, "payment": 0.42, "withdrawal": 0.11, "transfer": 0.17}
AMOUNT_PARAMS = {"deposit": (np.log(70), 0.85), "payment": (np.log(18), 1.0),
                 "withdrawal": (np.log(60), 0.8), "transfer": (np.log(35), 0.95)}
CURRENCY_SCALE = {"AZN": 1.0, "USD": 0.59, "EUR": 0.54}


def _phone(rng: np.random.Generator) -> str:
    return f"+994{rng.choice(OPERATORS)}{rng.integers(1_000_000, 9_999_999)}"


def _make_users(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    used_emails = set()
    reg_start = datetime(2023, 1, 1)
    reg_span = (datetime(2024, 12, 31) - reg_start).total_seconds()
    for uid in range(1, N_USERS + 1):
        female = rng.random() < 0.48
        first = rng.choice(FEMALE if female else MALE)
        last = rng.choice(SURNAMES) + ("a" if female else "")
        base = f"{first.lower().translate(TRANSLIT)}.{last.lower().translate(TRANSLIT)}"
        email = f"{base}{rng.integers(1, 999)}@{rng.choice(DOMAINS)}"
        while email in used_emails:
            email = f"{base}{rng.integers(1000, 99999)}@{rng.choice(DOMAINS)}"
        used_emails.add(email)
        rows.append({
            "user_id": uid,
            "full_name": f"{first} {last}",
            "email": email,
            "phone": _phone(rng),
            "city": rng.choice(CITIES, p=CITY_P),
            "registered_at": reg_start + timedelta(seconds=float(rng.random() * reg_span)),
            "is_active": bool(rng.random() < 0.97),
        })
    return pd.DataFrame(rows)


def _make_wallets(rng: np.random.Generator, users: pd.DataFrame) -> pd.DataFrame:
    rows = []
    wid = 1
    for uid in users["user_id"]:
        currencies = ["AZN"]
        if rng.random() < 0.25:
            currencies.append("USD")
        if rng.random() < 0.08:
            currencies.append("EUR")
        for cur in currencies:
            rows.append({"wallet_id": wid, "user_id": int(uid), "currency": cur})
            wid += 1
    return pd.DataFrame(rows)


def _event_times(rng: np.random.Generator, n: int) -> np.ndarray:
    """İl ərzində artan aktivlik + dekabr pikləri + gündüz saatlarında çox əməliyyat."""
    days = pd.date_range(YEAR_START, YEAR_END.date(), freq="D")
    month_w = np.array([1.00, 0.97, 1.05, 1.08, 1.12, 1.10, 1.06, 1.08, 1.18, 1.22, 1.28, 1.55])
    weekday_w = np.array([1.0, 1.0, 1.02, 1.05, 1.18, 1.25, 0.9])
    day_w = month_w[days.month - 1] * weekday_w[days.weekday]
    day_idx = rng.choice(len(days), size=n, p=day_w / day_w.sum())
    hour_w = np.array([1, 0.5, 0.3, 0.2, 0.2, 0.4, 1, 2.5, 4, 5, 5.5, 6, 7, 6.5, 6, 5.5,
                       5.5, 6, 6.5, 6.5, 5.5, 4.5, 3, 2], dtype=float)
    hours = rng.choice(24, size=n, p=hour_w / hour_w.sum())
    secs = rng.integers(0, 3600, size=n)
    times = days.values[day_idx] + hours.astype("timedelta64[h]") + secs.astype("timedelta64[s]")
    return np.sort(times)


def simulate(rng: np.random.Generator, wallets: pd.DataFrame):
    """Əməliyyatları zaman ardıcıllığı ilə simulyasiya edir və son balansları qaytarır."""
    wallet_ids = wallets["wallet_id"].to_numpy()
    currency_of = dict(zip(wallets["wallet_id"], wallets["currency"]))
    by_currency = {c: wallets.loc[wallets["currency"] == c, "wallet_id"].to_numpy()
                   for c in ("AZN", "USD", "EUR")}
    balance = {int(w): 0.0 for w in wallet_ids}

    # Hər pul kisəsinin aktivlik çəkisi fərqlidir (bəziləri çox, bəziləri az istifadə olunur)
    activity = rng.lognormal(0, 0.9, size=len(wallet_ids))
    activity[[currency_of[w] != "AZN" for w in wallet_ids]] *= 0.35
    activity /= activity.sum()

    txns, transfers = [], []
    txn_no = 0
    transfer_no = 0

    def new_ext() -> str:
        nonlocal txn_no
        txn_no += 1
        return f"TXN-{txn_no:07d}"

    # 1) Hər pul kisəsi ilin əvvəlində ilkin mədaxil alır
    opening_times = YEAR_START + pd.to_timedelta(rng.integers(0, 3 * 86400, size=len(wallet_ids)), unit="s")
    opening = sorted(zip(opening_times, wallet_ids), key=lambda x: x[0])

    events = []
    for t, w in opening:
        events.append((t, int(w), "opening"))
    chosen = rng.choice(wallet_ids, size=N_EVENTS, p=activity)
    for t, w in zip(_event_times(rng, N_EVENTS), chosen):
        events.append((pd.Timestamp(t), int(w), None))
    events.sort(key=lambda e: e[0])

    types = list(TYPE_P)
    type_p = np.array(list(TYPE_P.values()))
    for ts, w, kind in events:
        cur = currency_of[w]
        scale = CURRENCY_SCALE[cur]
        ttype = "deposit" if kind == "opening" else types[rng.choice(len(types), p=type_p)]
        mu, sigma = AMOUNT_PARAMS[ttype]
        if kind == "opening":
            mu += 0.9
        amount = round(max(0.5, float(rng.lognormal(mu, sigma)) * scale), 2)
        ts = ts.to_pydatetime().replace(microsecond=0)

        status, reason = "success", None
        r = rng.random()
        if r < 0.004:
            status = "pending"
        elif r < 0.019:
            status, reason = "failed", "technical_error"
        elif ttype != "deposit" and amount > balance[w]:
            status, reason = "failed", "insufficient_funds"

        if ttype == "transfer":
            candidates = by_currency[cur]
            to_w = int(candidates[rng.integers(len(candidates))])
            while to_w == w:
                to_w = int(candidates[rng.integers(len(candidates))])
            if status == "pending":            # köçürmə ya uğurlu, ya uğursuz olur
                status, reason = "failed", "technical_error"
            transfer_no += 1
            transfers.append({"transfer_id": transfer_no, "external_id": f"TRF-{transfer_no:06d}",
                              "from_wallet_id": w, "to_wallet_id": to_w, "amount": amount,
                              "status": status, "failure_reason": reason, "created_at": ts})
            txns.append({"external_id": new_ext(), "wallet_id": w, "txn_type": "transfer_out",
                         "amount": amount, "status": status, "failure_reason": reason,
                         "merchant_category": None, "transfer_id": transfer_no, "created_at": ts})
            if status == "success":
                balance[w] -= amount
                balance[to_w] += amount
                txns.append({"external_id": new_ext(), "wallet_id": to_w, "txn_type": "transfer_in",
                             "amount": amount, "status": "success", "failure_reason": None,
                             "merchant_category": None, "transfer_id": transfer_no, "created_at": ts})
            continue

        merchant = rng.choice(MERCHANTS, p=MERCHANT_P) if ttype == "payment" else None
        txns.append({"external_id": new_ext(), "wallet_id": w, "txn_type": ttype, "amount": amount,
                     "status": status, "failure_reason": reason, "merchant_category": merchant,
                     "transfer_id": None, "created_at": ts})
        if status == "success":
            balance[w] += amount if ttype == "deposit" else -amount
        balance[w] = round(balance[w], 2)

    for w in balance:
        balance[w] = round(balance[w], 2)
    return pd.DataFrame(txns), pd.DataFrame(transfers), balance


# ---------------------------------------------------------------- çirkləndirmə
def _dirty_users(rng, users: pd.DataFrame) -> pd.DataFrame:
    df = users.copy()
    df["registered_at"] = df["registered_at"].dt.strftime("%Y-%m-%d %H:%M:%S")
    n = len(df)
    # e-poçt: böyük hərf və boşluqlar
    idx = rng.choice(n, size=int(n * 0.05), replace=False)
    df.loc[idx, "email"] = "  " + df.loc[idx, "email"].str.upper() + " "
    # telefon: müxtəlif formatlar və boş dəyərlər
    def fmt(p: str, k: int) -> str:
        d = p[4:]
        return [f"+994 {d[:2]} {d[2:5]} {d[5:7]} {d[7:]}", f"0{d}", f"994{d}", f"({d[:2]}) {d[2:5]}-{d[5:]}"][k]
    idx = rng.choice(n, size=int(n * 0.30), replace=False)
    df.loc[idx, "phone"] = [fmt(p, int(rng.integers(4))) for p in df.loc[idx, "phone"]]
    idx = rng.choice(n, size=int(n * 0.02), replace=False)
    df.loc[idx, "phone"] = None
    # şəhər: fərqli yazılışlar və boş dəyərlər
    for city, variants in CITY_VARIANTS.items():
        mask = df.index[df["city"] == city]
        pick = rng.choice(mask, size=int(len(mask) * 0.08), replace=False)
        df.loc[pick, "city"] = [variants[int(rng.integers(len(variants)))] for _ in pick]
    idx = rng.choice(n, size=int(n * 0.01), replace=False)
    df.loc[idx, "city"] = None
    # tam təkrarlanan sətirlər
    dup = df.sample(n=120, random_state=SEED)
    return pd.concat([df, dup]).sample(frac=1, random_state=SEED).reset_index(drop=True)


def _dirty_transactions(rng, txns: pd.DataFrame, n_wallets: int) -> pd.DataFrame:
    df = txns.copy()
    df["created_at"] = df["created_at"].dt.strftime("%Y-%m-%d %H:%M:%S")
    df["amount"] = df["amount"].map(lambda x: f"{x:.2f}")
    df["transfer_id"] = df["transfer_id"].astype("Int64")
    n = len(df)
    # məbləğdə vergül (Avropa formatı), statusda böyük hərf, tarixdə başqa format
    idx = rng.choice(n, size=int(n * 0.03), replace=False)
    df.loc[idx, "amount"] = df.loc[idx, "amount"].str.replace(".", ",", regex=False)
    idx = rng.choice(n, size=int(n * 0.02), replace=False)
    df.loc[idx, "status"] = df.loc[idx, "status"].str.upper()
    idx = rng.choice(n, size=int(n * 0.03), replace=False)
    df.loc[idx, "created_at"] = pd.to_datetime(df.loc[idx, "created_at"]).dt.strftime("%d.%m.%Y %H:%M:%S")
    # səhv sətirlər: boş/mənfi məbləğ, mövcud olmayan pul kisəsi, naməlum növ
    junk = df.sample(n=160, random_state=SEED + 1).copy()
    junk["external_id"] = [f"BAD-{i:05d}" for i in range(len(junk))]
    junk["transfer_id"] = pd.NA
    q = len(junk) // 4
    junk.iloc[:q, junk.columns.get_loc("amount")] = None
    junk.iloc[q:2 * q, junk.columns.get_loc("amount")] = "-15.00"
    junk.iloc[2 * q:3 * q, junk.columns.get_loc("wallet_id")] = n_wallets + 100_000
    junk.iloc[3 * q:, junk.columns.get_loc("txn_type")] = "unknown"
    # təkrarlanan sətirlər (eyni external_id iki dəfə gəlir)
    dup = df.sample(frac=0.012, random_state=SEED + 2)
    return pd.concat([df, junk, dup]).sample(frac=1, random_state=SEED).reset_index(drop=True)


def generate() -> dict:
    rng = np.random.default_rng(SEED)
    users = _make_users(rng)
    wallets = _make_wallets(rng, users)
    txns, transfers, balance = simulate(rng, wallets)
    wallets["balance"] = wallets["wallet_id"].map(balance).round(2)

    raw_users = _dirty_users(rng, users)
    raw_txns = _dirty_transactions(rng, txns, len(wallets))
    raw_wallets = wallets.copy()
    idx = rng.choice(len(raw_wallets), size=int(len(raw_wallets) * 0.03), replace=False)
    raw_wallets.loc[idx, "currency"] = raw_wallets.loc[idx, "currency"].str.lower()
    raw_transfers = transfers.copy()
    raw_transfers["created_at"] = raw_transfers["created_at"].dt.strftime("%Y-%m-%d %H:%M:%S")
    raw_transfers = pd.concat([raw_transfers, raw_transfers.sample(n=40, random_state=SEED)])

    raw_users.to_csv(RAW_DIR / "users.csv", index=False, encoding="utf-8")
    with open(RAW_DIR / "wallets.json", "w", encoding="utf-8") as f:
        json.dump(raw_wallets.to_dict(orient="records"), f, ensure_ascii=False, indent=1)
    raw_txns.to_csv(RAW_DIR / "transactions.csv", index=False, encoding="utf-8")
    raw_transfers.to_csv(RAW_DIR / "transfers.csv", index=False, encoding="utf-8")

    summary = {"users_raw": len(raw_users), "wallets_raw": len(raw_wallets),
               "transactions_raw": len(raw_txns), "transfers_raw": len(raw_transfers),
               "transactions_true": len(txns), "transfers_true": len(transfers)}
    log.info("Dataset yaradıldı: %s", summary)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    generate()
