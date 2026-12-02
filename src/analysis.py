"""NumPy və Pandas ilə statistik təhlil, analitik SQL sorğuları və qrafiklər."""
import json
import logging

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import charts
from .config import RESULTS_DIR
from .db import load_named_queries

log = logging.getLogger(__name__)
SQL_OUT = RESULTS_DIR / "sql"
STATS_OUT = RESULTS_DIR / "stats"


def numpy_stats(values: np.ndarray) -> dict:
    """Əsas statistik göstəricilər bilavasitə NumPy ilə hesablanır."""
    q25, q75, q95 = np.percentile(values, [25, 75, 95])
    mean = float(np.mean(values))
    std = float(np.std(values, ddof=1))
    return {
        "count": int(values.size), "sum": round(float(np.sum(values)), 2),
        "mean": round(mean, 2), "median": round(float(np.median(values)), 2),
        "std": round(std, 2), "variance": round(float(np.var(values, ddof=1)), 2),
        "min": round(float(np.min(values)), 2), "max": round(float(np.max(values)), 2),
        "q25": round(float(q25), 2), "q75": round(float(q75), 2), "p95": round(float(q95), 2),
        "cv_pct": round(100 * std / mean, 1),        # variasiya əmsalı
    }


def run_sql(engine: Engine) -> dict[str, pd.DataFrame]:
    SQL_OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    with engine.connect() as conn:
        for name, sql in load_named_queries().items():
            df = pd.read_sql(text(sql), conn)
            df.to_csv(SQL_OUT / f"{name}.csv", index=False)
            out[name] = df
            log.info("SQL %-24s → %d sətir", name, len(df))
    return out


def run(engine: Engine) -> dict:
    STATS_OUT.mkdir(parents=True, exist_ok=True)
    with engine.connect() as conn:
        tx = pd.read_sql(text("""
            SELECT t.txn_id, t.txn_type, t.amount::float AS amount, t.status, t.failure_reason,
                   t.merchant_category, t.created_at, w.currency, u.city
            FROM transactions t
            JOIN wallets w ON w.wallet_id = t.wallet_id
            JOIN users u   ON u.user_id   = w.user_id"""), conn)

    ok = tx[(tx["status"] == "success") & (tx["currency"] == "AZN")]
    amounts = ok["amount"].to_numpy()

    # --- NumPy: ümumi və növ üzrə statistika
    overall = numpy_stats(amounts)
    by_type = {t: numpy_stats(g["amount"].to_numpy()) for t, g in ok.groupby("txn_type")}

    # --- Pandas: groupby və pivot_table
    tx["month"] = tx["created_at"].dt.to_period("M").astype(str)
    status_by_type = (tx.groupby(["txn_type", "status"]).size().unstack(fill_value=0))
    pivot = pd.pivot_table(ok, values="amount", index=ok["created_at"].dt.month, columns="txn_type",
                           aggfunc="sum", fill_value=0).round(2)
    pivot.index.name = "month"
    hour_profile = tx.groupby(tx["created_at"].dt.hour).size()
    weekday_profile = tx.groupby(tx["created_at"].dt.dayofweek).size()

    status_by_type.to_csv(STATS_OUT / "status_by_type.csv")
    pivot.to_csv(STATS_OUT / "pivot_month_type_azn.csv")
    hour_profile.to_csv(STATS_OUT / "transactions_by_hour.csv", header=["count"])
    weekday_profile.to_csv(STATS_OUT / "transactions_by_weekday.csv", header=["count"])

    stats = {"overall_success_azn": overall, "by_type_success_azn": by_type,
             "transactions_total": int(len(tx)),
             "success_share_pct": round(100 * (tx["status"] == "success").mean(), 2),
             "peak_hour": int(hour_profile.idxmax()),
             "busiest_weekday_0_mon": int(weekday_profile.idxmax())}
    with open(STATS_OUT / "numpy_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    log.info("NumPy statistikası: orta=%.2f, median=%.2f, std=%.2f",
             overall["mean"], overall["median"], overall["std"])

    # --- Analitik SQL sorğuları
    sql = run_sql(engine)

    # --- Qrafiklər
    charts.monthly_turnover(sql["q1_monthly_turnover"])
    charts.amount_distribution(amounts, overall["mean"], overall["median"])
    charts.failure_by_type(sql["q3_failure_by_type"])
    charts.city_balances(sql["q4_city_balances"])
    charts.merchant_categories(sql["q6_merchant_categories"])
    log.info("Qrafiklər yaradıldı: results/charts/")
    return {"stats": stats, "consistency": sql["q7_balance_consistency"].to_dict(orient="records")[0]}
