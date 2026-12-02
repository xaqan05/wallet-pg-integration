# Python və PostgreSQL inteqrasiyası: elektron pul kisəsi sistemi

**Sərbəst iş №6** · Fənn: Python ilə data mühəndisliyi
Tələbə: İsmayılov Xaqan · Qrup: M666a8 · Müəllim: Rizvanova Mülayim
Azərbaycan Texniki Universiteti · 2026

Layihədə Python (SQLAlchemy 2, psycopg 3, Pandas, NumPy) və PostgreSQL 16 inteqrasiyası
real tətbiq sahəsi olan **elektron pul kisəsi (e-wallet)** nümunəsində göstərilir:
5 000 istifadəçi, 6 643 pul kisəsi, 66 011 əməliyyat və 8 656 köçürmə.

## Nə göstərilir

| Tələb | Harada |
|---|---|
| ≥ 5 000 qeydlik məlumat | `data/raw/` — 5 000 istifadəçi, 66 011 əməliyyat |
| SQLAlchemy ilə bağlantı | `src/db.py`, `src/models.py` |
| NumPy və Pandas ilə emal və statistika | `src/clean.py`, `src/analysis.py` |
| DataFrame → PostgreSQL | `src/load.py` (`to_sql`), `src/benchmark.py` (5 üsul) |
| INSERT, UPDATE, DELETE, SELECT | `src/crud.py` |
| Transaction, Commit, Rollback | `src/transfer.py` |
| UPSERT | `src/upsert.py` (`ON CONFLICT DO UPDATE / DO NOTHING`) |
| Analitik SQL sorğuları (7 ədəd) | `sql/02_analytics.sql` |
| Testlər (26 test) | `tests/` |
| Qrafiklər (8 ədəd) | `results/charts/` |

## Tez başlanğıc (Docker ilə, tövsiyə olunur)

Yalnız [Docker Desktop](https://www.docker.com/products/docker-desktop/) lazımdır.

```bash
docker compose up --build              # baza qalxır, bütün mərhələlər icra olunur (~5 dəq)
docker compose run --rm app pytest     # 26 avtomatik test
docker compose down -v                 # konteynerləri və bazanı silmək
```

- PostgreSQL konteyneri hostda **5433** portunda açılır (lokal PostgreSQL 5432 ilə toqquşmasın deyə).
  DBeaver/pgAdmin ilə qoşulmaq: `localhost:5433`, baza `wallet`, istifadəçi `wallet`, parol `wallet`.
- `app` servisi bazanın hazır olmasını gözləyir (`healthcheck`), sonra işə düşür.
- Ayrıca mərhələ: `docker compose run --rm app python -m src.main transfer`

## Docker olmadan (lokal PostgreSQL ilə)

```bash
python -m venv .venv && .venv\Scripts\activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                              # parolu öz parolunuzla dəyişin
psql -U postgres -c "CREATE DATABASE wallet"
python -m src.main all
pytest
```

## Mərhələlər (`python -m src.main <mərhələ>`)

| Mərhələ | Nə edir |
|---|---|
| `generate` | Sintetik dataset yaradır və ona real "çirk" əlavə edir (dublikatlar, fərqli formatlar, boş və səhv dəyərlər). `SEED=42` olduğu üçün nəticə hər dəfə eynidir |
| `clean` | Pandas ilə təmizləmə; hesabat `results/cleaning_report.json` |
| `load` | Sxemi yaradır (`sql/01_schema.sql`) və DataFrame-ləri bir tranzaksiyada PostgreSQL-ə yazır |
| `analyze` | NumPy statistikası, `groupby` / `pivot_table`, 7 analitik SQL sorğusu, 5 qrafik |
| `crud` | INSERT, SELECT, UPDATE, DELETE nümayişi |
| `transfer` | Commit, Rollback, idempotentlik, CHECK məhdudiyyəti, 50 paralel köçürmə təcrübəsi |
| `upsert` | `ON CONFLICT DO UPDATE` və `DO NOTHING` |
| `benchmark` | 5 yazma üsulunun sürət müqayisəsi (1 000 / 5 000 / 20 000 sətir) |

## Verilənlər bazasının sxemi

```mermaid
erDiagram
    users ||--o{ wallets : "sahibdir"
    wallets ||--o{ transactions : "hərəkətlər"
    wallets ||--o{ transfers : "göndərir / alır"
    transfers ||--o{ transactions : "2 sətir yaradır"
    users { bigint user_id PK
            text email UK
            text city }
    wallets { bigint wallet_id PK
              bigint user_id FK
              char currency
              numeric balance "CHECK >= 0" }
    transfers { bigint transfer_id PK
                text external_id UK
                bigint from_wallet_id FK
                bigint to_wallet_id FK }
    transactions { bigint txn_id PK
                   text external_id UK
                   bigint wallet_id FK
                   text txn_type
                   numeric amount }
```

Əsas qaydalar verilənlər bazası səviyyəsində qorunur: `balance >= 0` (CHECK),
`UNIQUE (user_id, currency)`, `external_id UNIQUE` (idempotentlik), `ON DELETE CASCADE`.

## Əsas nəticələr

- **Təmizləmə:** 66 963 xam əməliyyatdan 952 sətir çıxarıldı (dublikat, boş/mənfi məbləğ,
  yetim sətir, naməlum növ); 1 976 vergüllü məbləğ və 1 973 fərqli formatlı tarix düzəldildi.
  Yüklənmədən sonra 6 643 pul kisəsinin hamısında balans əməliyyatların cəminə bərabərdir (0 uyğunsuzluq).
- **Rollback:** balans çatmayanda və pul çıxıldıqdan sonra sistem xətası olanda heç bir balans dəyişmir.
- **Paralel köçürmə (50 axın × 10 AZN):** kilidsiz variantda göndərənin balansı 500 əvəzinə
  980 AZN qaldı, alana isə 500 əvəzinə 30 AZN çatdı; sistemdəki ümumi pul 1 000-dən 1 010-a
  çıxdı (lost update). `SELECT ... FOR UPDATE` ilə nəticə tam düzgündür: 500 / 500.
  Kilidsiz variantın rəqəmləri hər icrada bir az fərqlənir, çünki axınların sırası təsadüfidir.
- **UPSERT:** 1 000 sətirlik paket: 300 əlavə, 400 yeniləmə, 300 toxunulmaz; eyni paket ikinci dəfə: 0 dəyişiklik.
- **Yazma sürəti (20 000 sətir):** hər sətir ayrıca COMMIT 59.7 san; executemany 1.12 san;
  `COPY` 0.13 san, yəni ən yavaş üsuldan **~450 dəfə** sürətli.

## Qovluq strukturu

```
├── docker-compose.yml, Dockerfile   # PostgreSQL 16 + Python 3.12
├── requirements.txt, .env.example
├── sql/        01_schema.sql (sxem), 02_analytics.sql (analitik sorğular)
├── src/        Python kodu (mərhələlər yuxarıdakı cədvəldə)
├── tests/      pytest testləri (ayrıca müvəqqəti sxemdə işləyir)
├── data/raw/   xam dataset: users.csv, wallets.json, transactions.csv, transfers.csv
├── data/clean/ təmizlənmiş dataset
└── results/    qrafiklər, SQL nəticələri, statistika, loglar, test hesabatı
```
