// График района: сутки измерений, 48 часов прогноза с диапазоном и модель CAMS для сравнения.
import * as format from "./format";
import { LABELS, RAMP } from "./scale";
import type { District, Forecast, Num } from "./types";
import { el, niceMax, text } from "./svg";

const HEIGHT = 228; // вместе с полосой подписей оси X
const M = { top: 14, right: 12, bottom: 28, left: 40 };
const THRESHOLDS = [9, 35.4, 55.4, 125.4, 225.4]; // верхние границы категорий

export function renderChart(holder: HTMLElement, data: Forecast, d: District, selected: number): void {
  const width = Math.max(holder.clientWidth, 280);
  const n = data.timeline.length;
  const now = data.now_index;
  const pad = <T,>(values: T[], before: number): (T | null)[] => [...Array(before).fill(null), ...values];
  const observed: Num[] = [...d.observed, ...Array(n - d.observed.length).fill(null)];
  const p10 = pad(d.p10, now + 1);
  const p50 = pad(d.p50, now + 1);
  const p90 = pad(d.p90, now + 1);
  p10[now] = p50[now] = p90[now] = d.observed[now] ?? null; // прогноз продолжает последнее измерение

  const top = Math.max(...[...observed, ...p90, ...d.cams].map((v) => v ?? 0));
  const { max, step } = niceMax(top * 1.05);
  const plotW = width - M.left - M.right;
  const plotH = HEIGHT - M.top - M.bottom;
  const x = (i: number) => M.left + (i / (n - 1)) * plotW;
  const y = (v: number) => M.top + plotH - (v / max) * plotH;

  const svg = el("svg", {
    width, height: HEIGHT, viewBox: `0 0 ${width} ${HEIGHT}`, role: "img",
    "aria-label": `PM2.5 в районе: измерения за сутки и прогноз на 48 часов. Таблица значений — под графиком.`,
  });

  // сетка и ось Y
  for (let v = 0; v <= max; v += step) {
    el("line", { x1: M.left, x2: width - M.right, y1: y(v), y2: y(v), class: "chart__grid" }, svg);
    text(String(v), { x: M.left - 10, y: y(v) + 4, class: "chart__tick", "text-anchor": "end" }, svg);
  }
  // лента категорий вдоль оси Y: какой диапазон значений — какая категория
  const bounds = [0, ...THRESHOLDS, Infinity];
  for (let c = 0; c < bounds.length - 1 && bounds[c] < max; c++) {
    const hi = Math.min(bounds[c + 1], max);
    const ribbon = el("rect", {
      x: M.left - 5, y: y(hi), width: 3, height: Math.max(y(bounds[c]) - y(hi) - 1, 1), fill: RAMP[c],
    }, svg);
    const title = el("title", {}, ribbon);
    title.textContent = `${LABELS[c]}: ${hi === max && bounds[c + 1] > max ? `от ${Math.round(bounds[c])}` : `${Math.round(bounds[c])}–${Math.round(bounds[c + 1])}`} мкг/м³`;
  }

  // подписи времени: полночь и «сейчас»
  const midnights = data.timeline.map((ts, i) => (format.localHour(ts) === 0 ? i : -1)).filter((i) => i > 0);
  midnights.forEach((i, k) => {
    el("line", { x1: x(i), x2: x(i), y1: M.top, y2: M.top + plotH, class: "chart__day-rule" }, svg);
    // подпись дня ставим, если до следующей полуночи хватает места и она не наезжает на «сейчас»
    const room = x(midnights[k + 1] ?? n - 1) - x(i);
    const label = format.dayWord(data.timeline[i], data.issued_at);
    const clashesWithNow = x(now) > x(i) - 30 && x(now) < x(i) + label.length * 6.5 + 26;
    if (room >= label.length * 6.5 + 8 && !clashesWithNow) {
      text(label, { x: x(i) + 4, y: HEIGHT - 8, class: "chart__tick" }, svg);
    }
  });
  el("line", { x1: x(now), x2: x(now), y1: M.top, y2: M.top + plotH, class: "chart__now" }, svg);
  text("сейчас", { x: x(now), y: HEIGHT - 8, class: "chart__tick chart__tick--now", "text-anchor": "middle" }, svg);

  // диапазон p10–p90
  const bandPoints: string[] = [];
  for (let i = now; i < n; i++) if (p90[i] != null) bandPoints.push(`${x(i)},${y(p90[i]!)}`);
  for (let i = n - 1; i >= now; i--) if (p10[i] != null) bandPoints.push(`${x(i)},${y(p10[i]!)}`);
  if (bandPoints.length > 2) el("polygon", { points: bandPoints.join(" "), class: "chart__band" }, svg);

  const line = (values: Num[], cls: string) => {
    const segments: string[] = [];
    let current = "";
    values.forEach((v, i) => {
      if (v == null) {
        if (current) segments.push(current);
        current = "";
        return;
      }
      current += `${current ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    });
    if (current) segments.push(current);
    if (segments.length) el("path", { d: segments.join(""), class: cls }, svg);
  };
  line(d.cams, "chart__cams");
  line(observed, "chart__observed");
  line(p50, "chart__forecast");

  // выбранный на шкале времени час
  if (selected !== now) {
    el("line", { x1: x(selected), x2: x(selected), y1: M.top, y2: M.top + plotH, class: "chart__selected" }, svg);
  }

  // перекрестие и подсказка
  const cross = el("line", { x1: 0, x2: 0, y1: M.top, y2: M.top + plotH, class: "chart__cross", visibility: "hidden" }, svg);
  const dot = el("circle", { r: 4, class: "chart__dot", visibility: "hidden" }, svg);
  const hit = el("rect", { x: M.left, y: M.top, width: plotW, height: plotH, fill: "transparent" }, svg);
  const tooltip = document.createElement("div");
  tooltip.className = "tooltip";
  tooltip.hidden = true;

  const show = (clientX: number) => {
    const rect = svg.getBoundingClientRect();
    const i = Math.round(((clientX - rect.left - M.left) / plotW) * (n - 1));
    if (i < 0 || i >= n) return;
    const future = i > now;
    const value = future ? p50[i] : observed[i];
    cross.setAttribute("x1", String(x(i)));
    cross.setAttribute("x2", String(x(i)));
    cross.setAttribute("visibility", "visible");
    if (value != null) {
      dot.setAttribute("cx", String(x(i)));
      dot.setAttribute("cy", String(y(value)));
      dot.setAttribute("class", future ? "chart__dot chart__dot--forecast" : "chart__dot");
      dot.setAttribute("visibility", "visible");
    } else {
      dot.setAttribute("visibility", "hidden");
    }
    tooltip.replaceChildren();
    const head = document.createElement("span");
    head.textContent = format.when(data.timeline[i], data.issued_at);
    tooltip.append(head);
    const row = (value: string, label: string, key: string) => {
      const line = document.createElement("span");
      line.className = "tooltip__row";
      const swatch = document.createElement("i");
      swatch.className = `key key--${key}`;
      const strong = document.createElement("strong");
      strong.textContent = value;
      const caption = document.createElement("span");
      caption.textContent = label;
      line.append(swatch, strong, caption);
      tooltip.append(line);
    };
    if (future) {
      row(format.pm(p50[i]), "прогноз", "forecast");
      row(format.range(p10[i], p90[i]), "вероятный диапазон", "band");
    } else {
      row(format.pm(observed[i]), "измерено", "observed");
    }
    row(format.pm(d.cams[i]), "CAMS", "cams");
    // подсказка — сбоку от перекрестия, чтобы не закрывать линию под курсором,
    // но не дальше краёв графика: панель обрезает всё, что за ними
    tooltip.hidden = false;
    const tw = tooltip.offsetWidth;
    const onRight = x(i) < width / 2;
    const preferred = onRight ? x(i) + 12 : x(i) - 12 - tw;
    tooltip.style.left = `${Math.max(0, Math.min(preferred, width - tw))}px`;
  };
  const hide = () => {
    cross.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    tooltip.hidden = true;
  };
  hit.addEventListener("pointermove", (event) => show(event.clientX));
  hit.addEventListener("pointerleave", hide);

  holder.replaceChildren(svg, tooltip);
}

export function renderLegend(): HTMLElement {
  const legend = document.createElement("ul");
  legend.className = "legend";
  const items: [string, string][] = [
    ["observed", "Измерено"],
    ["forecast", "Прогноз"],
    ["band", "Вероятный диапазон (80 %)"],
    ["cams", "CAMS, глобальная модель"],
  ];
  for (const [key, label] of items) {
    const li = document.createElement("li");
    const swatch = document.createElement("i");
    swatch.className = `key key--${key}`;
    li.append(swatch, document.createTextNode(label));
    legend.append(li);
  }
  return legend;
}

/** Таблица значений — тот же график для тех, кому удобнее читать числа (и для скринридеров). */
export function renderTable(data: Forecast, d: District): HTMLTableElement {
  const table = document.createElement("table");
  table.className = "data-table";
  const head = table.createTHead().insertRow();
  for (const title of ["Время", "Измерено", "Прогноз", "Диапазон", "CAMS"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = title;
    head.append(th);
  }
  const body = table.createTBody();
  data.timeline.forEach((ts, i) => {
    const row = body.insertRow();
    const future = i > data.now_index;
    const j = i - data.now_index - 1;
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = format.when(ts, data.issued_at);
    row.append(th);
    for (const value of [
      future ? "" : format.pm(d.observed[i]),
      future ? format.pm(d.p50[j]) : "",
      future ? format.range(d.p10[j], d.p90[j]) : "",
      format.pm(d.cams[i]),
    ]) {
      row.insertCell().textContent = value;
    }
    if (i === data.now_index) row.className = "is-now";
  });
  return table;
}
