import re
import pandas as pd
from sqlalchemy import select
from database.models import System, SourceTable, ValidationRule

# Заголовки подлежат сверке с фактическим файлом Валидация.xlsx.
ALIASES = {
 "source": ["таблица", "источник", "имя таблицы", "файл", "source_name"],
 "field": ["поле", "столбец", "field_name"],
 "type": ["тип данных", "data_type"],
 "checks": ["проверки", "проверка", "check_type"],
 "priority": ["приоритет", "severity"],
 "comment": ["комментарий", "comment"],
}
def norm(x): return re.sub(r"\\s+", " ", str(x).strip().lower())

def split_checks(value):
    if pd.isna(value) or not str(value).strip(): return []
    return [x.strip(" ;,\\n•-") for x in re.split(r"[;\\n]+", str(value)) if x.strip(" ;,\\n•-")]

def infer_check(text):
    t = text.lower()
    if "не пуст" in t or "обязатель" in t: return "not_null", {}
    if "составн" in t and ("уник" in t or "повтор" in t): return "composite_unique", {"needs_key_mapping": True}
    if "уник" in t or "дубл" in t or "повтор" in t: return "unique", {}
    if "isin" in t and ("контроль" in t or "цифр" in t): return "isin_checksum", {}
    if "isin" in t or "формат" in t: return "isin_format", {}
    if "дат" in t and ("диапаз" in t or "период" in t): return "date_range", {"needs_range": True}
    if "дат" in t: return "valid_date", {}
    if "числ" in t or "numeric" in t: return "numeric", {}
    return "cross_field", {"source_text": text, "needs_manual_mapping": True}

def import_excel_sheet(session, file_path, sheet_name, system_code=None,
                       default_rule_status="approved", source_kind="table"):
    frame = pd.read_excel(file_path, sheet_name=sheet_name)
    normalized = {norm(c): c for c in frame.columns}
    columns = {}
    for key, aliases in ALIASES.items():
        for alias in aliases:
            if norm(alias) in normalized:
                columns[key] = normalized[norm(alias)]
                break
    if "source" not in columns or "checks" not in columns:
        raise ValueError(f"Не найдены колонки источника/проверок: {list(frame.columns)}")
    system = session.scalar(select(System).where(System.code == system_code)) if system_code else None
    count = 0
    for _, row in frame.iterrows():
        source_name = str(row[columns["source"]]).strip()
        if not source_name or source_name.lower() == "nan": continue
        source = session.scalar(select(SourceTable).where(
            SourceTable.name == source_name,
            SourceTable.system_id == (system.id if system else None)))
        if source is None:
            source = SourceTable(name=source_name, kind=source_kind,
                                 system_id=system.id if system else None)
            session.add(source); session.flush()
        field = str(row[columns["field"]]).strip() if "field" in columns and pd.notna(row[columns["field"]]) else None
        dtype = str(row[columns["type"]]).strip() if "type" in columns and pd.notna(row[columns["type"]]) else None
        priority = str(row[columns["priority"]]).strip().lower() if "priority" in columns and pd.notna(row[columns["priority"]]) else "high"
        severity = "medium" if priority in {"средний", "средняя", "medium"} else "high"
        comment = str(row[columns["comment"]]) if "comment" in columns and pd.notna(row[columns["comment"]]) else None
        for check in split_checks(row[columns["checks"]]):
            check_type, params = infer_check(check)
            session.add(ValidationRule(source_id=source.id, field_name=field, data_type=dtype,
                is_required=check_type == "not_null", check_type=check_type,
                check_params={**params, "source_text": check}, severity=severity,
                rule_status=default_rule_status, comment=comment))
            count += 1
    session.flush()
    return count
