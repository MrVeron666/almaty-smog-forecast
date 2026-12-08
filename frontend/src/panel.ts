// Панель района: значение в выбранный час, график, что делать и почему.
import { renderChart, renderLegend, renderTable } from "./chart";
import * as format from "./format";
import { ICONS } from "./icons";
import { color, LABELS, level, PREDICATES, SMOG_LEVEL } from "./scale";
import * as store from "./store";
import type { District, Forecast, Window } from "./types";

export function createPanel(root: HTMLElement): void {
  let chartHolder: HTMLElement | null = null;
  let reading: HTMLElement | null = null;

  const renderAll = () => {
    const { data, selected, hour } = store.get();
    const d = store.district(data, selected);
    root.replaceChildren();

    const head = document.createElement("header");
    head.className = "panel__head";
    const title = document.createElement("h2");
    title.textContent = `${d.name_ru} район`;
    const kk = document.createElement("p");
    kk.className = "panel__kk";
    kk.lang = "kk";
    kk.textContent = `${d.name_kk} ауданы`;
    const sensors = document.createElement("p");
    sensors.className = "panel__sensors";
    sensors.textContent = d.stations > 0
      ? `${d.stations} ${format.plural(d.stations, "датчик", "датчика", "датчиков")} в районе`
      : "Своих датчиков нет — значения оценены по соседним районам";
    head.append(title, kk, sensors);

    reading = document.createElement("section");
    reading.className = "reading";
    reading.setAttribute("aria-live", "polite");

    const chartBlock = block("Сутки назад и двое вперёд");
    chartHolder = document.createElement("div");
    chartHolder.className = "chart";
    const details = document.createElement("details");
    details.className = "table-toggle";
    const summary = document.createElement("summary");
    summary.textContent = "Показать таблицей";
    details.append(summary);
    details.addEventListener("toggle", () => {
      if (details.open && details.children.length === 1) details.append(renderTable(data, d));
    }, { once: false });
    chartBlock.append(chartHolder, renderLegend(), details);

    const actions = block("Что делать");
    actions.append(actionList(data, d));

    root.append(head, reading, chartBlock, actions);
    if (d.drivers.length) {
      const why = block("Почему так");
      why.append(driverList(d));
      root.append(why);
    }
    renderReading(data, d, hour);
    renderChart(chartHolder, data, d, hour);
  };

  const renderReading = (data: Forecast, d: District, hour: number) => {
    if (!reading) return;
    const r = store.readingAt(data, d, hour);
    const lvl = level(r.pm);
    reading.replaceChildren();

    const whenLine = document.createElement("p");
    whenLine.className = "reading__when";
    const ts = data.timeline[hour];
    whenLine.textContent = hour === data.now_index
      ? `Сейчас, ${format.clock(ts)}`
      : `${format.when(ts, data.issued_at)}, ${r.forecast ? "прогноз" : "измерено"}`;

    const value = document.createElement("p");
    value.className = "reading__value";
    const number = document.createElement("span");
    number.className = "reading__number";
    number.textContent = format.pm(r.pm);
    const unit = document.createElement("span");
    unit.className = "reading__unit";
    unit.textContent = "мкг/м³ PM2.5";
    value.append(number, unit);

    const category = document.createElement("p");
    category.className = "reading__category";
    const swatch = document.createElement("i");
    swatch.className = "swatch";
    swatch.style.background = color(r.pm);
    category.append(swatch, document.createTextNode(lvl == null ? "Нет данных" : LABELS[lvl]));

    reading.append(whenLine, value, category);
    if (r.forecast && r.p10 != null && r.p90 != null) {
      const rangeLine = document.createElement("p");
      rangeLine.className = "reading__range";
      rangeLine.textContent = `С вероятностью 80 % — от ${format.pm(r.p10)} до ${format.pm(r.p90)}`;
      reading.append(rangeLine);
    }
    if (hour === data.now_index && d.now.category) {
      const advice = document.createElement("p");
      advice.className = "reading__advice";
      advice.textContent = d.now.category.advice;
      reading.append(advice);
    }
  };

  store.subscribe((state, previous) => {
    if (state.selected !== previous.selected) return renderAll();
    if (state.hour !== previous.hour && chartHolder) {
      const d = store.district(state.data, state.selected);
      renderReading(state.data, d, state.hour);
      renderChart(chartHolder, state.data, d, state.hour);
    }
  });
  let lastWidth = 0;
  new ResizeObserver(() => {
    if (!chartHolder || Math.abs(chartHolder.clientWidth - lastWidth) < 4) return;
    lastWidth = chartHolder.clientWidth;
    const { data, selected, hour } = store.get();
    renderChart(chartHolder, data, store.district(data, selected), hour);
  }).observe(root);
  renderAll();
}

function block(heading: string): HTMLElement {
  const section = document.createElement("section");
  section.className = "block";
  const h3 = document.createElement("h3");
  h3.textContent = heading;
  section.append(h3);
  return section;
}

function at(ts: number, ref: number): string {
  const word = format.dayWord(ts, ref);
  return `${word[0].toUpperCase()}${word.slice(1)} в ${format.clock(ts)}`;
}

function span(w: Window, ref: number): string {
  const word = format.dayWord(w.start, ref);
  return `${word[0].toUpperCase()}${word.slice(1)}, ${format.clock(w.start)}–${format.clock(w.end)}`;
}

function predicate(pm: number): string {
  return PREDICATES[level(pm) ?? 0];
}

function actionList(data: Forecast, d: District): HTMLElement {
  const list = document.createElement("ul");
  list.className = "items";
  const ref = data.issued_at;
  const { ventilate, walk, peak, clears_at } = d.advice;

  if (ventilate) {
    const clean = ventilate.pm25 < SMOG_LEVEL;
    list.append(item("window", "Проветрить", clean
      ? `${at(ventilate.start, ref)} — около ${format.pm(ventilate.pm25)} мкг/м³, самое чистое время за сутки.`
      : `${at(ventilate.start, ref)} смога меньше всего — около ${format.pm(ventilate.pm25)}. Но и это ${predicate(ventilate.pm25)}: лучше включите очиститель воздуха.`));
  }
  if (walk) {
    const ok = walk.pm25 < SMOG_LEVEL;
    list.append(item("walk", "Погулять или пробежаться", ok
      ? `${span(walk, ref)} — около ${format.pm(walk.pm25)} мкг/м³, ${predicate(walk.pm25)}.`
      : `Даже в лучшее время (${span(walk, ref).toLowerCase()}) будет около ${format.pm(walk.pm25)} — ${predicate(walk.pm25)}. Тренировку лучше перенести в зал.`));
  }
  if (clears_at) {
    list.append(item("clear", "Когда станет чище", `${at(clears_at, ref)} — воздух опустится ниже вредного уровня.`));
  }
  if (peak.pm25 >= SMOG_LEVEL) {
    list.append(item("peak", "Пик смога", `${at(peak.ts, ref)}, до ${format.pm(peak.pm25)} мкг/м³. В это время окна лучше держать закрытыми.`));
  }
  return list;
}

function driverList(d: District): HTMLElement {
  const list = document.createElement("ul");
  list.className = "items";
  for (const driver of d.drivers) {
    const effect = driver.effect === "bad" ? "усиливает смог" : "очищает воздух";
    list.append(item(driver.kind, driver.title, driver.text, effect));
  }
  return list;
}

function item(icon: string, title: string, body: string, note?: string): HTMLLIElement {
  const li = document.createElement("li");
  li.className = "item";
  const glyph = document.createElement("span");
  glyph.className = "item__icon";
  glyph.innerHTML = ICONS[icon] ?? ICONS.info;
  const content = document.createElement("div");
  const strong = document.createElement("strong");
  strong.textContent = title;
  content.append(strong);
  if (note) {
    const tag = document.createElement("span");
    tag.className = "item__note";
    tag.textContent = note;
    content.append(tag);
  }
  const p = document.createElement("p");
  p.textContent = body;
  content.append(p);
  li.append(glyph, content);
  return li;
}
