-- =====================================================================
-- ЛР5. Примеры запросов INSERT / UPDATE / DELETE / SELECT
-- к базе car_rental, работающей в Docker-контейнере car_rental_db.
-- Запуск целиком:
--   docker exec -i car_rental_db psql -U postgres -d car_rental < db/04_crud_examples.sql
-- Скрипт можно выполнять повторно: в конце он удаляет то, что добавил.
-- =====================================================================

SET search_path TO rental, public;
SET TIME ZONE 'Europe/Minsk';

-- ---------- 1. SELECT: каталог автомобилей ----------
SELECT c.registration_number AS номер,
       b.name || ' ' || m.name AS автомобиль,
       c.year AS год,
       c.daily_rate AS цена_в_сутки,
       c.in_maintenance AS на_обслуживании
FROM cars c
JOIN car_models m ON m.id = c.model_id
JOIN car_brands b ON b.id = m.brand_id
ORDER BY c.daily_rate;

-- ---------- 2. INSERT: новая марка, модель и автомобиль ----------
INSERT INTO car_brands (id, name) VALUES (6, 'Skoda');
INSERT INTO car_models (id, brand_id, name) VALUES (16, 6, 'Octavia');
INSERT INTO cars (id, model_id, year, registration_number, transmission_code, fuel_code, seats, daily_rate)
VALUES ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb006', 16, 2024, '4321 MN-7', 'AUTOMATIC', 'GASOLINE', 5, 70.00);

SELECT registration_number, year, daily_rate FROM cars
WHERE id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb006';

-- ---------- 3. UPDATE: изменить цену и отправить на обслуживание ----------
UPDATE cars
SET daily_rate = 72.50, in_maintenance = true, updated_at = now()
WHERE id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb006';

SELECT registration_number, daily_rate, in_maintenance FROM cars
WHERE id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb006';

-- ---------- 4. SELECT: аренды с клиентом, автомобилем и стоимостью ----------
SELECT a.full_name AS клиент,
       b.name || ' ' || m.name AS автомобиль,
       r.status AS статус,
       to_char(r.start_at, 'DD.MM.YYYY HH24:MI') AS начало,
       to_char(r.end_at, 'DD.MM.YYYY HH24:MI') AS конец,
       GREATEST(1, ceil(extract(epoch FROM r.end_at - r.start_at) / 86400))::int AS суток,
       GREATEST(1, ceil(extract(epoch FROM r.end_at - r.start_at) / 86400)) * r.daily_rate_snapshot AS стоимость
FROM rentals r
JOIN accounts a ON a.id = r.account_id
JOIN cars c ON c.id = r.car_id
JOIN car_models m ON m.id = c.model_id
JOIN car_brands b ON b.id = m.brand_id
ORDER BY r.start_at;

-- ---------- 5. SELECT: количество аренд по статусам ----------
SELECT s.title AS статус, count(r.id) AS аренд
FROM rental_statuses s
LEFT JOIN rentals r ON r.status = s.code
GROUP BY s.code, s.title
ORDER BY s.code;

-- ---------- 6. DELETE: удалить добавленные записи ----------
DELETE FROM cars WHERE id = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb006';
DELETE FROM car_models WHERE id = 16;
DELETE FROM car_brands WHERE id = 6;

SELECT count(*) AS автомобилей_осталось FROM cars;
