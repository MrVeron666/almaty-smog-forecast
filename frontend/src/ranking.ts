// Список районов: сравнение в выбранный час. Порядок — по текущему загрязнению и при
// прокрутке времени не меняется, чтобы строки не прыгали; меняется только длина полос.
import * as format from "./format";
import { color, LABELS, level } from "./scale";
import * as store from "./store";

export function createRanking(root: HTMLElement): void {
  const heading = document.createElement("h2");
  heading.className = "ranking__title";
  const list = document.createElement("ol");
  list.className = "ranking__list";
  root.replaceChildren(heading, list);

  const { data } = store.get();
  const order = [...data.districts].sort((a, b) => (b.now.pm25 ?? -1) - (a.now.pm25 ?? -1));
  const rows = new Map<string, { button: HTMLButtonElement; bar: HTMLElement; value: HTMLElement }>();

  for (const d of order) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "ranking__row";
    const name = document.createElement("span");
    name.className = "ranking__name";
    name.textContent = d.name_ru;
    const track = document.createElement("span");
    track.className = "ranking__track";
    const bar = document.createElement("span");
    bar.className = "ranking__bar";
    track.append(bar);
    const value = document.createElement("span");
    value.className = "ranking__value";
    button.append(name, track, value);
    button.addEventListener("click", () => store.set({ selected: d.slug }));
    li.append(button);
    list.append(li);
    rows.set(d.slug, { button, bar, value });
  }

  const update = () => {
    const { data, hour, selected } = store.get();
    const ts = data.timeline[hour];
    heading.textContent = hour === data.now_index ? "Районы сейчас" : `Районы: ${format.when(ts, data.issued_at).toLowerCase()}`;
    const readings = data.districts.map((d) => [d, store.readingAt(data, d, hour)] as const);
    const max = Math.max(60, ...readings.map(([, r]) => r.pm ?? 0));
    for (const [d, r] of readings) {
      const row = rows.get(d.slug);
      if (!row) continue;
      row.bar.style.width = `${Math.max(2, ((r.pm ?? 0) / max) * 100)}%`;
      row.bar.style.background = color(r.pm);
      row.value.textContent = format.pm(r.pm);
      const lvl = level(r.pm);
      row.button.setAttribute("aria-pressed", String(d.slug === selected));
      row.button.setAttribute("aria-label",
        `${d.name_ru}: ${format.pm(r.pm)} мкг/м³, ${lvl == null ? "нет данных" : LABELS[lvl].toLowerCase()}`);
    }
  };
  store.subscribe((state, previous) => {
    if (state.hour !== previous.hour || state.selected !== previous.selected) update();
  });
  update();
}
