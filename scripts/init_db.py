"""Быстрое развёртывание базы данных проката автомобилей.

Запуск из корня проекта (окружение .venv активно, параметры подключения — в .env):

    python scripts/init_db.py            # создать БД (если её нет), схему, таблицы и данные
    python scripts/init_db.py --recreate # удалить БД car_rental и развернуть заново
    python scripts/init_db.py --no-create-db --if-empty
                                         # для Docker и облака: база уже создана платформой,
                                         # таблицы и данные загружаются, только если их ещё нет

Скрипт по очереди выполняет файлы db/01_create_database.sql, db/02_schema.sql, db/03_data.sql.
"""

import argparse
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DATABASE_URL  # noqa: E402

DB_DIR = ROOT / "db"


def read_sql(name: str) -> str:
    return (DB_DIR / name).read_text(encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Развёртывание БД car_rental")
    parser.add_argument("--recreate", action="store_true", help="удалить базу и создать заново")
    parser.add_argument("--no-create-db", action="store_true",
                        help="не создавать базу (она уже есть: контейнер postgres или облачная платформа)")
    parser.add_argument("--if-empty", action="store_true",
                        help="загружать схему и данные, только если таблиц ещё нет")
    args = parser.parse_args()

    if args.no_create_db or args.if_empty:
        deploy_existing(args.if_empty)
        return

    params = conninfo_to_dict(DATABASE_URL)
    db_name = params.get("dbname", "car_rental")
    server_url = make_conninfo(DATABASE_URL, dbname="postgres")

    with psycopg.connect(server_url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone()
        if exists and args.recreate:
            conn.execute(f'DROP DATABASE "{db_name}" WITH (FORCE)')
            exists = None
            print(f"База {db_name} удалена")
        if not exists:
            sql = read_sql("01_create_database.sql").replace("car_rental", db_name)
            conn.execute(sql)
            print(f"База {db_name} создана")
        else:
            print(f"База {db_name} уже существует — пересоздаю схему rental")

    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(read_sql("02_schema.sql"))
        print("Схема rental и таблицы созданы")
        conn.execute(read_sql("03_data.sql"))
        print("Учебные данные загружены")
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM rental.accounts) AS accounts, (SELECT count(*) FROM rental.cars) AS cars, "
            "(SELECT count(*) FROM rental.rentals) AS rentals"
        ).fetchone()
        print(f"Готово: учётных записей {counts[0]}, автомобилей {counts[1]}, аренд {counts[2]}")


def deploy_existing(if_empty: bool) -> None:
    """Развёртывание в уже существующую базу (docker compose, Render и т. п.)."""
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        ready = conn.execute("SELECT to_regclass('rental.accounts') IS NOT NULL").fetchone()[0]
        if ready and if_empty:
            print("Таблицы rental уже есть — загрузка схемы и данных пропущена")
            return
        conn.execute(read_sql("02_schema.sql"))
        print("Схема rental и таблицы созданы")
        conn.execute(read_sql("03_data.sql"))
        print("Учебные данные загружены")


if __name__ == "__main__":
    main()
