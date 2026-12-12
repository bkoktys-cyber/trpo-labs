-- =====================================================================
-- Прокат автомобилей — шаг 2: схема и таблицы
-- Выполняется в базе car_rental. Скрипт можно запускать повторно:
-- он удаляет схему rental целиком и создаёт её заново.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;   -- для ограничения исключения по периоду аренды

DROP SCHEMA IF EXISTS rental CASCADE;
CREATE SCHEMA rental;
SET search_path TO rental, public;

-- ---------- Учётные записи ----------

CREATE TABLE accounts (
    id               uuid          PRIMARY KEY DEFAULT gen_random_uuid(),
    email            varchar(320)  NOT NULL UNIQUE CHECK (email = lower(email) AND btrim(email) <> ''),
    password_hash    text          NOT NULL,
    full_name        varchar(200)  NOT NULL CHECK (btrim(full_name) <> ''),
    phone            varchar(25)   NULL,
    role             varchar(16)   NOT NULL CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')),
    email_confirmed  boolean       NOT NULL DEFAULT false,
    is_logged_in     boolean       NOT NULL DEFAULT false,
    is_blocked       boolean       NOT NULL DEFAULT false,
    created_at       timestamptz   NOT NULL DEFAULT now(),
    updated_at       timestamptz   NOT NULL DEFAULT now()
);

CREATE TABLE driver_licenses (
    account_id             uuid         PRIMARY KEY REFERENCES accounts (id) ON DELETE RESTRICT,
    driver_license_number  varchar(40)  NOT NULL UNIQUE CHECK (btrim(driver_license_number) <> ''),
    issue_date             date         NOT NULL,
    expiry_date            date         NOT NULL,
    CHECK (expiry_date >= issue_date)
);

-- ---------- Справочники ----------

CREATE TABLE car_brands (
    id    integer      PRIMARY KEY CHECK (id > 0),
    name  varchar(80)  NOT NULL UNIQUE CHECK (btrim(name) <> '')
);

CREATE TABLE car_models (
    id        integer      PRIMARY KEY CHECK (id > 0),
    brand_id  integer      NOT NULL REFERENCES car_brands (id) ON DELETE RESTRICT,
    name      varchar(80)  NOT NULL CHECK (btrim(name) <> ''),
    UNIQUE (brand_id, name)
);

CREATE TABLE transmission_types (
    code   varchar(16)  PRIMARY KEY CHECK (btrim(code) <> ''),
    title  varchar(80)  NOT NULL CHECK (btrim(title) <> '')
);

CREATE TABLE fuel_types (
    code   varchar(16)  PRIMARY KEY CHECK (btrim(code) <> ''),
    title  varchar(80)  NOT NULL CHECK (btrim(title) <> '')
);

CREATE TABLE rental_statuses (
    code   varchar(16)  PRIMARY KEY CHECK (btrim(code) <> ''),
    title  varchar(80)  NOT NULL CHECK (btrim(title) <> '')
);

-- ---------- Автомобили ----------

CREATE TABLE cars (
    id                   uuid           PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id             integer        NOT NULL REFERENCES car_models (id) ON DELETE RESTRICT,
    year                 smallint       NOT NULL CHECK (year >= 1950),
    registration_number  varchar(20)    NOT NULL UNIQUE CHECK (btrim(registration_number) <> ''),
    transmission_code    varchar(16)    NOT NULL REFERENCES transmission_types (code) ON DELETE RESTRICT,
    fuel_code            varchar(16)    NOT NULL REFERENCES fuel_types (code) ON DELETE RESTRICT,
    seats                smallint       NOT NULL CHECK (seats BETWEEN 2 AND 9),
    daily_rate           numeric(10,2)  NOT NULL CHECK (daily_rate > 0),
    in_maintenance       boolean        NOT NULL DEFAULT false,
    is_archived          boolean        NOT NULL DEFAULT false,
    created_at           timestamptz    NOT NULL DEFAULT now(),
    updated_at           timestamptz    NOT NULL DEFAULT now()
);

-- ---------- Аренды ----------

CREATE TABLE rentals (
    id                   uuid           PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id           uuid           NOT NULL REFERENCES accounts (id) ON DELETE RESTRICT,
    car_id               uuid           NOT NULL REFERENCES cars (id) ON DELETE RESTRICT,
    start_at             timestamptz    NOT NULL,
    end_at               timestamptz    NOT NULL,
    status               varchar(16)    NOT NULL DEFAULT 'PENDING' REFERENCES rental_statuses (code) ON DELETE RESTRICT,
    daily_rate_snapshot  numeric(10,2)  NOT NULL CHECK (daily_rate_snapshot > 0),
    created_at           timestamptz    NOT NULL DEFAULT now(),
    updated_at           timestamptz    NOT NULL DEFAULT now(),
    CHECK (end_at > start_at),
    CHECK (end_at - start_at <= interval '365 days')
);

-- Две подтверждённые или активные аренды одного автомобиля не могут пересекаться.
ALTER TABLE rentals ADD CONSTRAINT ex_rentals_no_overlap
    EXCLUDE USING gist (
        car_id WITH =,
        tstzrange(start_at, end_at, '[)') WITH &&
    ) WHERE (status IN ('CONFIRMED', 'ACTIVE'));

-- Фактически выдан может быть только один экземпляр аренды на автомобиль.
CREATE UNIQUE INDEX ux_one_active_rental ON rentals (car_id) WHERE status = 'ACTIVE';

-- ---------- Индексы ----------

CREATE INDEX ix_rentals_account_created ON rentals (account_id, created_at DESC, id);
CREATE INDEX ix_cars_model_rate ON cars (model_id, daily_rate) WHERE NOT is_archived;

-- ---------- Роль клиента для аренд и удостоверений ----------

CREATE FUNCTION check_client_role() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path = rental, public
AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM accounts WHERE id = NEW.account_id AND role = 'USER') THEN
        RAISE EXCEPTION 'Учётная запись % не имеет роли USER', NEW.account_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_rentals_client_role
    BEFORE INSERT OR UPDATE OF account_id ON rentals
    FOR EACH ROW EXECUTE FUNCTION check_client_role();

CREATE TRIGGER trg_driver_licenses_client_role
    BEFORE INSERT OR UPDATE OF account_id ON driver_licenses
    FOR EACH ROW EXECUTE FUNCTION check_client_role();
