"""Layihənin ümumi konfiqurasiyası: yollar və verilənlər bazası ünvanı."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

# Docker-də DATABASE_URL docker-compose.yml-dən gəlir.
# Docker olmadan işə salanda .env faylından və ya aşağıdakı standart dəyərdən götürülür.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://wallet:wallet@localhost:5433/wallet",
)

DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
SQL_DIR = ROOT_DIR / "sql"
RESULTS_DIR = ROOT_DIR / "results"
CHARTS_DIR = RESULTS_DIR / "charts"
LOGS_DIR = RESULTS_DIR / "logs"

SEED = 42

for _d in (RAW_DIR, CLEAN_DIR, RESULTS_DIR, CHARTS_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
