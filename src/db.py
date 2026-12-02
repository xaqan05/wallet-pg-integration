"""SQLAlchemy vasitəsilə PostgreSQL-ə bağlantı."""
import logging
import time
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from .config import DATABASE_URL, SQL_DIR

log = logging.getLogger(__name__)


def get_engine(url: str | None = None, **kwargs) -> Engine:
    """Bağlantı hovuzu (connection pool) olan Engine yaradır.

    pool_pre_ping: hovuzdakı köhnəlmiş bağlantıları istifadədən əvvəl yoxlayır.
    pool_size/max_overflow: paralel köçürmə təcrübəsində 50 axın eyni anda işləyir.
    """
    options = {"pool_pre_ping": True, "pool_size": 20, "max_overflow": 40}
    options.update(kwargs)
    return create_engine(url or DATABASE_URL, **options)


def wait_for_db(engine: Engine, retries: int = 30, delay: float = 1.0) -> None:
    """Baza hazır olana qədər gözləyir (Docker-də konteyner yeni qalxanda lazımdır)."""
    for attempt in range(1, retries + 1):
        try:
            with engine.connect() as conn:
                version = conn.execute(text("SELECT version()")).scalar_one()
            log.info("PostgreSQL hazırdır: %s", version.split(",")[0])
            return
        except OperationalError:
            log.warning("Baza hələ hazır deyil (cəhd %d/%d)...", attempt, retries)
            time.sleep(delay)
    raise RuntimeError("PostgreSQL-ə qoşulmaq mümkün olmadı")


def run_sql_file(engine: Engine, path: Path) -> None:
    """SQL faylını bir tranzaksiyada icra edir."""
    sql = Path(path).read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)
    log.info("SQL faylı icra olundu: %s", Path(path).name)


def create_schema(engine: Engine) -> None:
    run_sql_file(engine, SQL_DIR / "01_schema.sql")


def load_named_queries(path: Path | None = None) -> dict[str, str]:
    """`-- name: xxx` markerləri ilə ayrılmış sorğuları lüğətə çevirir."""
    path = path or SQL_DIR / "02_analytics.sql"
    queries: dict[str, list[str]] = {}
    current = None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("-- name:"):
            current = line.split(":", 1)[1].strip()
            queries[current] = []
        elif current:
            queries[current].append(line)
    return {k: "\n".join(v).strip().rstrip(";") for k, v in queries.items()}
