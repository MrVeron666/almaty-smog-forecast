// «Насколько точен прогноз»: честные метрики на неделях, которых модель не видела.
import * as format from "./format";
import { ICONS } from "./icons";
import type { Forecast, MetricsRow } from "./types";

export function createAbout(dialog: HTMLDialogElement, opener: HTMLButtonElement, data: Forecast): void {
  const metrics = data.metrics;
  dialog.replaceChildren();

  const close = document.createElement("button");
  close.type = "button";
  close.className = "dialog__close";
  close.setAttribute("aria-label", "Закрыть");
  close.innerHTML = ICONS.close;
  close.addEventListener("click", () => dialog.close());

  const title = document.createElement("h2");
  title.textContent = "Насколько точен прогноз";
  dialog.append(close, title);

  if (!metrics) {
    const p = document.createElement("p");
    p.textContent = "Модель ещё не обучена: запустите python -m smog train.";
    dialog.append(p);
  } else {
    const intro = document.createElement("p");
    intro.className = "dialog__lead";
    const smog = metrics.smog_hours ?? metrics.overall;
    const times = smog.mae_cams && smog.mae_model ? smog.mae_cams / smog.mae_model : null;
    intro.textContent =
      `Проверка на последних ${Math.round(metrics.test_days)} днях, которых модель не видела при обучении. ` +
      `В часы смога она ошибается в среднем на ${format.decimal(smog.mae_model)} мкг/м³` +
      (times && times > 1.2 ? ` — в ${format.decimal(times)} раза точнее глобальной модели CAMS.` : ".");
    dialog.append(intro);
    if (data.mode === "demo") {
      const demo = document.createElement("p");
      demo.className = "dialog__demo";
      demo.textContent = "Сейчас это метрики на синтетических демо-данных. На реальных данных датчиков они будут другими — " +
        "после запуска в режиме live модель переобучится и пересчитает их.";
      dialog.append(demo);
    }

    const figureTitle = document.createElement("h3");
    figureTitle.textContent = "Средняя ошибка в часы смога, мкг/м³ (меньше — лучше)";
    dialog.append(figureTitle, maeBars(smog));

    const tableTitle = document.createElement("h3");
    tableTitle.textContent = "По заблаговременности, все часы";
    dialog.append(tableTitle, horizonTable(metrics.by_horizon));

    const notes = document.createElement("ul");
    notes.className = "dialog__notes";
    for (const line of [
      `Интервал «вероятный диапазон» накрывает факт в ${format.percent(metrics.overall.coverage_80)} случаев при цели 80 %.`,
      `Категорию воздуха (хорошо, умеренно, вредно…) модель угадывает в ${format.percent(metrics.overall.category_hit)} часов.`,
      "«Как сейчас» — простейший прогноз: через N часов будет то же, что сейчас. CAMS с поправкой — глобальная модель, умноженная на текущее отношение «датчики / CAMS».",
      "Модель — градиентный бустинг, отдельно для 10-го, 50-го и 90-го процентилей. Признаки: недавние измерения, прогноз погоды (инверсия, ветер, высота слоя перемешивания, осадки, мороз) и прогноз CAMS. Калибровка интервалов пересчитывается каждые сутки.",
    ]) {
      const li = document.createElement("li");
      li.textContent = line;
      notes.append(li);
    }
    dialog.append(notes);
  }

  const sources = document.createElement("p");
  sources.className = "dialog__sources";
  sources.append(document.createTextNode("Данные: "));
  data.sources.forEach((source, i) => {
    if (i) sources.append(document.createTextNode(", "));
    if (source.url) {
      const a = document.createElement("a");
      a.href = source.url;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = source.name;
      sources.append(a);
    } else {
      sources.append(document.createTextNode(source.name));
    }
  });
  sources.append(document.createTextNode(". Границы районов © участники OpenStreetMap."));
  dialog.append(sources);

  opener.addEventListener("click", () => dialog.showModal());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close(); // клик по затемнению
  });
}

/** Одна серия, четыре способа: модель выделена цветом, остальные — нейтральные. */
function maeBars(row: MetricsRow): HTMLElement {
  const items: [string, number | null, boolean][] = [
    ["Наша модель", row.mae_model, true],
    ["CAMS с поправкой", row.mae_cams_corrected, false],
    ["«Как сейчас»", row.mae_persistence, false],
    ["CAMS как есть", row.mae_cams, false],
  ];
  const max = Math.max(...items.map(([, v]) => v ?? 0));
  const list = document.createElement("ul");
  list.className = "bars";
  for (const [label, value, highlight] of items) {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.className = "bars__name";
    name.textContent = label;
    const track = document.createElement("span");
    track.className = "bars__track";
    const bar = document.createElement("span");
    bar.className = highlight ? "bars__bar bars__bar--accent" : "bars__bar";
    bar.style.width = `${((value ?? 0) / max) * 100}%`;
    const number = document.createElement("span");
    number.className = "bars__value";
    number.textContent = format.decimal(value);
    track.append(bar, number);
    li.append(name, track);
    list.append(li);
  }
  return list;
}

function horizonTable(rows: (MetricsRow & { hours: string })[]): HTMLTableElement {
  const table = document.createElement("table");
  table.className = "data-table";
  const head = table.createTHead().insertRow();
  for (const title of ["Вперёд, ч", "Модель", "«Как сейчас»", "CAMS", "Диапазон накрыл"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = title;
    head.append(th);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = row.hours;
    tr.append(th);
    for (const value of [format.decimal(row.mae_model), format.decimal(row.mae_persistence),
      format.decimal(row.mae_cams), format.percent(row.coverage_80)]) {
      tr.insertCell().textContent = value;
    }
  }
  return table;
}
