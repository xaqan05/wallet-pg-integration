"""Layihənin giriş nöqtəsi.

İstifadə:
    python -m src.main all          # bütün mərhələlər ardıcıl
    python -m src.main load analyze # bir neçə mərhələ
    python -m src.main generate     # yalnız dataset yaratmaq
    python -m src.main clean | load | analyze | crud | transfer | upsert | benchmark
"""
import argparse
import json
import logging
import time
from decimal import Decimal

from sqlalchemy.orm import Session

from . import analysis, benchmark, charts, clean, crud, generate_data, load, transfer, upsert
from .config import RESULTS_DIR
from .db import get_engine, wait_for_db
from .logging_setup import setup_logging

log = logging.getLogger("main")


def step_generate(_engine=None):
    # SEED sabit olduğu üçün hər dəfə eyni dataset yaranır (təkrarlanan nəticə)
    generate_data.generate()


def step_clean(_engine=None):
    clean.run()


def step_load(engine):
    stats = load.load_all(engine)
    log.info("Cədvəllərdəki sətirlər: %s", load.table_counts(engine))
    return stats


def step_analyze(engine):
    res = analysis.run(engine)
    c = res["consistency"]
    log.info("Balans uyğunluğu: %s pul kisəsi yoxlandı, uyğunsuzluq = %s",
             c["wallets_checked"], c["mismatches"])
    return res


def step_crud(engine):
    crud.run_demo(engine)


def _demo_wallets(engine) -> tuple[int, int]:
    """Nümayiş üçün iki ayrıca istifadəçi və AZN pul kisəsi yaradır."""
    with Session(engine) as s, s.begin():
        a = crud.create_user(s, "Demo Göndərən", f"demo.sender.{time.time_ns()}@example.az", "Bakı")
        b = crud.create_user(s, "Demo Alan", f"demo.receiver.{time.time_ns()}@example.az", "Bakı")
        return a.wallets[0].wallet_id, b.wallets[0].wallet_id


def step_transfer(engine):
    lines = []

    def say(msg):
        log.info(msg)
        lines.append(msg)

    src, dst = _demo_wallets(engine)
    run = time.strftime("%H%M%S")
    transfer.set_balance(engine, src, Decimal("500.00"))
    say(f"Başlanğıc: {transfer.balances(engine, src, dst)}")

    r = transfer.transfer_funds(engine, src, dst, "120.50", external_id=f"DEMO-{run}-1")
    say(f"1) Uğurlu köçürmə 120.50 → {r}; balanslar: {transfer.balances(engine, src, dst)}")

    r = transfer.transfer_funds(engine, src, dst, "120.50", external_id=f"DEMO-{run}-1")
    say(f"2) Eyni external_id ilə təkrar sorğu → {r}; balans dəyişmədi: {transfer.balances(engine, src, dst)}")

    try:
        transfer.transfer_funds(engine, src, dst, "10000", external_id=f"DEMO-{run}-2")
    except transfer.InsufficientFunds as e:
        say(f"3) Balans çatmır → ROLLBACK: {e}; balanslar: {transfer.balances(engine, src, dst)}")

    try:
        transfer.transfer_funds(engine, src, dst, "50", external_id=f"DEMO-{run}-3", fail_after_debit=True)
    except transfer.SimulatedCrash as e:
        say(f"4) Pul çıxıldıqdan sonra xəta → ROLLBACK: {e}; balanslar: {transfer.balances(engine, src, dst)}")

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    try:
        with engine.begin() as conn:
            conn.execute(text("UPDATE wallets SET balance = balance - 100000 WHERE wallet_id = :w"), {"w": src})
    except IntegrityError as e:
        say(f"5) Birbaşa SQL ilə mənfi balans cəhdi → CHECK məhdudiyyəti işlədi: "
            f"{type(e.orig).__name__}; balanslar: {transfer.balances(engine, src, dst)}")

    res = transfer.concurrency_experiment(engine, src, dst)
    say(f"6) Paralel təcrübə: {json.dumps(res, ensure_ascii=False)}")
    charts.concurrency(res)
    (RESULTS_DIR / "transfer_demo.txt").write_text("\n".join(lines), encoding="utf-8")
    with open(RESULTS_DIR / "concurrency.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)


def step_upsert(engine):
    res = upsert.run_demo(engine)
    with open(RESULTS_DIR / "upsert_demo.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)


def step_benchmark(engine):
    df = benchmark.run(engine)
    df.to_csv(RESULTS_DIR / "insert_benchmark.csv", index=False)
    charts.insert_benchmark(df)
    charts.insert_scaling(df)


STEPS = {
    "generate": step_generate, "clean": step_clean, "load": step_load, "analyze": step_analyze,
    "crud": step_crud, "transfer": step_transfer, "upsert": step_upsert, "benchmark": step_benchmark,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="E-wallet: Python və PostgreSQL inteqrasiyası")
    parser.add_argument("steps", choices=[*STEPS, "all"], nargs="*", default=["all"],
                        help="bir və ya bir neçə mərhələ; default: all")
    args = parser.parse_args()
    setup_logging()

    engine = get_engine()
    wait_for_db(engine)
    names = list(STEPS) if "all" in args.steps else args.steps
    t_all = time.perf_counter()
    for name in names:
        t0 = time.perf_counter()
        log.info("────────── Mərhələ: %s ──────────", name)
        try:
            STEPS[name](engine)
        except Exception:
            log.exception("Mərhələ uğursuz oldu: %s", name)
            raise SystemExit(1)
        log.info("Mərhələ %s bitdi (%.1f san)", name, time.perf_counter() - t0)
    log.info("Hamısı hazırdır (%.1f san). Nəticələr: results/", time.perf_counter() - t_all)


if __name__ == "__main__":
    main()
