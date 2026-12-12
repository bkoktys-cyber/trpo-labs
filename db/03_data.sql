-- =====================================================================
-- Прокат автомобилей — шаг 3: заполнение таблиц учебными данными
-- Данные взяты из раздела «Примеры данных» ТЗ (состояние на 17.11.2026, 12:00).
-- Пароль всех учётных записей: User12345!
-- =====================================================================

SET search_path TO rental, public;

INSERT INTO accounts (id, email, password_hash, full_name, phone, role, email_confirmed, is_logged_in, is_blocked, created_at, updated_at) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa001', 'admin@rental.example',    '$2b$12$GAaYdGMtZN1d2wbwGjz/9ePotjLHMrz97HQSO/QJM1UVRHxzI8RFe', 'Петров Алексей Сергеевич', '+375291110001', 'ADMIN',    true,  true,  false, '2026-11-01T09:00:00+03:00', '2026-11-17T09:00:00+03:00'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa002', 'operator@rental.example', '$2b$12$GAaYdGMtZN1d2wbwGjz/9ePotjLHMrz97HQSO/QJM1UVRHxzI8RFe', 'Смирнова Анна Игоревна',   '+375291110002', 'OPERATOR', true,  true,  false, '2026-11-01T09:00:00+03:00', '2026-11-17T09:00:00+03:00'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003', 'ivanov@rental.example',   '$2b$12$GAaYdGMtZN1d2wbwGjz/9ePotjLHMrz97HQSO/QJM1UVRHxzI8RFe', 'Иванов Иван Иванович',     '+375291110003', 'USER',     true,  true,  false, '2026-11-01T09:00:00+03:00', '2026-11-17T09:00:00+03:00'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004', 'petrova@rental.example',  '$2b$12$GAaYdGMtZN1d2wbwGjz/9ePotjLHMrz97HQSO/QJM1UVRHxzI8RFe', 'Петрова Мария Олеговна',   '+375291110004', 'USER',     true,  false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa005', 'sidorov@rental.example',  '$2b$12$GAaYdGMtZN1d2wbwGjz/9ePotjLHMrz97HQSO/QJM1UVRHxzI8RFe', 'Сидоров Павел Андреевич',  NULL,            'USER',     false, false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00');

INSERT INTO driver_licenses (account_id, driver_license_number, issue_date, expiry_date) VALUES
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003', 'AB1234567', '2020-06-01', '2030-06-01'),
    ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004', 'AB1234568', '2021-04-15', '2031-04-15');

INSERT INTO car_brands (id, name) VALUES
    (1, 'Kia'), (2, 'Hyundai'), (3, 'Volkswagen'), (4, 'Renault'), (5, 'Toyota');

INSERT INTO car_models (id, brand_id, name) VALUES
    (11, 1, 'Rio'), (12, 2, 'Solaris'), (13, 3, 'Polo'), (14, 4, 'Duster'), (15, 5, 'Corolla');

INSERT INTO transmission_types (code, title) VALUES
    ('MANUAL', 'Механическая'), ('AUTOMATIC', 'Автоматическая');

INSERT INTO fuel_types (code, title) VALUES
    ('GASOLINE', 'Бензин'), ('DIESEL', 'Дизель'), ('HYBRID', 'Гибрид'), ('ELECTRIC', 'Электричество'), ('GAS', 'Газ');

INSERT INTO rental_statuses (code, title) VALUES
    ('PENDING', 'Ожидает подтверждения'), ('CONFIRMED', 'Подтверждена'), ('ACTIVE', 'Активна'),
    ('COMPLETED', 'Завершена'), ('CANCELLED', 'Отменена');

INSERT INTO cars (id, model_id, year, registration_number, transmission_code, fuel_code, seats, daily_rate, in_maintenance, is_archived, created_at, updated_at) VALUES
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001', 11, 2021, '1234 AB-7', 'MANUAL',    'GASOLINE', 5, 60.00, false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb002', 12, 2022, '5678 CD-7', 'AUTOMATIC', 'GASOLINE', 5, 65.00, false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb003', 13, 2020, '2468 EF-7', 'MANUAL',    'GASOLINE', 5, 58.00, false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb004', 14, 2021, '1357 GH-7', 'MANUAL',    'DIESEL',   5, 75.00, true,  false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00'),
    ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb005', 15, 2023, '9753 KL-7', 'AUTOMATIC', 'HYBRID',   5, 90.00, false, false, '2026-11-01T09:00:00+03:00', '2026-11-01T09:00:00+03:00');

INSERT INTO rentals (id, account_id, car_id, start_at, end_at, status, daily_rate_snapshot, created_at, updated_at) VALUES
    ('cccccccc-cccc-4ccc-8ccc-ccccccccc001', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001', '2026-11-20T10:00:00+03:00', '2026-11-22T10:00:00+03:00', 'PENDING',   60.00, '2026-11-17T12:00:00+03:00', '2026-11-17T12:00:00+03:00'),
    ('cccccccc-cccc-4ccc-8ccc-ccccccccc002', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb002', '2026-11-25T09:00:00+03:00', '2026-11-27T09:00:00+03:00', 'CONFIRMED', 65.00, '2026-11-14T10:00:00+03:00', '2026-11-15T10:00:00+03:00'),
    ('cccccccc-cccc-4ccc-8ccc-ccccccccc003', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa003', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb003', '2026-11-16T10:00:00+03:00', '2026-11-18T10:00:00+03:00', 'ACTIVE',    58.00, '2026-11-13T10:00:00+03:00', '2026-11-16T10:00:00+03:00'),
    ('cccccccc-cccc-4ccc-8ccc-ccccccccc004', 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa004', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001', '2026-11-02T12:00:00+03:00', '2026-11-04T12:00:00+03:00', 'COMPLETED', 60.00, '2026-11-01T13:00:00+03:00', '2026-11-04T12:00:00+03:00');
