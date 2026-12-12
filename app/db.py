"""Подключение к PostgreSQL."""

from collections.abc import Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import DATABASE_URL, DB_SCHEMA


def connect() -> psycopg.Connection:
    """Новое подключение: строки как dict, схема rental, время по Минску.

    autocommit=True — каждая операция чтения сразу завершена, а изменения
    выполняются в явных блоках `with conn.transaction():`.
    """
    return psycopg.connect(
        DATABASE_URL,
        autocommit=True,
        row_factory=dict_row,
        options=f"-c search_path={DB_SCHEMA},public -c TimeZone=Europe/Minsk",
    )


def get_db() -> Iterator[psycopg.Connection]:
    """Зависимость FastAPI: одно подключение на запрос."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
