"""Автомобили (методы 8–12)."""

from tests.conftest import ADMIN, CAR1, CAR2, CAR3, CAR4, CAR5, IVANOV, OPERATOR, h, sql

NEW_CAR = {"modelId": 11, "year": 2021, "registrationNumber": "7890 MN-7", "transmission": "MANUAL",
           "fuelType": "GASOLINE", "seats": 5, "dailyRate": 60.0, "status": "AVAILABLE"}


def err(r):
    return r.json()["error"]["code"]


def ids(r):
    return [x["id"] for x in r.json()["data"]["items"]]


def test_catalog_guest_sees_only_available(client):
    r = client.get("/api/v1/cars")
    assert r.status_code == 200
    assert ids(r) == [CAR1, CAR2, CAR5]          # Polo выдан (RENTED), Duster на обслуживании
    assert r.json()["data"]["total"] == 3 and r.json()["data"]["page"] == 1 and r.json()["data"]["pageSize"] == 20


def test_catalog_staff_sees_whole_fleet(client):
    items = client.get("/api/v1/cars", headers=h(OPERATOR)).json()["data"]["items"]
    status = {x["id"]: (x["status"], x["available"]) for x in items}
    assert status == {CAR1: ("AVAILABLE", True), CAR2: ("AVAILABLE", True), CAR3: ("RENTED", False),
                      CAR4: ("MAINTENANCE", False), CAR5: ("AVAILABLE", True)}


def test_catalog_tz_example_filters(client):
    r = client.get("/api/v1/cars?brandId=1&modelId=11&transmission=MANUAL&fuelType=GASOLINE&minSeats=5&minDailyRate=50&maxDailyRate=70")
    assert r.json()["data"] == {"items": [{"id": CAR1, "brand": "Kia", "model": "Rio", "dailyRate": 60.0,
                                           "status": "AVAILABLE", "available": True}],
                                "total": 1, "page": 1, "pageSize": 20}
    assert client.get("/api/v1/cars?brandId=1&modelId=12").json()["data"]["total"] == 0   # несовместимая пара


def test_catalog_period(client):
    # 25–27.11 Solaris занят подтверждённой арендой; Polo к этому времени уже свободен
    r = client.get("/api/v1/cars", params={"startAt": "2026-11-25T10:00:00+03:00", "endAt": "2026-11-26T10:00:00+03:00"})
    assert ids(r) == [CAR1, CAR3, CAR5]
    staff = client.get("/api/v1/cars", headers=h(OPERATOR),
                       params={"startAt": "2026-11-25T10:00:00+03:00", "endAt": "2026-11-26T10:00:00+03:00"}).json()["data"]["items"]
    polo = next(x for x in staff if x["id"] == CAR3)
    assert polo["status"] == "RENTED" and polo["available"] is True     # status — сейчас, available — на период
    # окончание существующей брони совпадает с началом — конфликта нет
    r = client.get("/api/v1/cars", params={"startAt": "2026-11-27T09:00:00+03:00", "endAt": "2026-11-28T09:00:00+03:00"})
    assert CAR2 in ids(r)


def test_catalog_validation_and_paging(client):
    assert client.get("/api/v1/cars?minDailyRate=80&maxDailyRate=50").status_code == 400
    assert client.get("/api/v1/cars", params={"startAt": "2026-11-25T10:00:00+03:00"}).status_code == 400
    assert client.get("/api/v1/cars", params={"startAt": "2026-11-26T10:00:00+03:00", "endAt": "2026-11-25T10:00:00+03:00"}).status_code == 400
    assert client.get("/api/v1/cars", params={"startAt": "2026-11-25T10:00:00", "endAt": "2026-11-26T10:00:00"}).status_code == 400
    assert client.get("/api/v1/cars?transmission=ROBOT").status_code == 400
    assert client.get("/api/v1/cars?minSeats=12").status_code == 400
    assert client.get("/api/v1/cars?pageSize=101").status_code == 400
    assert client.get("/api/v1/cars?status=BROKEN").status_code == 400
    page2 = client.get("/api/v1/cars?page=2&pageSize=2", headers=h(OPERATOR)).json()["data"]
    assert [x["id"] for x in page2["items"]] == [CAR3, CAR4] and page2["total"] == 5
    assert client.get("/api/v1/cars?status=MAINTENANCE", headers=h(OPERATOR)).json()["data"]["total"] == 1
    assert client.get("/api/v1/cars?status=MAINTENANCE").json()["data"]["total"] == 0


def test_car_card(client):
    r = client.get(f"/api/v1/cars/{CAR1}", params={"startAt": "2026-11-20T10:00:00+03:00", "endAt": "2026-11-22T10:00:00+03:00"})
    assert r.status_code == 200
    assert r.json()["data"] == {"id": CAR1, "brand": "Kia", "model": "Rio", "year": 2021, "registrationNumber": "1234 AB-7",
                                "transmission": "MANUAL", "fuelType": "GASOLINE", "seats": 5, "dailyRate": 60.0,
                                "status": "AVAILABLE", "available": True}
    assert client.get(f"/api/v1/cars/{CAR1}", headers=h(OPERATOR)).json()["data"]["isArchived"] is False
    busy = client.get(f"/api/v1/cars/{CAR3}").json()["data"]           # занятую карточку клиент открыть может
    assert busy["status"] == "RENTED" and busy["available"] is False
    r = client.get("/api/v1/cars/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb999")
    assert r.status_code == 404 and err(r) == "CAR_NOT_FOUND"
    assert client.get("/api/v1/cars/12345").status_code == 400


def test_create_car(client):
    r = client.post("/api/v1/cars", json=NEW_CAR, headers=h(OPERATOR))
    assert r.status_code == 201
    assert r.json()["data"]["registrationNumber"] == "7890 MN-7" and r.json()["data"]["status"] == "AVAILABLE"
    car = client.get(f"/api/v1/cars/{r.json()['data']['id']}").json()["data"]
    assert car["brand"] == "Kia" and car["dailyRate"] == 60.0
    r = client.post("/api/v1/cars", json=NEW_CAR, headers=h(ADMIN))
    assert r.status_code == 409 and err(r) == "REGISTRATION_NUMBER_EXISTS"
    r = client.post("/api/v1/cars", json={**NEW_CAR, "registrationNumber": "1111 AA-1", "status": "MAINTENANCE"}, headers=h(ADMIN))
    assert r.json()["data"]["status"] == "MAINTENANCE"


def test_create_car_validation_and_access(client):
    for bad in ({"modelId": 99}, {"year": 1949}, {"year": 2028}, {"seats": 10}, {"dailyRate": 0},
                {"dailyRate": 10.555}, {"fuelType": "COAL"}, {"status": "RENTED"}, {"registrationNumber": ""}, {"color": "red"}):
        r = client.post("/api/v1/cars", json={**NEW_CAR, "registrationNumber": "5555 ZZ-5", **bad}, headers=h(OPERATOR))
        assert r.status_code == 400, bad
    r = client.post("/api/v1/cars", json=NEW_CAR, headers=h(IVANOV))
    assert r.status_code == 403 and err(r) == "FORBIDDEN"
    assert r.json()["error"]["message"] == "Создание автомобилей доступно оператору и администратору."
    r = client.post("/api/v1/cars", json=NEW_CAR)
    assert r.status_code == 401 and err(r) == "UNAUTHORIZED"


def test_patch_car(client, db):
    r = client.patch(f"/api/v1/cars/{CAR1}", json={"dailyRate": 65.0}, headers=h(OPERATOR))
    assert r.status_code == 200 and r.json()["data"] == {"id": CAR1, "updatedAt": "2026-11-17T12:00:00+03:00"}
    assert client.get(f"/api/v1/cars/{CAR1}").json()["data"]["dailyRate"] == 65.0
    # снимок тарифа в существующей заявке не меняется
    assert sql(db, "SELECT daily_rate_snapshot FROM rentals WHERE id = 'cccccccc-cccc-4ccc-8ccc-ccccccccc001'")[0][0] == 60
    assert client.patch(f"/api/v1/cars/{CAR1}", json={}, headers=h(OPERATOR)).status_code == 400
    assert client.patch(f"/api/v1/cars/{CAR1}", json={"seats": None}, headers=h(OPERATOR)).status_code == 400
    r = client.patch(f"/api/v1/cars/{CAR1}", json={"registrationNumber": "5678 CD-7"}, headers=h(OPERATOR))
    assert r.status_code == 409 and err(r) == "REGISTRATION_NUMBER_EXISTS"
    r = client.patch("/api/v1/cars/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb999", json={"seats": 4}, headers=h(OPERATOR))
    assert r.status_code == 404 and err(r) == "CAR_NOT_FOUND"
    assert client.patch(f"/api/v1/cars/{CAR1}", json={"seats": 4}, headers=h(IVANOV)).status_code == 403


def test_patch_car_maintenance(client):
    r = client.patch(f"/api/v1/cars/{CAR2}", json={"status": "MAINTENANCE"}, headers=h(OPERATOR))   # есть CONFIRMED
    assert r.status_code == 409 and err(r) == "CAR_NOT_AVAILABLE"
    assert client.patch(f"/api/v1/cars/{CAR5}", json={"status": "MAINTENANCE"}, headers=h(OPERATOR)).status_code == 200
    assert CAR5 not in ids(client.get("/api/v1/cars"))
    assert client.patch(f"/api/v1/cars/{CAR4}", json={"status": "AVAILABLE"}, headers=h(OPERATOR)).status_code == 200
    assert CAR4 in ids(client.get("/api/v1/cars"))


def test_archive_car(client):
    r = client.delete(f"/api/v1/cars/{CAR5}", headers=h(OPERATOR))
    assert r.status_code == 403 and err(r) == "FORBIDDEN"
    r = client.delete(f"/api/v1/cars/{CAR1}", headers=h(ADMIN))       # есть заявка PENDING
    assert r.status_code == 409 and err(r) == "CAR_HAS_RENTALS"
    r = client.delete(f"/api/v1/cars/{CAR5}", headers=h(ADMIN))
    assert r.status_code == 200 and r.json() == {"data": {"id": CAR5, "archived": True}}
    assert client.get(f"/api/v1/cars/{CAR5}").status_code == 404                  # клиенту архив не виден
    assert client.get(f"/api/v1/cars/{CAR5}", headers=h(ADMIN)).json()["data"]["isArchived"] is True
    assert CAR5 not in ids(client.get("/api/v1/cars", headers=h(ADMIN)))
    r = client.patch(f"/api/v1/cars/{CAR5}", json={"seats": 4}, headers=h(ADMIN))
    assert r.status_code == 409 and err(r) == "CAR_NOT_AVAILABLE"
    assert client.delete("/api/v1/cars/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb999", headers=h(ADMIN)).status_code == 404
