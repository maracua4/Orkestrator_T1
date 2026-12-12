import { useEffect, useState } from "react";
import { getProcesses, runProcess, USE_MOCK } from "./api";
import "./App.css";

const STATUS = {
  idle: { label: "Не запускался", cls: "idle" },
  running: { label: "Выполняется…", cls: "running" },
  ok: { label: "Всё корректно", cls: "ok" },
  error: { label: "Ошибка", cls: "error" },
  crashed: { label: "Всё упало", cls: "crashed" },
  missing: { label: "Нет данных", cls: "crashed" },
  skipped: { label: "Пропущен", cls: "idle" },
};

function Badge({ status }) {
  const s = STATUS[status] ?? STATUS.idle;
  return <span className={`badge ${s.cls}`}>{s.label}</span>;
}

function formatDateTime(value) {
  if (!value) return null;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString("ru-RU");
}

function formatDuration(ms) {
  if (typeof ms !== "number" || Number.isNaN(ms)) return null;
  if (ms < 1000) return `${Math.round(ms)} мс`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} с`;
  const min = Math.floor(ms / 60000);
  const sec = Math.round((ms % 60000) / 1000);
  return `${min} мин ${String(sec).padStart(2, "0")} с`;
}

function ChecksTable({ checks, onlyProblems }) {
  const rows = onlyProblems ? checks.filter((c) => c.status !== "ok") : checks;
  if (rows.length === 0) return <p className="muted">Проблем нет.</p>;
  return (
    <div className="checks-wrap">
      <table className="checks">
        <thead>
          <tr>
            <th>Таблица</th>
            <th>Проверка</th>
            <th>Ожидалось</th>
            <th>Получено</th>
            <th>Статус</th>
            <th>Комментарий</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c, i) => (
            <tr key={i} className={c.status !== "ok" ? "row-bad" : ""}>
              <td>{c.table}</td>
              <td>{c.check}</td>
              <td>{c.expected}</td>
              <td>{c.actual}</td>
              <td>
                <Badge status={c.status} />
              </td>
              <td>{c.message || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Details({ run, fallbackMs }) {
  const [onlyProblems, setOnlyProblems] = useState(run.status !== "ok");

  if (!run) return <p className="muted">Запусков пока не было.</p>;

  const hasBackendTime = typeof run.durationMs === "number";
  const totalMs = hasBackendTime ? run.durationMs : fallbackMs;

  return (
    <div className="details">
      <div className="run-meta">
        <span>
          Сквозной ID: <code>{run.runId}</code>
        </span>
        <span>Старт: {formatDateTime(run.startedAt)}</span>
        {formatDuration(totalMs) && (
          <span>Длительность запуска: {formatDuration(totalMs)}</span>
        )}
      </div>

      <h4>Шаги выполнения</h4>
      <ol className="steps">
        {run.steps.map((s) => (
          <li key={s.id}>
            <div className="step-head">
              <strong>{s.name}</strong>
              <Badge status={s.status} />
              {hasBackendTime && s.status !== "skipped" && formatDuration(s.durationMs) && (
                <span className="muted">{formatDuration(s.durationMs)}</span>
              )}
            </div>
            {s.checks.length > 0 && (
              <>
                <label className="toggle">
                  <input
                    type="checkbox"
                    checked={onlyProblems}
                    onChange={(e) => setOnlyProblems(e.target.checked)}
                  />
                  показывать только проблемы
                </label>
                <ChecksTable checks={s.checks} onlyProblems={onlyProblems} />
              </>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function ProcessRow({ p, onRun, running, localMs }) {
  const [open, setOpen] = useState(false);
  const status = running ? "running" : p.status;
  const run = p.lastRun;
  // время последнего запуска: поле lastRunAt или время старта последнего запуска
  const lastRunAt = formatDateTime(p.lastRunAt ?? p.lastRun?.startedAt);

  return (
    <>
      <tr className={`main-row s-${status}`}>
        <td>
          <button
            className="plus"
            onClick={() => setOpen(!open)}
            aria-label="Подробнее"
          >
            {open ? "−" : "+"}
          </button>
        </td>
        <td>
          <div className="name">{p.name}</div>
          <div className="muted">{p.note}</div>
        </td>
        <td>
          <Badge status={status} />
        </td>
        <td>
          {lastRunAt ? (
            <>
              <div className="when">{lastRunAt}</div>
            </>
          ) : (
            <span className="muted">не запускался</span>
          )}
        </td>
        <td className="actions">
          <button
            className={`run ${running ? "is-running" : ""}`}
            disabled={running}
            onClick={() => onRun(p.id)}
          >
            {running ? "Идёт расчёт…" : "Запустить"}
          </button>
        </td>
      </tr>
      {open && (
        <tr className="details-row">
          <td></td>
          <td colSpan={4}>
            {run ? (
              <Details run={run} key={run.runId} fallbackMs={localMs[run.runId]} />
            ) : (
              <p className="muted">Запусков пока не было.</p>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

export default function App() {
  const [processes, setProcesses] = useState([]);
  const [runningIds, setRunningIds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [localMs, setLocalMs] = useState({}); // runId -> время запуска, измеренное на фронте

  const load = async () => {
    try {
      setProcesses(await getProcesses());
    } catch (e) {
      setError("Не удалось загрузить процессы (бэк недоступен?)");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleRun = async (id) => {
    setError(null);
    setRunningIds((r) => [...r, id]);
    try {
      const t0 = performance.now();
      const res = await runProcess(id);
      const ms = Math.round(performance.now() - t0);
      if (res?.runId) setLocalMs((m) => ({ ...m, [res.runId]: ms }));
      await load();
    } catch (e) {
      setError(
        e?.message
          ? `Ошибка запуска процесса: ${e.message}`
          : "Ошибка запуска процесса",
      );
    } finally {
      setRunningIds((r) => r.filter((x) => x !== id));
    }
  };

  return (
    <div className="page">
      <header>
        <div>
          <h1>Оркестратор бизнес-процессов</h1>
        </div>
        {USE_MOCK && <span className="mock">демо-данные (заглушка)</span>}
      </header>

      {error && <div className="alert">{error}</div>}
      {loading ? (
        <p className="muted">Загрузка…</p>
      ) : (
        <table className="processes">
          <thead>
            <tr>
              <th></th>
              <th>Система</th>
              <th>Статус</th>
              <th>Последний запуск</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {processes.map((p) => (
              <ProcessRow
                key={p.id}
                p={p}
                onRun={handleRun}
                running={runningIds.includes(p.id)}
                localMs={localMs}
              />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
