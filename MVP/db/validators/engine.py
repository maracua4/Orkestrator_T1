from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re

def valid_isin(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{2}[A-Za-z0-9]{9}[0-9]", value):
        return False
    expanded = "".join(str(ord(c.upper()) - 55) if c.isalpha() else c for c in value)
    digits = [int(c) for c in expanded]
    total = 0
    parity = len(digits) % 2
    for i, digit in enumerate(digits):
        if i % 2 == parity:
            digit *= 2
        total += digit // 10 + digit % 10
    return total % 10 == 0

def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))

def validate_record(record, check_type, field_name=None, params=None):
    params = params or {}
    value = record.get(field_name) if field_name else None
    if check_type == "not_null":
        ok = value is not None and value != ""
        return ("ok", "Значение заполнено") if ok else ("error", "Обязательное значение отсутствует")
    if check_type == "unique":
        ok = not params.get("duplicates")
        return ("ok", "Дубликаты не найдены") if ok else ("error", "Найдены дубликаты")
    if check_type == "composite_unique":
        cols = params.get("columns", [])
        key = tuple(record.get(c) for c in cols)
        duplicates = {tuple(x) for x in params.get("duplicate_keys", [])}
        ok = bool(cols) and all(v is not None for v in key) and key not in duplicates
        return ("ok", "Составной ключ уникален") if ok else ("error", "Нарушена уникальность составного ключа")
    if check_type in {"valid_date", "date_range"}:
        try:
            parsed = _date(value)
            if check_type == "date_range":
                low = _date(params["min"]) if params.get("min") else None
                high = _date(params["max"]) if params.get("max") else None
                if (low and parsed < low) or (high and parsed > high):
                    return "error", "Дата вне допустимого диапазона"
            return "ok", "Дата корректна"
        except (ValueError, TypeError, KeyError):
            return "error", "Некорректная дата"
    if check_type == "numeric":
        try:
            number = Decimal(str(value))
            if not number.is_finite():
                raise InvalidOperation
            if params.get("min") is not None and number < Decimal(str(params["min"])):
                return "error", "Меньше допустимого минимума"
            if params.get("max") is not None and number > Decimal(str(params["max"])):
                return "error", "Больше допустимого максимума"
            return "ok", "Числовое значение корректно"
        except (InvalidOperation, ValueError, TypeError):
            return "error", "Значение не является числом"
    if check_type == "isin_format":
        ok = isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z]{2}[A-Za-z0-9]{9}[0-9]", value))
        return ("ok", "Формат ISIN корректен") if ok else ("error", "Неверный формат ISIN")
    if check_type == "isin_checksum":
        return ("ok", "Контрольная цифра ISIN корректна") if valid_isin(value) else ("error", "Неверная контрольная цифра ISIN")
    if check_type == "dictionary":
        ok = value in set(params.get("allowed_values", []))
        return ("ok", "Значение есть в справочнике") if ok else ("error", "Значения нет в справочнике")
    if check_type == "cross_field":
        ops = {"<=": lambda a,b: a <= b, "<": lambda a,b: a < b,
               ">=": lambda a,b: a >= b, ">": lambda a,b: a > b, "==": lambda a,b: a == b}
        try:
            ok = ops[params.get("operator", "<=")](record[params["left"]], record[params["right"]])
            return ("ok", "Поля согласованы") if ok else ("error", "Нарушено условие между полями")
        except (KeyError, TypeError):
            return "missing", "Недостаточно данных для проверки"
    if check_type == "cross_run_compare":
        ok = value == params.get("previous_value")
        return ("ok", "Совпадает с предыдущей выгрузкой") if ok else ("error", "Отличается от предыдущей выгрузки")
    return "missing", f"Неизвестный тип проверки: {check_type}"
