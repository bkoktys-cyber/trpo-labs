"""Выгрузка автогенерированной документации FastAPI (Swagger) в openapi.yaml.

Запуск из корня проекта:  python scripts/export_openapi.py
Подключение к БД не требуется.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402


def main() -> None:
    schema = app.openapi()
    target = ROOT / "openapi.yaml"
    with target.open("w", encoding="utf-8") as f:
        yaml.safe_dump(schema, f, allow_unicode=True, sort_keys=False, width=120)
    paths = schema["paths"]
    operations = sum(len(v) for v in paths.values())
    print(f"openapi.yaml: {len(paths)} путей, {operations} операций → {target}")


if __name__ == "__main__":
    main()
