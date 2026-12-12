"""Модели запросов и ответов (по ним же строится openapi.yaml)."""

import re
from datetime import date
from decimal import Decimal
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app import clock

T = TypeVar("T")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_RATE = Decimal("99999999.99")


class StrictModel(BaseModel):
    """Тело запроса: лишние поля запрещены (400 VALIDATION_ERROR)."""

    model_config = ConfigDict(extra="forbid")


# ---------- общие проверки полей ----------

def check_email(v: str) -> str:
    v = v.strip().lower()
    if not v or len(v) > 320 or not EMAIL_RE.match(v):
        raise ValueError("Некорректный email (формат name@domain, до 320 символов)")
    return v


def check_password(v: str) -> str:
    if not 8 <= len(v) <= 128:
        raise ValueError("Пароль должен содержать от 8 до 128 символов")
    if not re.search(r"[A-Za-zА-Яа-яЁё]", v) or not re.search(r"\d", v):
        raise ValueError("Пароль должен содержать минимум одну букву и одну цифру")
    return v


def check_full_name(v: str) -> str:
    v = v.strip()
    if not v or len(v) > 200:
        raise ValueError("ФИО не должно быть пустым и длиннее 200 символов")
    return v


def check_phone(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v or len(v) > 25:
        raise ValueError("Телефон не должен быть пустым и длиннее 25 символов")
    return v


def check_license_number(v: str) -> str:
    v = v.strip()
    if not v or len(v) > 40:
        raise ValueError("Номер удостоверения должен содержать от 1 до 40 символов")
    return v


def check_license_dates(issue: date, expiry: date) -> None:
    if issue > clock.today():
        raise ValueError("Дата выдачи удостоверения не может быть позже текущей даты")
    if expiry < issue:
        raise ValueError("Срок действия удостоверения не может быть раньше даты выдачи")


class LicenseBlockMixin(StrictModel):
    """Три поля удостоверения передаются вместе или не передаются вовсе."""

    driverLicenseNumber: str | None = Field(None, description="Номер удостоверения, 1–40 символов, уникален.", examples=["AB1234569"])
    driverLicenseIssueDate: date | None = Field(None, description="Дата выдачи удостоверения (ГГГГ-ММ-ДД), не позже текущей даты.")
    driverLicenseExpiryDate: date | None = Field(None, description="Последний день действия удостоверения, не раньше даты выдачи.")

    @field_validator("driverLicenseNumber")
    @classmethod
    def _num(cls, v):
        return None if v is None else check_license_number(v)

    @model_validator(mode="after")
    def _license_block(self):
        trio = (self.driverLicenseNumber, self.driverLicenseIssueDate, self.driverLicenseExpiryDate)
        given = [x is not None for x in trio]
        if any(given) and not all(given):
            raise ValueError("Номер, дата выдачи и срок действия удостоверения передаются вместе")
        if all(given):
            check_license_dates(self.driverLicenseIssueDate, self.driverLicenseExpiryDate)
        return self

    def has_license(self) -> bool:
        return self.driverLicenseNumber is not None


# ---------- обёртки ответов ----------

class DataResponse(BaseModel, Generic[T]):
    data: T


class ErrorDetail(BaseModel):
    field: str = Field(description="Имя ошибочного поля.")
    message: str = Field(description="Причина ошибки конкретного поля.")


class ErrorBody(BaseModel):
    code: str = Field(description="Машинный код из единого списка ошибок.")
    message: str = Field(description="Пояснение для клиента.")
    details: list[ErrorDetail] = Field(description="Список нарушений, возможен пустой массив.")


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page(BaseModel, Generic[T]):
    items: list[T] = Field(description="Элементы выборки.")
    total: int = Field(description="Количество записей до разбиения на страницы.")
    page: int = Field(description="Номер страницы от 1.")
    pageSize: int = Field(description="Размер страницы от 1 до 100.")


class CodeTitle(BaseModel):
    code: str = Field(description="Символьный код.")
    title: str = Field(description="Наименование на русском языке.")


# ---------- Auth ----------

class RegisterRequest(LicenseBlockMixin):
    email: str = Field(description="Адрес до 320 символов, приводится к нижнему регистру.", examples=["kuznetsov@rental.example"])
    password: str = Field(description="Пароль 8–128 символов, минимум одна буква и одна цифра.", examples=["User12345!"])
    fullName: str = Field(description="Непустое ФИО, до 200 символов.", examples=["Кузнецов Антон Иванович"])
    phone: str | None = Field(None, description="Контактный телефон до 25 символов.", examples=["+375291110007"])

    _email = field_validator("email")(classmethod(lambda cls, v: check_email(v)))
    _password = field_validator("password")(classmethod(lambda cls, v: check_password(v)))
    _name = field_validator("fullName")(classmethod(lambda cls, v: check_full_name(v)))
    _phone = field_validator("phone")(classmethod(lambda cls, v: check_phone(v)))


class RegisterData(BaseModel):
    accountId: UUID = Field(description="Идентификатор учётной записи.")
    email: str = Field(description="Email в нижнем регистре.")


class EmailRequest(StrictModel):
    email: str = Field(description="Адрес, указанный при регистрации.", examples=["kuznetsov@rental.example"])
    _email = field_validator("email")(classmethod(lambda cls, v: check_email(v)))


class EmailConfirmedData(BaseModel):
    emailConfirmed: bool = Field(description="Признак подтверждения email.")


class LoginRequest(StrictModel):
    email: str = Field(description="Email учётной записи.", examples=["ivanov@rental.example"])
    password: str = Field(min_length=1, max_length=128, description="Пароль.", examples=["User12345!"])
    _email = field_validator("email")(classmethod(lambda cls, v: check_email(v)))


class LoginData(BaseModel):
    id: UUID = Field(description="Идентификатор записи; передаётся далее в заголовке X-User-Id.")
    email: str = Field(description="Email.")
    fullName: str = Field(description="ФИО.")
    role: str = Field(description="Роль: USER, OPERATOR или ADMIN.")


class PasswordResetRequest(StrictModel):
    email: str = Field(description="Email учётной записи.", examples=["ivanov@rental.example"])
    newPassword: str = Field(description="Новый пароль по правилам регистрации.", examples=["User98765!"])
    _email = field_validator("email")(classmethod(lambda cls, v: check_email(v)))
    _password = field_validator("newPassword")(classmethod(lambda cls, v: check_password(v)))


class PasswordChangedData(BaseModel):
    passwordChanged: bool = Field(description="Признак успешной замены пароля.")


class LoggedOutData(BaseModel):
    loggedOut: bool = Field(description="Признак завершения сеанса.")


class AccountData(BaseModel):
    id: UUID = Field(description="Идентификатор записи.")
    email: str = Field(description="Email.")
    fullName: str = Field(description="ФИО.")
    phone: str | None = Field(description="Контактный телефон или null.")
    role: str = Field(description="Роль учётной записи.")
    emailConfirmed: bool = Field(description="Признак подтверждения email.")
    driverLicenseNumber: str | None = Field(description="Номер удостоверения или null.")
    driverLicenseIssueDate: date | None = Field(description="Дата выдачи удостоверения или null.")
    driverLicenseExpiryDate: date | None = Field(description="Последний день действия удостоверения или null.")


class DriverLicenseRequest(StrictModel):
    driverLicenseNumber: str = Field(description="Номер удостоверения, 1–40 символов, уникален.", examples=["AB1234567"])
    driverLicenseIssueDate: date = Field(description="Дата выдачи удостоверения.", examples=["2020-06-01"])
    driverLicenseExpiryDate: date = Field(description="Последний день действия удостоверения.", examples=["2030-06-01"])
    _num = field_validator("driverLicenseNumber")(classmethod(lambda cls, v: check_license_number(v)))

    @model_validator(mode="after")
    def _dates(self):
        check_license_dates(self.driverLicenseIssueDate, self.driverLicenseExpiryDate)
        return self


class DriverLicenseData(BaseModel):
    driverLicenseNumber: str = Field(description="Номер удостоверения.")
    driverLicenseIssueDate: date = Field(description="Дата выдачи удостоверения.")
    driverLicenseExpiryDate: date = Field(description="Последний день действия удостоверения.")


# ---------- Справочники ----------

class BrandData(BaseModel):
    id: int = Field(description="Числовой идентификатор марки.")
    name: str = Field(description="Название марки.")


class ModelData(BaseModel):
    id: int = Field(description="Числовой идентификатор модели.")
    brandId: int = Field(description="Идентификатор марки.")
    name: str = Field(description="Название модели.")


# ---------- Автомобили ----------

CarStatusIn = Literal["AVAILABLE", "MAINTENANCE"]


class CarFields(StrictModel):
    @field_validator("year", check_fields=False)
    @classmethod
    def _year(cls, v):
        if v is not None and not 1950 <= v <= clock.today().year + 1:
            raise ValueError(f"Год выпуска должен быть от 1950 до {clock.today().year + 1}")
        return v

    @field_validator("registrationNumber", check_fields=False)
    @classmethod
    def _reg(cls, v):
        if v is None:
            return v
        v = v.strip()
        if not v or len(v) > 20:
            raise ValueError("Регистрационный номер должен содержать от 1 до 20 символов")
        return v

    @field_validator("dailyRate", check_fields=False)
    @classmethod
    def _rate(cls, v):
        if v is None:
            return v
        if v <= 0 or v > MAX_RATE:
            raise ValueError("Тариф должен быть больше 0 и не больше 99999999.99 BYN")
        if v != v.quantize(Decimal("0.01")):
            raise ValueError("Тариф указывается с точностью до двух знаков после запятой")
        return v


class CarCreateRequest(CarFields):
    modelId: int = Field(gt=0, description="Положительный идентификатор модели.", examples=[11])
    year: int = Field(description="Год выпуска от 1950 до следующего календарного года.", examples=[2021])
    registrationNumber: str = Field(description="Уникальный регистрационный номер, 1–20 символов.", examples=["7890 MN-7"])
    transmission: str = Field(min_length=1, description="Код из transmission_types.", examples=["MANUAL"])
    fuelType: str = Field(min_length=1, description="Код из fuel_types.", examples=["GASOLINE"])
    seats: int = Field(ge=2, le=9, description="Количество мест от 2 до 9.", examples=[5])
    dailyRate: Decimal = Field(description="Положительный суточный тариф, BYN.", examples=[60.0])
    status: CarStatusIn | None = Field(None, description="AVAILABLE (по умолчанию) или MAINTENANCE.")


class CarPatchRequest(CarFields):
    modelId: int | None = Field(None, gt=0, description="Положительный идентификатор модели.")
    year: int | None = Field(None, description="Год выпуска от 1950 до следующего календарного года.")
    registrationNumber: str | None = Field(None, description="Уникальный регистрационный номер, 1–20 символов.")
    transmission: str | None = Field(None, min_length=1, description="Код из transmission_types.")
    fuelType: str | None = Field(None, min_length=1, description="Код из fuel_types.")
    seats: int | None = Field(None, ge=2, le=9, description="Количество мест от 2 до 9.")
    dailyRate: Decimal | None = Field(None, description="Положительный суточный тариф, BYN.", examples=[65.0])
    status: CarStatusIn | None = Field(None, description="AVAILABLE или MAINTENANCE.")

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле для изменения")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"Поле {name} не может быть null")
        return self


class CarListItem(BaseModel):
    id: UUID = Field(description="Идентификатор автомобиля.")
    brand: str = Field(description="Название марки.")
    model: str = Field(description="Название модели.")
    dailyRate: float = Field(description="Текущий суточный тариф, BYN.")
    status: str = Field(description="Текущее состояние: AVAILABLE, RENTED или MAINTENANCE.")
    available: bool = Field(description="Доступность сейчас или на заданный период.")


class CarCard(BaseModel):
    id: UUID = Field(description="Идентификатор автомобиля.")
    brand: str = Field(description="Название марки.")
    model: str = Field(description="Название модели.")
    year: int = Field(description="Год выпуска.")
    registrationNumber: str = Field(description="Регистрационный номер.")
    transmission: str = Field(description="Код из transmission_types.")
    fuelType: str = Field(description="Код из fuel_types.")
    seats: int = Field(description="Количество мест.")
    dailyRate: float = Field(description="Текущий суточный тариф, BYN.")
    status: str = Field(description="Текущее состояние автомобиля.")
    available: bool = Field(description="Доступность сейчас или на заданный период.")
    isArchived: bool | None = Field(None, description="Только для OPERATOR и ADMIN: признак архивной записи.")


class CarCreatedData(BaseModel):
    id: UUID = Field(description="Идентификатор автомобиля.")
    registrationNumber: str = Field(description="Регистрационный номер.")
    status: str = Field(description="Текущее состояние автомобиля.")


class UpdatedData(BaseModel):
    id: UUID = Field(description="Идентификатор записи.")
    updatedAt: str = Field(description="Момент последнего изменения (ISO 8601).")


class ArchivedData(BaseModel):
    id: UUID = Field(description="Идентификатор автомобиля.")
    archived: bool = Field(description="Признак логического удаления.")


# ---------- Аренды ----------

class RentalCreateRequest(StrictModel):
    carId: UUID = Field(description="Идентификатор автомобиля.", examples=["bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbb001"])
    startAt: AwareDatetime = Field(description="Начало периода с часовым поясом, не в прошлом.", examples=["2026-11-20T10:00:00+03:00"])
    endAt: AwareDatetime = Field(description="Конец периода, строго позже начала, не более 365 суток.", examples=["2026-11-22T10:00:00+03:00"])


class RentalStatusRequest(StrictModel):
    status: Literal["CONFIRMED", "ACTIVE", "COMPLETED", "CANCELLED"] = Field(description="Новый статус заявки.", examples=["CONFIRMED"])


class RentalListItem(BaseModel):
    id: UUID = Field(description="Идентификатор аренды.")
    carId: UUID = Field(description="Идентификатор автомобиля.")
    startAt: str = Field(description="Начало периода (ISO 8601).")
    endAt: str = Field(description="Конец периода (ISO 8601).")
    status: str = Field(description="Статус заявки из rental_statuses.")
    totalPrice: float = Field(description="Стоимость в BYN = число суток × снимок тарифа.")


class RentalCreatedData(BaseModel):
    id: UUID = Field(description="Идентификатор аренды.")
    carId: UUID = Field(description="Идентификатор автомобиля.")
    startAt: str = Field(description="Начало периода.")
    endAt: str = Field(description="Конец периода.")
    status: str = Field(description="Статус заявки (PENDING).")
    rentalDays: int = Field(description="Оплачиваемые сутки, от 1 до 365.")
    dailyRateSnapshot: float = Field(description="Суточный тариф при оформлении, BYN.")
    totalPrice: float = Field(description="Стоимость в BYN.")


class RentalCard(RentalCreatedData):
    accountId: UUID = Field(description="Идентификатор учётной записи клиента.")
    driverLicenseNumber: str | None = Field(description="Номер удостоверения из текущего профиля клиента.")


class RentalStatusData(BaseModel):
    id: UUID = Field(description="Идентификатор аренды.")
    status: str = Field(description="Статус заявки.")


class RentalStatusChangedData(RentalStatusData):
    updatedAt: str = Field(description="Момент последнего изменения.")


# ---------- Данные клиента и операторы ----------

class ContactPatchRequest(LicenseBlockMixin):
    fullName: str | None = Field(None, description="Непустое ФИО, до 200 символов.")
    phone: str | None = Field(None, description="Контактный телефон до 25 символов; null очищает поле.", examples=["+375291110003"])

    @field_validator("fullName")
    @classmethod
    def _name(cls, v):
        if v is None:
            raise ValueError("ФИО не может быть null")
        return check_full_name(v)

    _phone = field_validator("phone")(classmethod(lambda cls, v: check_phone(v)))

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле для изменения")
        return self


class ContactData(BaseModel):
    id: UUID = Field(description="Идентификатор учётной записи.")
    fullName: str = Field(description="ФИО.")
    phone: str | None = Field(description="Телефон или null.")
    driverLicenseNumber: str | None = Field(description="Номер удостоверения или null.")
    driverLicenseIssueDate: date | None = Field(description="Дата выдачи или null.")
    driverLicenseExpiryDate: date | None = Field(description="Срок действия или null.")


class OperatorListItem(BaseModel):
    id: UUID = Field(description="Идентификатор оператора.")
    email: str = Field(description="Email.")
    fullName: str = Field(description="ФИО.")
    phone: str | None = Field(description="Телефон или null.")
    isBlocked: bool = Field(description="Признак блокировки.")
    createdAt: str = Field(description="Момент создания записи.")


class OperatorList(BaseModel):
    items: list[OperatorListItem] = Field(description="Операторы, отсортированные по email.")
    total: int = Field(description="Количество операторов.")


class OperatorCard(BaseModel):
    id: UUID = Field(description="Идентификатор оператора.")
    email: str = Field(description="Email.")
    fullName: str = Field(description="ФИО.")
    phone: str | None = Field(description="Телефон или null.")
    isBlocked: bool = Field(description="Признак блокировки.")
    emailConfirmed: bool = Field(description="Признак подтверждения email.")


class OperatorCreateRequest(StrictModel):
    email: str = Field(description="Email оператора.", examples=["new.operator@rental.example"])
    password: str = Field(description="Пароль 8–128 символов, буква и цифра.", examples=["User12345!"])
    fullName: str = Field(description="ФИО.", examples=["Соколова Ольга Игоревна"])
    phone: str | None = Field(None, description="Телефон до 25 символов.", examples=["+375291110006"])
    _email = field_validator("email")(classmethod(lambda cls, v: check_email(v)))
    _password = field_validator("password")(classmethod(lambda cls, v: check_password(v)))
    _name = field_validator("fullName")(classmethod(lambda cls, v: check_full_name(v)))
    _phone = field_validator("phone")(classmethod(lambda cls, v: check_phone(v)))


class OperatorCreatedData(BaseModel):
    id: UUID = Field(description="Идентификатор оператора.")
    email: str = Field(description="Email.")
    role: str = Field(description="Всегда OPERATOR.")
    emailConfirmed: bool = Field(description="false — оператор подтверждает email перед первым входом.")


class OperatorPatchRequest(StrictModel):
    fullName: str | None = Field(None, description="Непустое ФИО, до 200 символов.")
    phone: str | None = Field(None, description="Телефон до 25 символов; null очищает поле.")
    isBlocked: bool | None = Field(None, description="true — заблокировать, false — разблокировать.", examples=[True])

    @field_validator("fullName")
    @classmethod
    def _name(cls, v):
        if v is None:
            raise ValueError("ФИО не может быть null")
        return check_full_name(v)

    @field_validator("isBlocked")
    @classmethod
    def _blocked(cls, v):
        if v is None:
            raise ValueError("isBlocked не может быть null")
        return v

    _phone = field_validator("phone")(classmethod(lambda cls, v: check_phone(v)))

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("Передайте хотя бы одно поле для изменения")
        return self


class OperatorPatchedData(BaseModel):
    id: UUID = Field(description="Идентификатор оператора.")
    fullName: str = Field(description="ФИО.")
    phone: str | None = Field(description="Телефон или null.")
    isBlocked: bool = Field(description="Признак блокировки.")
