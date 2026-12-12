"""Текущее время сервера и работа с часовым поясом Минска."""

from datetime import date, datetime, time, timedelta, timezone

from app.config import APP_NOW

# В Беларуси круглый год UTC+3, переходов на летнее время нет.
MINSK = timezone(timedelta(hours=3), "Europe/Minsk")


def now() -> datetime:
    """Текущий момент. Если в .env задано APP_NOW — «учебное время» из ТЗ."""
    if APP_NOW:
        return datetime.fromisoformat(APP_NOW).astimezone(MINSK)
    return datetime.now(MINSK).replace(microsecond=0)


def today() -> date:
    return now().date()


def minsk_midnight(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=MINSK)


def iso(dt: datetime | None) -> str | None:
    """Дата-время в формате ISO 8601 со смещением Минска: 2026-11-17T12:00:00+03:00."""
    if dt is None:
        return None
    return dt.astimezone(MINSK).isoformat(timespec="seconds")
