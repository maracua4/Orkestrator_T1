export const USE_MOCK = true;
const BASE_URL = "http://localhost:8000/api"; // TODO: адрес бэка

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const SYSTEMS = [
  {
    id: "broker",
    name: "Расчёт рыночных рисков брокерского бизнеса",
    note: "по внутренней методологии",
  },
  {
    id: "trading_book",
    name: "Расчёт рыночного риска торговой книги",
    note: "по внутренним моделям",
  },
];

const STEPS = [
  { id: "load", name: "Загрузка данных" },
  { id: "layout", name: "Раскладка данных" },
  { id: "calc", name: "Расчёт" },
];

const TABLES = [
  "РТС: контракты",
  "РТС: клиенты",
  "РТС: параметры сделок",
  "РТС: позиции",
];
const CHECKS = [
  "Уникальность сделки",
  "Уникальность ICIN",
  "Уникальность хэша",
  "Корректность дат",
];

const state = {
  broker: { lastSuccessDate: "2026-11-24", lastRun: null },
  trading_book: { lastSuccessDate: "2026-11-20", lastRun: null },
};

function buildMockRun(systemId) {
  const runId = crypto.randomUUID(); // сквозной ID процесса
  const r = Math.random();
  const scenario = r < 0.5 ? "ok" : r < 0.78 ? "error" : "crashed";
  const started = new Date();

  const steps = STEPS.map((s) => ({
    ...s,
    status: "ok",
    durationMs: 300 + Math.floor(Math.random() * 2500),
    checks: [],
  }));

  // проверки для шага «Загрузка данных»
  steps[0].checks = TABLES.flatMap((table) =>
    CHECKS.map((check) => ({
      table,
      check,
      status: "ok",
      expected: 1000,
      actual: 1000,
      message: "",
    })),
  );

  if (scenario === "error") {
    const bad = steps[0].checks.filter((_, i) => i === 2 || i === 9);
    bad[0].status = "error";
    bad[0].actual = 997;
    bad[0].message = "Найдено 3 дубля ICIN";
    bad[1].status = "error";
    bad[1].message = "Даты вне отчётного периода (12 строк)";
    steps[0].status = "error";
    steps[1].status = "skipped";
    steps[2].status = "skipped";
  }

  if (scenario === "crashed") {
    const t = steps[0].checks.filter((c) => c.table === "РТС: позиции");
    t.forEach((c) => {
      c.status = "missing";
      c.actual = 0;
      c.message = "Таблица пуста: не хватает данных (ожидалось 1000 строк)";
    });
    steps[0].status = "crashed";
    steps[1].status = "skipped";
    steps[2].status = "skipped";
  }

  const status = scenario;
  return {
    runId,
    status,
    startedAt: started.toISOString(),
    steps,
    systemId,
  };
}

// Список процессов с последним запуском
export async function getProcesses() {
  if (!USE_MOCK) {
    const res = await fetch(`${BASE_URL}/processes`); // TODO: подогнать под бэк
    return res.json();
  }
  await sleep(300);
  return SYSTEMS.map((s) => ({
    ...s,
    status: state[s.id].lastRun?.status ?? "idle",
    lastSuccessDate: state[s.id].lastSuccessDate,
    lastRun: state[s.id].lastRun,
  }));
}

// Запуск процесса
export async function runProcess(systemId) {
  if (!USE_MOCK) {
    const res = await fetch(`${BASE_URL}/processes/${systemId}/run`, {
      method: "POST",
    }); // TODO
    return res.json();
  }
  await sleep(1800);
  const run = buildMockRun(systemId);
  state[systemId].lastRun = run;
  if (run.status === "ok") {
    state[systemId].lastSuccessDate = new Date().toISOString().slice(0, 10);
  }
  return { ...run, lastSuccessDate: state[systemId].lastSuccessDate };
}
