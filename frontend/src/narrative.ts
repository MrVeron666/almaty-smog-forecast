// Прогноз словами: одна-три фразы по данным для всего города.
import * as format from "./format";
import { level, PREDICATES, SMOG_LEVEL } from "./scale";
import type { Forecast } from "./types";

export function narrative(data: Forecast): string {
  const now = data.city.pm25_now;
  const ref = data.issued_at;
  const future = data.timeline.slice(data.now_index + 1);
  const p50 = data.city.p50;
  if (now == null) return "Свежих измерений пока нет. Прогноз появится, как только датчики передадут данные.";

  const sentences: string[] = [];
  sentences.push(`Сейчас в Алматы ${PREDICATES[level(now) ?? 0]}: ${format.pm(now)} мкг/м³ PM2.5.`);

  const ranked = [...data.districts]
    .filter((d) => d.now.pm25 != null)
    .sort((a, b) => (b.now.pm25 ?? 0) - (a.now.pm25 ?? 0));
  if (ranked.length > 1) {
    const worst = ranked[0];
    const best = ranked[ranked.length - 1];
    if ((worst.now.pm25 ?? 0) - (best.now.pm25 ?? 0) >= 15) {
      sentences.push(
        `Хуже всего в ${format.locative(worst.name_ru)} районе (${format.pm(worst.now.pm25)}), ` +
        `лучше всего в ${format.locative(best.name_ru)} (${format.pm(best.now.pm25)}).`,
      );
    }
  }

  const next24 = p50.slice(0, 24).map((v) => v ?? 0);
  const peakIndex = next24.indexOf(Math.max(...next24));
  const peak = next24[peakIndex];
  const clearIndex = now >= SMOG_LEVEL ? p50.findIndex((v) => v != null && v < SMOG_LEVEL) : -1;
  const smogIndex = now < SMOG_LEVEL ? p50.findIndex((v) => v != null && v >= SMOG_LEVEL) : -1;

  if (now >= SMOG_LEVEL && peak > now * 1.15 + 5) {
    const ts = future[peakIndex];
    const day = format.dayWord(ts, ref);
    sentences.push(`${day === "сегодня" ? "К" : `${cap(day)} к`} ${format.clock(ts)} станет хуже: до ${format.pm(peak)}.`);
  }
  if (clearIndex >= 0) {
    const ts = future[clearIndex];
    const reason = clearingReason(data, data.now_index + 1 + clearIndex);
    sentences.push(`${cap(format.dayWord(ts, ref))} ${format.partOfDay(ts)} воздух очистится${reason}.`);
  } else if (now >= SMOG_LEVEL) {
    sentences.push("Чистого воздуха в ближайшие двое суток не ждите.");
  } else if (smogIndex >= 0) {
    const ts = future[smogIndex];
    const top = Math.max(...p50.map((v) => v ?? 0));
    sentences.push(`${cap(format.dayWord(ts, ref))} ${format.partOfDay(ts)} начнётся смог: до ${format.pm(top)}.`);
  } else {
    sentences.push("Ближайшие двое суток воздух останется чистым — хорошее время проветрить квартиру.");
  }
  return sentences.join(" ");
}

function clearingReason(data: Forecast, index: number): string {
  const window = (series: (number | null)[]) => series.slice(Math.max(0, index - 12), index + 1).map((v) => v ?? 0);
  const snow = window(data.weather.snow).reduce((a, b) => a + b, 0);
  const precip = window(data.weather.precip).reduce((a, b) => a + b, 0);
  const wind = Math.max(...window(data.weather.wind));
  if (snow > 0.5) return ": пойдёт снег";
  if (precip > 0.5) return ": пройдёт дождь";
  if (wind > 4) return ": поднимется ветер";
  return "";
}

const cap = (s: string) => s[0].toUpperCase() + s.slice(1);
