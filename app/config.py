"""Настройки приложения. Значения берутся из переменных окружения или файла .env."""

import os

from dotenv import load_dotenv

load_dotenv()

# Строка подключения к PostgreSQL. Пароль postgres — тот, что задан при установке.
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/car_rental")

# Схема, в которой лежат таблицы проката.
DB_SCHEMA = os.getenv("DB_SCHEMA", "rental")

# Ограничение частоты запросов (middleware 429): не больше N запросов за окно в секундах.
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "60"))
RATE_LIMIT_WINDOW = float(os.getenv("RATE_LIMIT_WINDOW", "60"))

# «Учебное время» из ТЗ: если задано, сервер считает текущим этот момент
# (например 2026-11-17T12:00:00+03:00). Пусто — используется реальное время.
APP_NOW = os.getenv("APP_NOW", "").strip() or None
