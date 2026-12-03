
from __future__ import annotations

import re
from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone

PASSPORT_SERIES_RE = re.compile(r"^\d{4}$")
PASSPORT_NUMBER_RE = re.compile(r"^\d{6}$")

MIN_PASSPORT_AGE = 14
MAX_AGE = 120

PASSPORT_RF_MIN_YEAR = 1985


def _digits_only(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _add_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:

        return value.replace(month=2, day=28, year=value.year + years)


def _age_on(day: date, born: date) -> int:
    years = day.year - born.year
    if (day.month, day.day) < (born.month, born.day):
        years -= 1
    return years


def clean_passport_series(value: str) -> str:
    digits = _digits_only(value)
    if not PASSPORT_SERIES_RE.fullmatch(digits):
        raise ValidationError("Серия паспорта — ровно 4 цифры (например, 4510).")
    return f"{digits[:2]} {digits[2:]}"


def clean_passport_number(value: str) -> str:
    digits = _digits_only(value)
    if not PASSPORT_NUMBER_RE.fullmatch(digits):
        raise ValidationError("Номер паспорта — ровно 6 цифр.")
    return digits


def clean_department_code(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    digits = _digits_only(raw)
    if len(digits) != 6:
        raise ValidationError("Код подразделения — 6 цифр, формат 123-456.")
    return f"{digits[:3]}-{digits[3:]}"


def clean_birth_date(value: date) -> date:
    today = timezone.localdate()
    if value > today:
        raise ValidationError("Дата рождения не может быть в будущем.")
    min_year = today.year - MAX_AGE
    if value.year < min_year:
        raise ValidationError(f"Год рождения слишком ранний (не раньше {min_year}).")
    age = _age_on(today, value)
    if age < MIN_PASSPORT_AGE:
        raise ValidationError(f"Для подачи заявки должно быть не меньше {MIN_PASSPORT_AGE} лет.")
    if age > MAX_AGE:
        raise ValidationError("Проверьте дату рождения.")
    return value


def clean_issue_date(value: date, *, birth_date: date | None = None) -> date:
    today = timezone.localdate()
    if value > today:
        raise ValidationError("Дата выдачи не может быть в будущем.")
    if value.year < PASSPORT_RF_MIN_YEAR:
        raise ValidationError(
            f"Укажите дату выдачи паспорта РФ (не раньше {PASSPORT_RF_MIN_YEAR} года)."
        )
    if birth_date is not None:
        if value < birth_date:
            raise ValidationError("Дата выдачи не может быть раньше даты рождения.")
        if value < _add_years(birth_date, MIN_PASSPORT_AGE):
            raise ValidationError(
                f"Паспорт не выдают раньше {MIN_PASSPORT_AGE} лет — проверьте даты."
            )
    return value


def birth_date_input_bounds() -> tuple[str, str]:
    today = timezone.localdate()
    oldest = date(today.year - MAX_AGE, 1, 1)
    youngest = _add_years(today, -MIN_PASSPORT_AGE)
    return oldest.isoformat(), youngest.isoformat()


def issue_date_input_bounds() -> tuple[str, str]:
    today = timezone.localdate()
    return date(PASSPORT_RF_MIN_YEAR, 1, 1).isoformat(), today.isoformat()
