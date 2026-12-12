"""Общие настройки тестов.

Тесты проката работают с отдельной базой car_rental_test (создаётся автоматически
на том же сервере, что указан в DATABASE_URL), чтобы не трогать рабочую car_rental.
Перед каждым тестом схема и учебные данные из db/02_schema.sql и db/03_data.sql
загружаются заново. Текущее время фиксировано: 17.11.2026 12:00 (учебное время из ТЗ).
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from psycopg.conninfo import conninfo_to_dict, make_conninfo  # noqa: E402

BASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/car_rental")
TEST_DB = conninfo_to_dict(BASE_URL).get("dbname", "car_rental") + "_test"
TEST_URL = make_conninfo(BASE_URL, dbname=TEST_DB)

# До импорта приложения: тестовая БД, учебное время, высокий лимит запросов
os.environ["DATABASE_URL"] = TEST_URL
os.environ["APP_NOW"] = "2026-11-17T12:00:00+03:00"
os.environ["RATE_LIMIT_REQUESTS"] = "1000000"

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)

ADMIN = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001"
OPERATOR = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002"
IVANOV = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003"
PETROVA = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004"
SIDOROV = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa005"
CAR1, CAR2, CAR3, CAR4, CAR5 = (f"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb00{i}" for i in range(1, 6))
R1, R2, R3, R4 = (f"cccccccc-cccc-4ccc-8ccc-ccccccccc00{i}" for i in range(1, 5))
PASSWORD = "User12345!"


def _sql(name: str) -> str:
    return (ROOT / "db" / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def database():
    with psycopg.connect(make_conninfo(BASE_URL, dbname="postgres"), autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,)).fetchone():
            conn.execute(f'CREATE DATABASE "{TEST_DB}" ENCODING \'UTF8\' TEMPLATE template0')
    return TEST_URL


@pytest.fixture
def db(database):
    """Свежая схема и учебные данные перед тестом."""
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(_sql("02_schema.sql"))
        conn.execute(_sql("03_data.sql"))
    return database


@pytest.fixture
def client(db):
    from app.main import app
    return TestClient(app)


def h(user_id: str) -> dict:
    return {"X-User-Id": user_id}


def sql(database: str, query: str, params=()):
    with psycopg.connect(database, autocommit=True, options="-c search_path=rental") as conn:
        cur = conn.execute(query, params)
        return cur.fetchall() if cur.description else None
