# ТРПО — лабораторные работы №3 и №4

- **ЛР3** — вариант 28: проверка строки на палиндром, `POST /api/v1/palindrome`, консольный клиент `client.py`.
- **ЛР4** — серверное ПО «Прокат автомобилей» по ТЗ Кажан Н.М.: 28 методов REST API, PostgreSQL,
  два middleware (403 FORBIDDEN и 429 TOO MANY REQUESTS), документация `openapi.yaml`.

Стек: Python 3.12+, FastAPI, Uvicorn, PostgreSQL 16, psycopg 3, bcrypt.

## Структура

```
app/
  main.py            приложение FastAPI, подключение middleware и маршрутов
  middleware.py      AccessControlMiddleware (401/403) и RateLimitMiddleware (429)
  routers/           auth, dictionaries, cars, rentals, staff (ЛР4), palindrome (ЛР3)
  schemas.py         модели запросов и ответов
  logic.py           расчёт стоимости, доступность, проверка удостоверения
  db.py, config.py, clock.py, errors.py, security.py, docs.py
db/
  01_create_database.sql   создание БД car_rental
  02_schema.sql            схема rental, 9 таблиц, ограничения, индексы, триггеры
  03_data.sql              учебные данные из ТЗ
scripts/
  init_db.py               развёртывание БД одной командой
  export_openapi.py        выгрузка openapi.yaml
tests/                     автотесты ЛР3 и ЛР4
openapi.yaml               документация API
```

## Запуск (Git Bash, Windows)

```bash
cd /c/Projects/trpo-labs
python -m venv .venv                 # если окружения ещё нет
source .venv/Scripts/activate
pip install -r requirements.txt

cp .env.example .env                 # и вписать в .env свой пароль postgres
python scripts/init_db.py            # создать БД car_rental, таблицы и данные
uvicorn app.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs · OpenAPI: http://127.0.0.1:8000/openapi.json

База разворачивается и SQL-скриптами вручную (pgAdmin → Query Tool): `db/01_create_database.sql` в базе
`postgres`, затем `db/02_schema.sql` и `db/03_data.sql` в базе `car_rental`.

## Учётные записи из ТЗ (пароль у всех `User12345!`)

| Роль | Email | X-User-Id |
|---|---|---|
| Администратор | admin@rental.example | aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001 |
| Оператор | operator@rental.example | aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002 |
| Клиент | ivanov@rental.example | aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003 |
| Клиент (вход не выполнен) | petrova@rental.example | aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004 |
| Клиент (email не подтверждён) | sidorov@rental.example | aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa005 |

## Пример

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/rentals \
  -H "X-User-Id: aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003" -H "Content-Type: application/json" \
  -d '{"carId": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001", "startAt": "2026-11-20T10:00:00+03:00", "endAt": "2026-11-22T10:00:00+03:00"}'
```

## Тесты

```bash
pytest -q
```

Тесты проката создают отдельную базу `car_rental_test` и перед каждым тестом загружают в неё схему и данные,
рабочая база `car_rental` не меняется.

## Документация

```bash
python scripts/export_openapi.py     # обновить openapi.yaml
```

## ЛР5. Развёртывание в Docker

Нужен Docker Desktop. Из корня проекта:

```bash
docker compose up -d --build      # собрать образ сервера и запустить сервер + PostgreSQL
docker compose ps                 # оба контейнера должны быть Up (db — healthy)
```

* API: http://localhost:8000/api/v1/cars
* Документация (Swagger): http://localhost:8000/docs
* База в контейнере: `docker exec -it car_rental_db psql -U postgres -d car_rental`
  (снаружи — порт 5433, пользователь/пароль postgres/postgres)
* Примеры INSERT/UPDATE/DELETE/SELECT:
  `docker exec -i car_rental_db psql -U postgres -d car_rental < db/04_crud_examples.sql`

При первом запуске PostgreSQL сам выполняет `db/02_schema.sql` и `db/03_data.sql`.
Сервер при старте (`scripts/start.py`) ждёт базу и, если таблиц нет, загружает их сам —
так же он разворачивает базу в облаке.

Образ на Docker Hub: `bkoktys/car-rental-api:1.0`

```bash
docker login
docker push bkoktys/car-rental-api:1.0
```

Деплой на Render: Web Service из образа `docker.io/bkoktys/car-rental-api:1.0`,
переменные окружения `DATABASE_URL` (Internal Database URL базы Render Postgres) и `APP_NOW`.
