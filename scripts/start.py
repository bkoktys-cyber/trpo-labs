"""Запуск сервера внутри Docker-контейнера (ЛР5).

1. Ждёт, пока PostgreSQL начнёт принимать подключения (до 60 с).
2. Если в базе ещё нет таблиц — создаёт схему rental и загружает учебные данные.
3. Запускает uvicorn на порту из переменной PORT (по умолчанию 8000).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DATABASE_URL  # noqa: E402


def wait_for_db(timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            with psycopg.connect(DATABASE_URL, connect_timeout=3):
                print("PostgreSQL доступен", flush=True)
                return
        except psycopg.OperationalError as exc:
            if time.monotonic() > deadline:
                raise SystemExit(f"Не удалось подключиться к PostgreSQL: {exc}")
            print("Жду PostgreSQL...", flush=True)
            time.sleep(2)


def main() -> None:
    wait_for_db()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "init_db.py"), "--no-create-db", "--if-empty"],
                   check=True)
    port = int(os.getenv("PORT", "8000"))
    # proxy_headers: за прокси облачной платформы IP клиента берётся из X-Forwarded-For
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
