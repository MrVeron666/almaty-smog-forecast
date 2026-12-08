// Шкала времени внизу страницы: «силуэт» смога по городу за 72 часа.
// Главный элемент управления — тянешь по нему, и вся страница показывает выбранный час.
import * as format from "./format";
import { color, LABELS, level, RAMP, RANGES } from "./scale";
import * as store from "./store";
import { columnPath, el, niceMax, text } from "./svg";

const HEIGHT = 108;
const PLOT_TOP = 22;
const PLOT_BOTTOM = 80; // базовая линия столбцов
const STEP_MS = 260;

export function createTimeline(root: HTMLElement): void {
  root.innerHTML = "";

  const play = document.createElement("button");
  play.type = "button";
  play.className = "timeline__play";
  play.setAttribute("aria-label", "Проиграть прогноз по часам");
  play.innerHTML = PLAY_ICON;

  const readout = document.createElement("div");
  readout.className = "timeline__readout";
  readout.setAttribute("aria-live", "polite");
  const readoutWhen = document.createElement("span");
  readoutWhen.className = "timeline__when";
  const readoutValue = document.createElement("span");
  readoutValue.className = "timeline__value";
  readout.append(readoutWhen, readoutValue);

  const plot = document.createElement("div");
  plot.className = "timeline__plot";
  const head = document.createElement("div");
  head.className = "timeline__head";
  const caption = document.createElement("p");
  caption.className = "timeline__caption";
  caption.textContent = "Весь город по часам: медиана восьми районов, PM2.5";
  const legend = document.createElement("ul");
  legend.className = "legend-scale";
  legend.setAttribute("aria-label", "Шкала качества воздуха, мкг/м³");
  LABELS.forEach((label, i) => {
    const li = document.createElement("li");
    li.title = `${RANGES[i]} мкг/м³`;
    const swatch = document.createElement("i");
    swatch.style.background = RAMP[i];
    li.append(swatch, document.createTextNode(label));
    legend.append(li);
  });
  head.append(caption, legend);
  const svgHolder = document.createElement("div");
  svgHolder.className = "timeline__svg";
  const tooltip = document.createElement("div");
  tooltip.className = "tooltip";
  tooltip.hidden = true;
  const slider = document.createElement("input");
  slider.type = "range";
  slider.className = "visually-hidden";
  slider.min = "0";
  slider.step = "1";
  slider.setAttribute("aria-label", "Час на шкале времени");
  plot.append(head, svgHolder, tooltip, slider);

  const controls = document.createElement("div");
  controls.className = "timeline__controls";
  controls.append(play, readout);
  root.append(controls, plot);

  let geometry = { left: 0, band: 1, count: 0 };
  let marker: SVGGElement | null = null;
  let timer: number | null = null;

  const render = () => {
    const { data } = store.get();
    const width = Math.max(svgHolder.clientWidth, 320);
    const count = data.timeline.length;
    const values = data.timeline.map((_, i) => store.cityAt(data, i));
    const { max } = niceMax(Math.max(...values.map((v) => v ?? 0)));
    const band = width / count;
    const barWidth = Math.min(24, Math.max(band - 2, 1));
    const y = (v: number) => PLOT_BOTTOM - (v / max) * (PLOT_BOTTOM - PLOT_TOP);
    geometry = { left: 0, band, count };

    const svg = el("svg", {
      width, height: HEIGHT, viewBox: `0 0 ${width} ${HEIGHT}`, role: "img",
      "aria-label": "PM2.5 по всему городу: прошлые сутки и прогноз на двое суток",
    });

    const nowX = (data.now_index + 1) * band;
    const sideLabels = band >= 9; // у линии «сейчас» подписи «измерено | прогноз»

    // границы суток и подписи дней
    data.timeline.forEach((ts, i) => {
      const startOfDay = i === 0 || format.localDay(ts) !== format.localDay(data.timeline[i - 1]);
      if (!startOfDay) return;
      const x = i * band;
      if (i > 0) el("line", { x1: x, x2: x, y1: 4, y2: PLOT_BOTTOM, class: "timeline__day-rule" }, svg);
      // подпись дня — только если до следующей полуночи хватает места
      let next = i + 1;
      while (next < count && format.localDay(data.timeline[next]) === format.localDay(ts)) next++;
      const room = (next - i) * band;
      // подпись дня не должна наезжать на «измерено | прогноз» (или на саму линию на узкой шкале)
      const labelLeft = x + 4;
      const nearNow = sideLabels
        ? labelLeft < nowX + 64 && labelLeft + 72 > nowX - 70
        : Math.abs(x - nowX) < 60 && x < nowX;
      if (room >= 64 && !nearNow) text(format.dayWord(ts, data.issued_at), { x: x + 4, y: 13, class: "timeline__day" }, svg);
    });

    // столбцы: измерения — плотные, прогноз — чуть прозрачнее
    const bars = el("g", {}, svg);
    values.forEach((value, i) => {
      if (value == null) return;
      const x = i * band + (band - barWidth) / 2;
      const top = y(value);
      // прогноз не делаем прозрачнее: на этой шкале «тусклее» значит «чище» — это ввело бы в заблуждение
      el("path", { d: columnPath(x, top, barWidth, PLOT_BOTTOM - top), fill: color(value) }, bars);
    });
    el("line", { x1: 0, x2: width, y1: PLOT_BOTTOM + 0.5, y2: PLOT_BOTTOM + 0.5, class: "timeline__baseline" }, svg);

    // граница «сейчас»: слева измерено, справа прогноз
    el("line", { x1: nowX, x2: nowX, y1: 4, y2: PLOT_BOTTOM + 6, class: "timeline__now" }, svg);
    if (sideLabels) {
      text("измерено", { x: nowX - 6, y: 13, class: "timeline__side", "text-anchor": "end" }, svg);
      text("прогноз", { x: nowX + 6, y: 13, class: "timeline__side" }, svg);
    }

    // часы под столбцами каждые 6 часов
    data.timeline.forEach((ts, i) => {
      const hour = format.localHour(ts);
      const cx = i * band + band / 2;
      if (i === data.now_index) {
        text("сейчас", { x: cx, y: PLOT_BOTTOM + 20, class: "timeline__tick timeline__tick--now", "text-anchor": "middle" }, svg);
      } else if (hour % (band < 8 ? 12 : 6) === 0 && Math.abs(i - data.now_index) * band > 34) {
        text(String(hour).padStart(2, "0"), { x: cx, y: PLOT_BOTTOM + 20, class: "timeline__tick", "text-anchor": "middle" }, svg);
      }
    });

    // маркер выбранного часа
    marker = el("g", { class: "timeline__marker" }, svg);
    el("rect", { x: 0, y: 2, width: band, height: PLOT_BOTTOM - 2, rx: 3, class: "timeline__marker-wash" }, marker);
    el("rect", { x: (band - Math.max(barWidth, 6)) / 2, y: 0, width: Math.max(barWidth, 6), height: 2, rx: 1, class: "timeline__marker-cap" }, marker);

    svgHolder.replaceChildren(svg);
    slider.max = String(count - 1);
    update();
  };

  const update = () => {
    const { data, hour } = store.get();
    if (marker) marker.setAttribute("transform", `translate(${hour * geometry.band},0)`);
    const ts = data.timeline[hour];
    const value = store.cityAt(data, hour);
    readoutWhen.textContent = hour === data.now_index ? `Сейчас, ${format.clock(ts)}` : format.when(ts, data.issued_at);
    const kind = hour > data.now_index ? "прогноз" : "измерено";
    readoutValue.textContent = `город: ${format.pm(value)} мкг/м³, ${kind}`;
    slider.value = String(hour);
    slider.setAttribute("aria-valuetext", `${readoutWhen.textContent}, ${readoutValue.textContent}`);
  };

  const indexAt = (clientX: number) => {
    const rect = svgHolder.getBoundingClientRect();
    const i = Math.floor((clientX - rect.left) / geometry.band);
    return Math.min(Math.max(i, 0), geometry.count - 1);
  };

  const showTooltip = (clientX: number) => {
    const { data } = store.get();
    const i = indexAt(clientX);
    const value = store.cityAt(data, i);
    const lvl = level(value);
    tooltip.replaceChildren();
    const strong = document.createElement("strong");
    strong.textContent = `${format.pm(value)} мкг/м³`;
    const small = document.createElement("span");
    small.textContent = `${format.when(data.timeline[i], data.issued_at)}${i > data.now_index ? ", прогноз" : ""}`;
    tooltip.append(strong, small);
    if (lvl != null) {
      const cat = document.createElement("span");
      cat.textContent = LABELS[lvl];
      tooltip.append(cat);
    }
    const rect = svgHolder.getBoundingClientRect();
    const x = (i + 0.5) * geometry.band;
    tooltip.style.left = `${Math.min(Math.max(x, 70), rect.width - 70)}px`;
    tooltip.hidden = false;
  };

  let dragging = false;
  svgHolder.addEventListener("pointerdown", (event) => {
    dragging = true;
    svgHolder.setPointerCapture(event.pointerId);
    stop();
    store.set({ hour: indexAt(event.clientX) });
  });
  svgHolder.addEventListener("pointermove", (event) => {
    if (dragging) store.set({ hour: indexAt(event.clientX) });
    if (event.pointerType === "mouse") showTooltip(event.clientX);
  });
  const endDrag = () => { dragging = false; };
  svgHolder.addEventListener("pointerup", endDrag);
  svgHolder.addEventListener("pointercancel", endDrag);
  svgHolder.addEventListener("pointerleave", () => { tooltip.hidden = true; });
  slider.addEventListener("input", () => { stop(); store.set({ hour: Number(slider.value) }); });

  // проигрывание: от текущего часа до конца прогноза
  const stop = () => {
    if (timer != null) window.clearInterval(timer);
    timer = null;
    if (store.get().playing) store.set({ playing: false });
  };
  play.addEventListener("click", () => {
    if (store.get().playing) return stop();
    const { data, hour } = store.get();
    if (hour >= data.timeline.length - 1) store.set({ hour: data.now_index });
    store.set({ playing: true });
    timer = window.setInterval(() => {
      const state = store.get();
      if (state.hour >= state.data.timeline.length - 1) return stop();
      store.set({ hour: state.hour + 1 });
    }, STEP_MS);
  });

  store.subscribe((state, previous) => {
    if (state.hour !== previous.hour) update();
    if (state.playing !== previous.playing) {
      play.innerHTML = state.playing ? PAUSE_ICON : PLAY_ICON;
      play.setAttribute("aria-label", state.playing ? "Остановить" : "Проиграть прогноз по часам");
    }
  });
  new ResizeObserver(() => render()).observe(svgHolder);
  render();
}

const PLAY_ICON = `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg>`;
const PAUSE_ICON = `<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><rect x="6.5" y="5.5" width="4" height="13" rx="1" fill="currentColor"/><rect x="13.5" y="5.5" width="4" height="13" rx="1" fill="currentColor"/></svg>`;
