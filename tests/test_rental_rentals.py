"""Аренды, данные клиента, операторы и middleware (методы 13–22)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_error_handlers
from app.middleware import RateLimitMiddleware
from app.routers import dictionaries
from tests.conftest import ADMIN, CAR1, CAR2, CAR3, CAR4, CAR5, IVANOV, OPERATOR, PASSWORD, PETROVA, R1, R2, R3, R4, h, sql


def err(r):
    return r.json()["error"]["code"]


def new_rental(client, car=CAR1, start="2026-11-20T10:00:00+03:00", end="2026-11-22T10:00:00+03:00", user=IVANOV):
    return client.post("/api/v1/rentals", json={"carId": car, "startAt": start, "endAt": end}, headers=h(user))


# ---------- 15. Создание заявки и расчёт стоимости ----------

def test_create_rental_tz_example(client):
    r = new_rental(client)
    assert r.status_code == 201
    d = r.json()["data"]
    assert {k: d[k] for k in ("carId", "startAt", "endAt", "status", "rentalDays", "dailyRateSnapshot", "totalPrice")} == {
        "carId": CAR1, "startAt": "2026-11-20T10:00:00+03:00", "endAt": "2026-11-22T10:00:00+03:00",
        "status": "PENDING", "rentalDays": 2, "dailyRateSnapshot": 60.0, "totalPrice": 120.0}


def test_price_table_from_tz(client):
    cases = [("2026-11-21T10:00:00+03:00", 1, 60.0), ("2026-11-22T10:00:00+03:00", 2, 120.0),
             ("2026-11-22T11:00:00+03:00", 3, 180.0), ("2026-11-20T10:30:00+03:00", 1, 60.0)]
    for end, days, price in cases:
        d = new_rental(client, end=end).json()["data"]
        assert (d["rentalDays"], d["totalPrice"]) == (days, price), end


def test_create_rental_period_validation(client):
    assert new_rental(client, start="2026-11-16T10:00:00+03:00").status_code == 400            # начало в прошлом
    r = new_rental(client, end="2026-11-20T10:00:00+03:00")
    assert r.status_code == 400 and r.json()["error"]["details"][0]["field"] == "endAt"
    assert new_rental(client, end="2027-11-21T10:00:00+03:00").status_code == 400            # больше 365 суток
    assert new_rental(client, start="2026-11-20T10:00:00").status_code == 400                # без часового пояса
    assert new_rental(client, car="not-uuid").status_code == 400


def test_create_rental_conflicts(client, db):
    r = new_rental(client, car=CAR4)
    assert r.status_code == 409 and err(r) == "CAR_NOT_AVAILABLE"                              # на обслуживании
    r = new_rental(client, car=CAR2, start="2026-11-26T09:00:00+03:00", end="2026-11-28T09:00:00+03:00")
    assert r.status_code == 409 and err(r) == "RENTAL_PERIOD_CONFLICT"                         # пересечение с CONFIRMED
    r = new_rental(client, car=CAR2, start="2026-11-27T09:00:00+03:00", end="2026-11-28T09:00:00+03:00")
    assert r.status_code == 201                                                                 # стык — не конфликт
    assert new_rental(client).status_code == 201                                                # PENDING могут пересекаться
    r = new_rental(client, car="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb999")
    assert r.status_code == 404 and err(r) == "CAR_NOT_FOUND"
    sql(db, "UPDATE cars SET is_archived = true WHERE id = %s", (CAR5,))
    assert err(new_rental(client, car=CAR5)) == "CAR_NOT_FOUND"


def test_create_rental_license_checks(client):
    reg = {"email": "nolicense@rental.example", "password": PASSWORD, "fullName": "Без Прав"}
    acc = client.post("/api/v1/auth/register", json=reg).json()["data"]["accountId"]
    client.post("/api/v1/auth/confirm-email", json={"email": reg["email"]})
    client.post("/api/v1/auth/login", json={"email": reg["email"], "password": PASSWORD})
    r = new_rental(client, user=acc)
    assert r.status_code == 409 and err(r) == "LICENSE_REQUIRED"
    client.put("/api/v1/account/driver-license", headers=h(acc), json={
        "driverLicenseNumber": "EX0000001", "driverLicenseIssueDate": "2016-11-21", "driverLicenseExpiryDate": "2026-11-21"})
    r = new_rental(client, user=acc)                     # действует до конца 21.11, аренда до 22.11
    assert r.status_code == 409 and err(r) == "LICENSE_NOT_VALID"
    assert new_rental(client, user=acc, end="2026-11-22T00:00:00+03:00").status_code == 201   # ровно до полуночи 22.11
    client.put("/api/v1/account/driver-license", headers=h(acc), json={
        "driverLicenseNumber": "EX0000001", "driverLicenseIssueDate": "2026-11-17", "driverLicenseExpiryDate": "2036-11-17"})
    assert new_rental(client, user=acc, start="2026-11-17T12:00:00+03:00", end="2026-11-18T12:00:00+03:00").status_code == 201


def test_create_rental_access(client):
    assert new_rental(client, user=OPERATOR).status_code == 403
    assert new_rental(client, user=ADMIN).status_code == 403
    assert client.post("/api/v1/rentals", json={"carId": CAR1, "startAt": "2026-11-20T10:00:00+03:00",
                                                 "endAt": "2026-11-22T10:00:00+03:00"}).status_code == 401


# ---------- 13–14. Список и карточка ----------

def test_list_rentals(client):
    mine = client.get("/api/v1/rentals", headers=h(IVANOV)).json()["data"]
    assert [x["id"] for x in mine["items"]] == [R1, R3] and mine["total"] == 2           # по created_at ↓
    assert mine["items"][0] == {"id": R1, "carId": CAR1, "startAt": "2026-11-20T10:00:00+03:00",
                                "endAt": "2026-11-22T10:00:00+03:00", "status": "PENDING", "totalPrice": 120.0}
    allr = client.get("/api/v1/rentals", headers=h(OPERATOR)).json()["data"]
    assert [x["id"] for x in allr["items"]] == [R1, R2, R3, R4]
    assert client.get("/api/v1/rentals?status=COMPLETED", headers=h(ADMIN)).json()["data"]["total"] == 1
    assert client.get("/api/v1/rentals?status=LOST", headers=h(ADMIN)).status_code == 400
    assert client.get("/api/v1/rentals?page=2&pageSize=3", headers=h(ADMIN)).json()["data"]["items"][0]["id"] == R4
    assert client.get("/api/v1/rentals").status_code == 401


def test_rental_card(client, db):
    r = client.get(f"/api/v1/rentals/{R1}", headers=h(IVANOV))
    assert r.status_code == 200
    assert r.json()["data"] == {"id": R1, "accountId": IVANOV, "carId": CAR1, "startAt": "2026-11-20T10:00:00+03:00",
                                "endAt": "2026-11-22T10:00:00+03:00", "status": "PENDING", "rentalDays": 2,
                                "dailyRateSnapshot": 60.0, "totalPrice": 120.0, "driverLicenseNumber": "AB1234567"}
    r = client.get(f"/api/v1/rentals/{R2}", headers=h(IVANOV))          # чужая заявка
    assert r.status_code == 403 and err(r) == "FORBIDDEN"
    assert client.get(f"/api/v1/rentals/{R2}", headers=h(OPERATOR)).status_code == 200
    r = client.get("/api/v1/rentals/cccccccc-cccc-4ccc-8ccc-ccccccccc999", headers=h(ADMIN))
    assert r.status_code == 404 and err(r) == "RENTAL_NOT_FOUND"
    assert client.get("/api/v1/rentals/xyz", headers=h(ADMIN)).status_code == 400


# ---------- 16. Отмена ----------

def test_cancel_own_rental(client):
    r = client.post(f"/api/v1/rentals/{R1}/cancel", headers=h(IVANOV))
    assert r.status_code == 200 and r.json() == {"data": {"id": R1, "status": "CANCELLED"}}
    r = client.post(f"/api/v1/rentals/{R1}/cancel", headers=h(IVANOV))
    assert r.status_code == 409 and err(r) == "RENTAL_STATUS_CONFLICT"
    assert err(client.post(f"/api/v1/rentals/{R3}/cancel", headers=h(IVANOV))) == "RENTAL_STATUS_CONFLICT"   # ACTIVE
    assert err(client.post(f"/api/v1/rentals/{R2}/cancel", headers=h(IVANOV))) == "FORBIDDEN"                # чужая
    assert client.post(f"/api/v1/rentals/{R2}/cancel", headers=h(OPERATOR)).status_code == 403


# ---------- 17. Смена статуса ----------

def status(client, rental, value, user=OPERATOR):
    return client.patch(f"/api/v1/rentals/{rental}/status", json={"status": value}, headers=h(user))


def test_status_confirm_and_conflict(client):
    # две ожидающие заявки на пересекающиеся периоды допустимы
    other = new_rental(client, start="2026-11-21T10:00:00+03:00", end="2026-11-23T10:00:00+03:00").json()["data"]["id"]
    r = status(client, R1, "CONFIRMED")
    assert r.status_code == 200
    assert r.json()["data"] == {"id": R1, "status": "CONFIRMED", "updatedAt": "2026-11-17T12:00:00+03:00"}
    r = status(client, other, "CONFIRMED", user=ADMIN)       # пересекается с уже подтверждённой R1
    assert r.status_code == 409 and err(r) == "RENTAL_PERIOD_CONFLICT"
    assert status(client, other, "CANCELLED").status_code == 200
    # после подтверждения R1 новая пересекающаяся заявка не создаётся
    r = new_rental(client, start="2026-11-21T10:00:00+03:00", end="2026-11-23T10:00:00+03:00")
    assert r.status_code == 409 and err(r) == "RENTAL_PERIOD_CONFLICT"


def test_status_transitions(client):
    assert err(status(client, R1, "ACTIVE")) == "RENTAL_STATUS_CONFLICT"          # PENDING → ACTIVE нельзя
    assert err(status(client, R2, "ACTIVE")) == "RENTAL_STATUS_CONFLICT"          # выдача раньше начала периода
    assert status(client, R3, "COMPLETED").status_code == 200                     # возврат
    assert err(status(client, R3, "CANCELLED")) == "RENTAL_STATUS_CONFLICT"       # конечное состояние
    assert err(status(client, R4, "ACTIVE")) == "RENTAL_STATUS_CONFLICT"
    assert status(client, R1, "PENDING").status_code == 400
    assert status(client, R1, "CONFIRMED", user=IVANOV).status_code == 403
    assert status(client, "cccccccc-cccc-4ccc-8ccc-ccccccccc999", "CONFIRMED").status_code == 404
    assert client.get(f"/api/v1/cars/{CAR3}").json()["data"]["status"] == "AVAILABLE"   # после возврата Polo свободен


def test_issue_car_full_cycle(client):
    rid = new_rental(client, start="2026-11-17T12:00:00+03:00", end="2026-11-18T12:00:00+03:00").json()["data"]["id"]
    assert status(client, rid, "CONFIRMED").json()["data"]["status"] == "CONFIRMED"
    assert client.get(f"/api/v1/cars/{CAR1}").json()["data"]["available"] is False   # подтверждённая бронь идёт сейчас
    assert status(client, rid, "ACTIVE").json()["data"]["status"] == "ACTIVE"
    assert client.get(f"/api/v1/cars/{CAR1}").json()["data"]["status"] == "RENTED"
    assert status(client, rid, "COMPLETED").status_code == 200
    assert client.get(f"/api/v1/cars/{CAR1}").json()["data"]["status"] == "AVAILABLE"


def test_confirm_requires_valid_license_and_car(client, db):
    sql(db, "UPDATE cars SET in_maintenance = true WHERE id = %s", (CAR1,))
    assert err(status(client, R1, "CONFIRMED")) == "CAR_NOT_AVAILABLE"
    sql(db, "UPDATE cars SET in_maintenance = false WHERE id = %s", (CAR1,))
    sql(db, "UPDATE driver_licenses SET expiry_date = '2026-11-20' WHERE account_id = %s", (IVANOV,))
    assert err(status(client, R1, "CONFIRMED")) == "LICENSE_NOT_VALID"
    sql(db, "DELETE FROM driver_licenses WHERE account_id = %s", (IVANOV,))
    assert err(status(client, R1, "CONFIRMED")) == "LICENSE_REQUIRED"


# ---------- 18. Данные клиента ----------

def test_patch_contact(client):
    body = {"phone": "+375291110003", "driverLicenseNumber": "AB1234567",
            "driverLicenseIssueDate": "2020-06-01", "driverLicenseExpiryDate": "2030-06-01"}
    r = client.patch(f"/api/v1/accounts/{IVANOV}/contact", json=body, headers=h(OPERATOR))
    assert r.status_code == 200
    assert r.json()["data"] == {"id": IVANOV, "fullName": "Иванов Иван Иванович", **body}
    r = client.patch(f"/api/v1/accounts/{IVANOV}/contact", json={"phone": None, "fullName": "Иванов И.И."}, headers=h(ADMIN))
    assert r.json()["data"]["phone"] is None and r.json()["data"]["fullName"] == "Иванов И.И."
    r = client.patch(f"/api/v1/accounts/{IVANOV}/contact", json={"driverLicenseNumber": "AB1234568",
                     "driverLicenseIssueDate": "2020-06-01", "driverLicenseExpiryDate": "2030-06-01"}, headers=h(OPERATOR))
    assert r.status_code == 409 and err(r) == "LICENSE_NUMBER_EXISTS"
    assert client.patch(f"/api/v1/accounts/{IVANOV}/contact", json={"driverLicenseNumber": "X"}, headers=h(OPERATOR)).status_code == 400
    assert client.patch(f"/api/v1/accounts/{IVANOV}/contact", json={}, headers=h(OPERATOR)).status_code == 400
    r = client.patch(f"/api/v1/accounts/{OPERATOR}/contact", json={"phone": "1"}, headers=h(ADMIN))
    assert r.status_code == 404 and err(r) == "ACCOUNT_NOT_FOUND"
    assert client.patch(f"/api/v1/accounts/{PETROVA}/contact", json={"phone": "1"}, headers=h(IVANOV)).status_code == 403


# ---------- 19–22. Операторы ----------

def test_operators_read(client):
    r = client.get("/api/v1/admin/operators", headers=h(ADMIN))
    assert r.json()["data"] == {"items": [{"id": OPERATOR, "email": "operator@rental.example", "fullName": "Смирнова Анна Игоревна",
                                           "phone": "+375291110002", "isBlocked": False, "createdAt": "2026-11-01T09:00:00+03:00"}],
                                "total": 1}
    assert client.get(f"/api/v1/admin/operators/{OPERATOR}", headers=h(ADMIN)).json()["data"]["emailConfirmed"] is True
    assert err(client.get(f"/api/v1/admin/operators/{IVANOV}", headers=h(ADMIN))) == "ACCOUNT_NOT_FOUND"
    assert err(client.get("/api/v1/admin/operators", headers=h(OPERATOR))) == "FORBIDDEN"
    assert client.get("/api/v1/admin/operators").status_code == 401


def test_operator_create_confirm_login(client):
    body = {"email": "new.operator@rental.example", "password": PASSWORD, "fullName": "Соколова Ольга Игоревна", "phone": "+375291110006"}
    r = client.post("/api/v1/admin/operators", json=body, headers=h(ADMIN))
    assert r.status_code == 201
    d = r.json()["data"]
    assert d["role"] == "OPERATOR" and d["emailConfirmed"] is False and d["email"] == body["email"]
    assert err(client.post("/api/v1/admin/operators", json=body, headers=h(ADMIN))) == "EMAIL_ALREADY_EXISTS"
    assert err(client.post("/api/v1/auth/login", json={"email": body["email"], "password": PASSWORD})) == "EMAIL_NOT_CONFIRMED"
    client.post("/api/v1/auth/confirm-email", json={"email": body["email"]})
    login = client.post("/api/v1/auth/login", json={"email": body["email"], "password": PASSWORD}).json()["data"]
    assert login["role"] == "OPERATOR"
    assert client.post("/api/v1/cars", headers=h(login["id"]), json={"modelId": 13, "year": 2022, "registrationNumber": "3333 OP-7",
                       "transmission": "MANUAL", "fuelType": "GASOLINE", "seats": 5, "dailyRate": 55}).status_code == 201
    assert client.post("/api/v1/admin/operators", json={**body, "email": "x@rental.example"}, headers=h(login["id"])).status_code == 403


def test_operator_block_and_unblock(client):
    r = client.patch(f"/api/v1/admin/operators/{OPERATOR}", json={"isBlocked": True}, headers=h(ADMIN))
    assert r.json()["data"] == {"id": OPERATOR, "fullName": "Смирнова Анна Игоревна", "phone": "+375291110002", "isBlocked": True}
    r = client.get("/api/v1/rentals", headers=h(OPERATOR))
    assert r.status_code == 403 and err(r) == "ACCOUNT_BLOCKED"
    client.patch(f"/api/v1/admin/operators/{OPERATOR}", json={"isBlocked": False}, headers=h(ADMIN))
    assert client.get("/api/v1/rentals", headers=h(OPERATOR)).status_code == 401          # нужно войти заново
    client.post("/api/v1/auth/login", json={"email": "operator@rental.example", "password": PASSWORD})
    assert client.get("/api/v1/rentals", headers=h(OPERATOR)).status_code == 200
    assert client.patch(f"/api/v1/admin/operators/{OPERATOR}", json={}, headers=h(ADMIN)).status_code == 400
    assert client.patch(f"/api/v1/admin/operators/{OPERATOR}", json={"isBlocked": None}, headers=h(ADMIN)).status_code == 400
    assert err(client.patch(f"/api/v1/admin/operators/{IVANOV}", json={"isBlocked": True}, headers=h(ADMIN))) == "ACCOUNT_NOT_FOUND"


# ---------- middleware 429 ----------

def test_rate_limit_middleware():
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(RateLimitMiddleware, limit=3, window=60)
    app.include_router(dictionaries.router)
    c = TestClient(app)
    for _ in range(3):
        assert c.get("/api/v1/car-statuses").status_code == 200
    r = c.get("/api/v1/car-statuses")
    assert r.status_code == 429 and err(r) == "TOO_MANY_REQUESTS"
    assert int(r.headers["Retry-After"]) >= 1
    # у другого клиента (другой X-User-Id) свой счётчик
    assert c.get("/api/v1/car-statuses", headers={"X-User-Id": "someone"}).status_code == 200


def test_unknown_route_and_method(client):
    assert client.get("/api/v1/nothing").status_code == 404
    assert client.put("/api/v1/cars", headers=h(ADMIN)).status_code == 405


__all__ = [CAR3, CAR5]
