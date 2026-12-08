// Время и числа. Всё показываем по времени Алматы (UTC+5) независимо от часового пояса браузера.

const OFFSET = 5 * 3600;
const DAY = 86400;

const WEEKDAY_IN = ["в воскресенье", "в понедельник", "во вторник", "в среду", "в четверг", "в пятницу", "в субботу"];

export function localDay(ts: number): number {
  return Math.floor((ts + OFFSET) / DAY);
}

export function localHour(ts: number): number {
  return new Date((ts + OFFSET) * 1000).getUTCHours();
}

export function clock(ts: number): string {
  return `${String(localHour(ts)).padStart(2, "0")}:00`;
}

/** «вчера», «сегодня», «завтра», «послезавтра» или «в понедельник» — относительно момента ref. */
export function dayWord(ts: number, ref: number): string {
  const diff = localDay(ts) - localDay(ref);
  if (diff === -1) return "вчера";
  if (diff === 0) return "сегодня";
  if (diff === 1) return "завтра";
  if (diff === 2) return "послезавтра";
  return WEEKDAY_IN[new Date((ts + OFFSET) * 1000).getUTCDay()];
}

export function partOfDay(ts: number): string {
  const h = localHour(ts);
  if (h < 6) return "ночью";
  if (h < 12) return "утром";
  if (h < 18) return "днём";
  return "вечером";
}

/** «Сегодня, 23:00» */
export function when(ts: number, ref: number): string {
  const word = dayWord(ts, ref);
  return `${word[0].toUpperCase()}${word.slice(1)}, ${clock(ts)}`;
}

export function pm(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : String(Math.round(value));
}

export function range(lo: number | null | undefined, hi: number | null | undefined): string {
  return `${pm(lo)}–${pm(hi)}`;
}

export function percent(share: number | null | undefined): string {
  return share == null ? "—" : `${Math.round(share * 100)} %`;
}

export function decimal(value: number | null | undefined, digits = 1): string {
  if (value == null) return "—";
  return value.toLocaleString("ru-RU", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function plural(n: number, one: string, few: string, many: string): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

/** «Турксибский» -> «Турксибском» (все районы Алматы — прилагательные на -ский). */
export function locative(name: string): string {
  return name.replace(/ий$/, "ом");
}
