import "@fontsource-variable/geologica/full.css";
import "./styles.css";

import { createAbout } from "./about";
import { createMap } from "./map";
import { narrative } from "./narrative";
import { applyPaletteToCss } from "./scale";
import { createPanel } from "./panel";
import { createRanking } from "./ranking";
import * as format from "./format";
import * as store from "./store";
import { createTimeline } from "./timeline";
import type { Forecast, Shapes, Station } from "./types";

/** Статическая сборка (GitHub Pages) читает готовые файлы, обычная — API на FastAPI. */
const STATIC = import.meta.env.VITE_STATIC === "1";
const STALE_AFTER = 3 * 3600; // конвейер обновляет прогноз каждый час

function endpoint(name: string): string {
  // пути относительные: сайт на Pages живёт не в корне домена, а в /almaty-smog-forecast/
  return STATIC ? `data/${name}.json` : `api/${name}`;
}

/** «Обновлено сегодня в 16:00», а если конвейер давно не обновлялся — заметное предупреждение. */
function showFreshness(data: Forecast): void {
  const line = document.getElementById("freshness")!;
  const now = Date.now() / 1000;
  const stale = data.mode === "live" && now - data.issued_at > STALE_AFTER;
  const when = `${format.dayWord(data.issued_at, now)} в ${format.clock(data.issued_at)}`;
  line.textContent = stale ? `Обновлено ${when}. Новых данных пока нет` : `Обновлено ${when}`;
  line.classList.toggle("is-stale", stale);
  line.hidden = false;
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new Error(detail?.detail ?? `${url}: HTTP ${response.status}`);
  }
  return response.json() as Promise<T>;
}

function rememberedDistrict(data: Forecast): string | null {
  try {
    const slug = localStorage.getItem("district");
    return data.districts.some((d) => d.slug === slug) ? slug : null;
  } catch {
    return null; // хранилище может быть недоступно — это не повод ломать страницу
  }
}

async function main(): Promise<void> {
  const app = document.getElementById("app")!;
  applyPaletteToCss();
  try {
    const [data, shapes, stations] = await Promise.all([
      getJson<Forecast>(endpoint("forecast")),
      getJson<Shapes>(endpoint("districts")),
      getJson<Station[]>(endpoint("stations")).catch(() => [] as Station[]),
    ]);
    showFreshness(data);

    const worst = [...data.districts].sort((a, b) => (b.now.pm25 ?? 0) - (a.now.pm25 ?? 0))[0];
    store.init({
      data,
      selected: rememberedDistrict(data) ?? worst.slug,
      hour: data.now_index,
      playing: false,
    });
    store.subscribe((state, previous) => {
      if (state.selected === previous.selected) return;
      try {
        localStorage.setItem("district", state.selected);
      } catch {
        /* без запоминания района */
      }
    });

    document.getElementById("narrative")!.textContent = narrative(data);
    if (data.mode === "demo") document.getElementById("demo-badge")!.hidden = false;
    createAbout(
      document.getElementById("about") as HTMLDialogElement,
      document.getElementById("about-open") as HTMLButtonElement,
      data,
    );
    createRanking(document.getElementById("ranking")!);
    createPanel(document.getElementById("panel")!);
    createTimeline(document.getElementById("timeline")!);
    await createMap(document.getElementById("map")!, shapes, stations);
    app.classList.add("is-ready");
  } catch (error) {
    console.error(error);
    app.classList.add("is-error");
    const message = document.getElementById("error")!;
    message.hidden = false;
    const detail = message.querySelector(".error__detail");
    if (detail) detail.textContent = error instanceof Error ? error.message : String(error);
    const hint = message.querySelector(".error__hint");
    if (hint && STATIC) hint.textContent = "Проверьте подключение к интернету и обновите страницу.";
  }
}

void main();
