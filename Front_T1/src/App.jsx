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

// Таблица проверок
function ChecksTable({ checks, onlyProblems }) {
  const rows = onlyProblems ? checks.filter((c) => c.status !== "ok") : checks;
  if (rows.length === 0) return <p className="muted">Проблем нет.</p>;
  return (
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
  );
}

function Details({ run }) {
  const [onlyProblems, setOnlyProblems] = useState(run.status !== "ok");

  if (!run) return <p className="muted">Запусков пока не было.</p>;

  return (
    <div className="details">
      <div className="run-meta">
        <span>
          Сквозной ID: <code>{run.runId}</code>
        </span>
        <span>Старт: {new Date(run.startedAt).toLocaleString("ru-RU")}</span>
      </div>

      <h4>Шаги выполнения</h4>
      <ol className="steps">
        {run.steps.map((s) => (
          <li key={s.id}>
            <div className="step-head">
              <strong>{s.name}</strong>
              <Badge status={s.status} />
              {s.status !== "skipped" && (
                <span className="muted">
                  {(s.durationMs / 1000).toFixed(1)} с
                </span>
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

function ProcessRow({ p, onRun, running }) {
  const [open, setOpen] = useState(false);
  const status = running ? "running" : p.status;
  const run = p.lastRun;

  return (
    <>
      <tr className="main-row">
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
          {/* «Последняя дата» показываем, если последний запуск успешный */}
          {status === "ok" || (status === "idle" && p.lastSuccessDate) ? (
            p.lastSuccessDate
          ) : (
            <span className="muted">
              {p.lastSuccessDate
                ? `последний успех: ${p.lastSuccessDate}`
                : "—"}
            </span>
          )}
        </td>
        <td>
          <button
            className="run"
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
              <Details run={run} key={run.runId} />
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
    setRunningIds((r) => [...r, id]);
    try {
      await runProcess(id);
      await load();
    } catch (e) {
      setError("Ошибка запуска процесса");
    } finally {
      setRunningIds((r) => r.filter((x) => x !== id));
    }
  };

  return (
    <div className="page">
      <header>
        <h1>Оркестратор бизнес-процессов</h1>
        {USE_MOCK && <span className="mock">демо-данные (заглушка)</span>}
      </header>

      {error && <div className="alert">{error}</div>}
      {loading ? (
        <p>Загрузка…</p>
      ) : (
        <table className="processes">
          <thead>
            <tr>
              <th></th>
              <th>Система</th>
              <th>Статус</th>
              <th>Последняя дата</th>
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
              />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
