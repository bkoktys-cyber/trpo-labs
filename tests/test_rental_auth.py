"""Auth flow, своя учётная запись, справочники (методы 1–7, 23–28)."""

from tests.conftest import ADMIN, IVANOV, OPERATOR, PASSWORD, PETROVA, SIDOROV, h, sql

NEW_USER = {
    "email": "Kuznetsov@rental.example", "password": PASSWORD, "fullName": "Кузнецов Антон Иванович",
    "phone": "+375291110007", "driverLicenseNumber": "AB1234569",
    "driverLicenseIssueDate": "2020-06-01", "driverLicenseExpiryDate": "2030-06-01",
}


def err(r):
    return r.json()["error"]["code"]


# ---------- 1. Регистрация ----------

def test_register_ok_and_lowercase_email(client, db):
    r = client.post("/api/v1/auth/register", json=NEW_USER)
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["email"] == "kuznetsov@rental.example"
    rows = sql(db, "SELECT role, email_confirmed FROM accounts WHERE id = %s", (data["accountId"],))
    assert rows == [("USER", False)]
    assert sql(db, "SELECT driver_license_number FROM driver_licenses WHERE account_id = %s", (data["accountId"],)) == [("AB1234569",)]


def test_register_conflicts(client):
    assert err(client.post("/api/v1/auth/register", json={**NEW_USER, "email": "ivanov@rental.example"})) == "EMAIL_ALREADY_EXISTS"
    r = client.post("/api/v1/auth/register", json={**NEW_USER, "driverLicenseNumber": "AB1234567"})
    assert r.status_code == 409 and err(r) == "LICENSE_NUMBER_EXISTS"


def test_register_validation(client):
    r = client.post("/api/v1/auth/register", json={**NEW_USER, "password": "onlyletters"})
    assert r.status_code == 400 and r.json()["error"]["details"][0]["field"] == "password"
    r = client.post("/api/v1/auth/register", json={"email": "x@rental.example", "password": PASSWORD,
                                                   "fullName": "Тест", "driverLicenseNumber": "ZZ1"})
    assert r.status_code == 400   # блок удостоверения передаётся целиком
    r = client.post("/api/v1/auth/register", json={**NEW_USER, "driverLicenseIssueDate": "2027-01-01",
                                                   "driverLicenseExpiryDate": "2030-01-01"})
    assert r.status_code == 400   # дата выдачи позже текущей
    assert client.post("/api/v1/auth/register", json={**NEW_USER, "role": "ADMIN"}).status_code == 400
    assert client.post("/api/v1/auth/register", json={**NEW_USER, "email": "not-an-email"}).status_code == 400


def test_register_from_logged_in_session(client):
    r = client.post("/api/v1/auth/register", json=NEW_USER, headers=h(IVANOV))
    assert r.status_code == 403 and err(r) == "ALREADY_AUTHENTICATED"


# ---------- 2–4. Подтверждение, вход, восстановление ----------

def test_confirm_email(client):
    assert err(client.post("/api/v1/auth/confirm-email", json={"email": "nobody@rental.example"})) == "ACCOUNT_NOT_FOUND"
    assert err(client.post("/api/v1/auth/confirm-email", json={"email": "ivanov@rental.example"})) == "EMAIL_ALREADY_CONFIRMED"
    r = client.post("/api/v1/auth/confirm-email", json={"email": "sidorov@rental.example"})
    assert r.status_code == 200 and r.json() == {"data": {"emailConfirmed": True}}


def test_login(client, db):
    r = client.post("/api/v1/auth/login", json={"email": "petrova@rental.example", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["data"] == {"id": PETROVA, "email": "petrova@rental.example", "fullName": "Петрова Мария Олеговна", "role": "USER"}
    assert sql(db, "SELECT is_logged_in FROM accounts WHERE id = %s", (PETROVA,)) == [(True,)]


def test_login_errors(client, db):
    r = client.post("/api/v1/auth/login", json={"email": "petrova@rental.example", "password": "Wrong12345"})
    assert r.status_code == 401 and err(r) == "INVALID_CREDENTIALS"
    r = client.post("/api/v1/auth/login", json={"email": "sidorov@rental.example", "password": PASSWORD})
    assert r.status_code == 403 and err(r) == "EMAIL_NOT_CONFIRMED"
    sql(db, "UPDATE accounts SET is_blocked = true, is_logged_in = false WHERE id = %s", (PETROVA,))
    r = client.post("/api/v1/auth/login", json={"email": "petrova@rental.example", "password": PASSWORD})
    assert r.status_code == 403 and err(r) == "ACCOUNT_BLOCKED"
    assert client.post("/api/v1/auth/login", json={"email": "petrova@rental.example"}).status_code == 400
    r = client.post("/api/v1/auth/login", json={"email": "admin@rental.example", "password": PASSWORD}, headers=h(ADMIN))
    assert err(r) == "ALREADY_AUTHENTICATED"


def test_password_reset(client, db):
    r = client.post("/api/v1/auth/password-reset", json={"email": "ivanov@rental.example", "newPassword": "User98765!"})
    assert r.status_code == 200 and r.json()["data"]["passwordChanged"] is True
    assert sql(db, "SELECT is_logged_in FROM accounts WHERE id = %s", (IVANOV,)) == [(False,)]
    assert client.post("/api/v1/auth/login", json={"email": "ivanov@rental.example", "password": PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "ivanov@rental.example", "password": "User98765!"}).status_code == 200
    assert err(client.post("/api/v1/auth/password-reset", json={"email": "sidorov@rental.example", "newPassword": "User98765!"})) == "EMAIL_NOT_CONFIRMED"
    assert err(client.post("/api/v1/auth/password-reset", json={"email": "none@rental.example", "newPassword": "User98765!"})) == "ACCOUNT_NOT_FOUND"


def test_full_registration_flow(client):
    acc = client.post("/api/v1/auth/register", json=NEW_USER).json()["data"]["accountId"]
    assert err(client.post("/api/v1/auth/login", json={"email": NEW_USER["email"], "password": PASSWORD})) == "EMAIL_NOT_CONFIRMED"
    client.post("/api/v1/auth/confirm-email", json={"email": NEW_USER["email"]})
    r = client.post("/api/v1/auth/login", json={"email": NEW_USER["email"], "password": PASSWORD})
    assert r.status_code == 200 and r.json()["data"]["id"] == acc
    assert client.get("/api/v1/account", headers=h(acc)).json()["data"]["driverLicenseNumber"] == "AB1234569"


# ---------- 5–6. Выход и профиль ----------

def test_account_and_logout(client):
    r = client.get("/api/v1/account", headers=h(IVANOV))
    assert r.status_code == 200
    assert r.json()["data"] == {
        "id": IVANOV, "email": "ivanov@rental.example", "fullName": "Иванов Иван Иванович", "phone": "+375291110003",
        "role": "USER", "emailConfirmed": True, "driverLicenseNumber": "AB1234567",
        "driverLicenseIssueDate": "2020-06-01", "driverLicenseExpiryDate": "2030-06-01",
    }
    assert client.get("/api/v1/account", headers=h(OPERATOR)).json()["data"]["driverLicenseNumber"] is None
    r = client.post("/api/v1/auth/logout", headers=h(IVANOV))
    assert r.status_code == 200 and r.json() == {"data": {"loggedOut": True}}
    assert err(client.get("/api/v1/account", headers=h(IVANOV))) == "UNAUTHORIZED"
    assert err(client.post("/api/v1/auth/logout", headers=h(IVANOV))) == "UNAUTHORIZED"


def test_account_identification_errors(client, db):
    assert client.get("/api/v1/account").status_code == 401
    assert client.get("/api/v1/account", headers=h("not-a-uuid")).status_code == 401
    assert client.get("/api/v1/account", headers=h("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaa999")).status_code == 401
    assert client.get("/api/v1/account", headers=h(PETROVA)).status_code == 401      # вход не выполнен
    sql(db, "UPDATE accounts SET is_blocked = true WHERE id = %s", (IVANOV,))
    r = client.get("/api/v1/account", headers=h(IVANOV))
    assert r.status_code == 403 and err(r) == "ACCOUNT_BLOCKED"


# ---------- 28. Удостоверение ----------

def test_put_driver_license(client, db):
    body = {"driverLicenseNumber": "AB7777777", "driverLicenseIssueDate": "2022-01-10", "driverLicenseExpiryDate": "2032-01-10"}
    r = client.put("/api/v1/account/driver-license", json=body, headers=h(IVANOV))
    assert r.status_code == 200 and r.json()["data"] == body
    r2 = client.put("/api/v1/account/driver-license", json=body, headers=h(IVANOV))   # идемпотентность
    assert r2.status_code == 200 and r2.json() == r.json()
    assert sql(db, "SELECT count(*) FROM driver_licenses WHERE account_id = %s", (IVANOV,)) == [(1,)]
    r = client.put("/api/v1/account/driver-license", json={**body, "driverLicenseNumber": "AB1234568"}, headers=h(IVANOV))
    assert r.status_code == 409 and err(r) == "LICENSE_NUMBER_EXISTS"
    r = client.put("/api/v1/account/driver-license", json={**body, "driverLicenseExpiryDate": "2021-01-01"}, headers=h(IVANOV))
    assert r.status_code == 400
    assert client.put("/api/v1/account/driver-license", json={"driverLicenseNumber": "X1"}, headers=h(IVANOV)).status_code == 400
    r = client.put("/api/v1/account/driver-license", json=body, headers=h(OPERATOR))
    assert r.status_code == 403 and err(r) == "FORBIDDEN"


# ---------- Справочники ----------

def test_dictionaries(client):
    assert [x["code"] for x in client.get("/api/v1/car-statuses").json()["data"]] == ["AVAILABLE", "RENTED", "MAINTENANCE"]
    brands = client.get("/api/v1/car-brands").json()["data"]
    assert brands[0] == {"id": 1, "name": "Kia"} and len(brands) == 5
    assert client.get("/api/v1/car-brands/1/models").json()["data"] == [{"id": 11, "brandId": 1, "name": "Rio"}]
    r = client.get("/api/v1/car-brands/99/models")
    assert r.status_code == 404 and err(r) == "BRAND_NOT_FOUND"
    assert client.get("/api/v1/car-brands/0/models").status_code == 400
    assert client.get("/api/v1/car-brands/abc/models").status_code == 400
    assert [x["code"] for x in client.get("/api/v1/transmission-types").json()["data"]] == ["MANUAL", "AUTOMATIC"]
    assert [x["code"] for x in client.get("/api/v1/fuel-types").json()["data"]] == ["GASOLINE", "DIESEL", "HYBRID", "ELECTRIC", "GAS"]
    assert client.get("/api/v1/rental-statuses").status_code == 401
    statuses = client.get("/api/v1/rental-statuses", headers=h(IVANOV)).json()["data"]
    assert [x["code"] for x in statuses] == ["PENDING", "CONFIRMED", "ACTIVE", "COMPLETED", "CANCELLED"]


def test_public_route_with_bad_header(client, db):
    assert client.get("/api/v1/car-statuses", headers=h("garbage")).status_code == 401
    assert client.get("/api/v1/car-statuses", headers=h(PETROVA)).status_code == 401     # передан, но вход не выполнен
    sql(db, "UPDATE accounts SET is_blocked = true WHERE id = %s", (IVANOV,))
    assert err(client.get("/api/v1/cars", headers=h(IVANOV))) == "ACCOUNT_BLOCKED"
    assert client.get("/api/v1/car-statuses", headers=h(SIDOROV)).status_code == 401
