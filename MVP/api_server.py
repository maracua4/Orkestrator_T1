import json
import os
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = Path(os.getenv("PIPELINE_CONFIG", ROOT_DIR / "config" / "pipeline.json"))
INPUT_DIR = Path(os.getenv("PIPELINE_INPUT", ROOT_DIR / "input"))
OUTPUT_DIR = Path(os.getenv("PIPELINE_OUTPUT", ROOT_DIR / "output"))

DEFAULT_ORCHESTRATOR = (
    ROOT_DIR / "build" / "Release" / "orchestrator.exe"
    if os.name == "nt"
    else ROOT_DIR / "build" / "orchestrator"
)
ORCHESTRATOR_BIN = Path(os.getenv("ORCHESTRATOR_BIN", DEFAULT_ORCHESTRATOR))

app = FastAPI(title="Orchestrator Bridge API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _map_status(raw: str | None) -> str:
    val = (raw or "").upper()
    mapping = {
        "SUCCESS": "ok",
        "OK": "ok",
        "ERROR": "error",
        "FAILED": "crashed",
        "CRASHED": "crashed",
        "MISSING": "missing",
        "BLOCKED": "skipped",
        "SKIPPED": "skipped",
        "NOT_IN_SCOPE": "skipped",
        "QUEUED": "idle",
        "RUNNING": "running",
    }
    return mapping.get(val, raw.lower() if raw else "idle")


def _get_systems_from_config() -> list[dict]:
    cfg = _load_json(CONFIG_PATH, {"services": []})
    systems = []
    for svc in cfg.get("services", []):
        folder = svc.get("input_folder") or "broker"
        systems.append(
            {
                "id": folder,
                "name": svc.get("name") or folder,
                "note": "по внутренней методологии" if svc.get("enabled", True) else "отключён в конфиге",
                "enabled": svc.get("enabled", True),
                "files": [f.get("name") for f in svc.get("files", [])],
            }
        )
    return systems


RUNS_DIR = OUTPUT_DIR / "runs"


def _system_name(system_id: str) -> str | None:
    for s in _get_systems_from_config():
        if s["id"] == system_id:
            return s["name"]
    return None


def _find_service(raw_run: dict, system_id: str) -> dict | None:
    """Ищем в last_run.json ТОЛЬКО сервис этой системы. Без запасного варианта «первый сервис»:
    иначе результат одной системы показывается во всех карточках."""
    name = _system_name(system_id)
    for svc in raw_run.get("services", []):
        if system_id in (svc.get("folder"), svc.get("input_folder")) or (name and svc.get("name") == name):
            return svc
    return None


def _worst(*statuses: str) -> str:
    rank = {"ok": 0, "idle": 0, "skipped": 0, "running": 1, "error": 2, "missing": 3, "crashed": 3}
    return max(statuses, key=lambda x: rank.get(x, 2))


def _build_run_payload(system_id: str, raw_run: dict | None) -> dict | None:
    if not raw_run:
        return None
    matched_svc = _find_service(raw_run, system_id)
    if matched_svc is None:
        return None

    checks = []
    for f in matched_svc.get("files", []):
        file_name = f.get("file", "unknown.xlsx")
        f_status = _map_status(f.get("status"))
        failed_names = set()
        for chk in f.get("checks", []):
            passed = bool(chk.get("passed", True))
            if not passed:
                failed_names.add(chk.get("name"))
            checks.append(
                {
                    "table": file_name,
                    "check": chk.get("name", "Проверка"),
                    "expected": f.get("rows_read", "—"),
                    "actual": f.get("rows_selected_for_load", f.get("rows_read", "—")),
                    "status": "ok" if passed else ("missing" if f_status == "crashed" else "error"),
                    "message": chk.get("detail", ""),
                }
            )
        for err in f.get("errors", []):
            if err.get("check") in failed_names:
                continue  # эта проверка уже есть строкой выше, не дублируем
            checks.append(
                {
                    "table": file_name,
                    "check": err.get("check", "Ошибка"),
                    "expected": "корректные данные",
                    "actual": "ошибка",
                    "status": "missing" if f_status == "crashed" else "error",
                    "message": err.get("detail", ""),
                }
            )
        for warn in f.get("warnings", []):
            checks.append(
                {
                    "table": file_name,
                    "check": warn.get("check", "Предупреждение"),
                    "expected": "—",
                    "actual": "—",
                    "status": "ok",
                    "message": warn.get("detail", ""),
                }
            )

    # Шаги C++: File loading, Validation, Transformation and splitting, Risk calculation.
    # Шаги интерфейса: загрузка = загрузка + проверки, раскладка = преобразование, расчёт = расчёт.
    raw = {st.get("name"): _map_status(st.get("status")) for st in matched_svc.get("steps", [])}
    load_status = _worst(raw.get("File loading", "ok"), raw.get("Validation", "ok"))
    if any(c["status"] == "missing" for c in checks):
        load_status = "crashed"
    elif any(c["status"] == "error" for c in checks):
        load_status = _worst(load_status, "error")
    # Длительность шагов берём из отчёта C++, только если он её отдаёт. Иначе None: интерфейс её не покажет,
    # вместо выдуманного числа (раньше везде стояло 250 мс, то есть «0.3 с»).
    dur = {st.get("name"): st.get("durationMs", st.get("duration_ms")) for st in matched_svc.get("steps", [])}

    def _ms(*names):
        vals = [dur.get(n) for n in names]
        return sum(vals) if vals and all(isinstance(v, (int, float)) for v in vals) else None

    steps = [
        {"id": "load", "name": "Загрузка данных", "status": load_status,
         "durationMs": _ms("File loading", "Validation"), "checks": checks},
        {"id": "layout", "name": "Раскладка данных",
         "status": raw.get("Transformation and splitting", "skipped"),
         "durationMs": _ms("Transformation and splitting"), "checks": []},
        {"id": "calc", "name": "Расчёт",
         "status": raw.get("Risk calculation", "skipped"),
         "durationMs": _ms("Risk calculation"), "checks": []},
    ]

    return {
        "runId": raw_run.get("run_id") or str(uuid.uuid4()),
        "status": _map_status(matched_svc.get("status")),
        "startedAt": raw_run.get("started_at") or datetime.now(timezone.utc).isoformat(),
        "steps": steps,
        "systemId": system_id,
    }


def _save_run(system_id: str, payload: dict) -> None:
    """Каждая система хранит свой последний запуск: last_run.json перезаписывается любым запуском."""
    try:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        (RUNS_DIR / f"{system_id}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _compute_last_success_date(system_id: str, last_run: dict | None, state: dict) -> str | None:
    if last_run and last_run.get("status") == "ok":
        started = str(last_run.get("startedAt") or "")
        if len(started) >= 10:
            return started[:10]
    # даты только по файлам этой системы (ключи state.json содержат имя файла)
    names = next((s["files"] for s in _get_systems_from_config() if s["id"] == system_id), [])
    own = {k: v for k, v in state.items() if any(n and n in str(k) for n in names)}
    pool = own if own else state
    dates = [
        v.get("last_success_date")
        for v in pool.values()
        if isinstance(v, dict) and v.get("last_success_date")
    ]
    return max(dates) if dates else None


@app.get("/api/processes")
def get_processes():
    systems = _get_systems_from_config()
    raw_last_run = _load_json(OUTPUT_DIR / "last_run.json", None)
    state = _load_json(OUTPUT_DIR / "state.json", {})

    result = []
    for sys_item in systems:
        sid = sys_item["id"]
        run_payload = _load_json(RUNS_DIR / f"{sid}.json", None) or _build_run_payload(sid, raw_last_run)
        status = run_payload["status"] if run_payload else "idle"
        last_success = _compute_last_success_date(sid, run_payload, state)
        result.append(
            {
                "id": sid,
                "name": sys_item["name"],
                "note": sys_item["note"],
                "status": status,
                "lastSuccessDate": last_success,
                "lastRunAt": run_payload["startedAt"] if run_payload else None,
                "lastRun": run_payload,
            }
        )
    return result


@app.post("/api/processes/{system_id}/run")
def run_process(system_id: str):
    systems = {s["id"]: s for s in _get_systems_from_config()}
    if system_id not in systems:
        raise HTTPException(status_code=404, detail=f"Unknown process: {system_id}")
    if not ORCHESTRATOR_BIN.exists():
        raise HTTPException(
            status_code=500,
            detail=f"Orchestrator binary not found at {ORCHESTRATOR_BIN}. Build it with CMake first.",
        )

    cmd = [
        str(ORCHESTRATOR_BIN),
        str(CONFIG_PATH),
        str(INPUT_DIR),
        str(OUTPUT_DIR),
        system_id,
    ]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT_DIR))
    elapsed_ms = int((time.perf_counter() - t0) * 1000)  # реальное время работы оркестратора

    raw_last_run = _load_json(OUTPUT_DIR / "last_run.json", None)
    if raw_last_run is None:
        raw_last_run = {
            "run_id": str(uuid.uuid4()),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "status": "FAILED" if proc.returncode != 0 else "SUCCESS",
            "services": [],
        }

    state = _load_json(OUTPUT_DIR / "state.json", {})
    run_payload = _build_run_payload(system_id, raw_last_run)
    if run_payload is None:
        raise HTTPException(
            status_code=500,
            detail=f"В last_run.json нет результата для {system_id}. stderr: {proc.stderr.strip()[:300]}",
        )
    run_payload["durationMs"] = elapsed_ms
    _save_run(system_id, run_payload)
    last_success = _compute_last_success_date(system_id, run_payload, state)

    return {
        **run_payload,
        "lastSuccessDate": last_success,
        "lastRunAt": run_payload["startedAt"],
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "exitCode": proc.returncode,
    }