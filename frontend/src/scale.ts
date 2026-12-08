// Шкала качества воздуха по PM2.5 (границы EPA, редакция 2024) и цвета «дымки».
//
// Цвет — порядковая шкала одного янтарного оттенка: на тёмной карте чем грязнее
// воздух, тем ярче и гуще свечение. Ступени проверены валидатором: яркость растёт
// монотонно, соседние ступени различимы, нижняя видна на фоне ночи (≥ 2:1).

export const RAMP = ["#614a28", "#836032", "#a9783a", "#d3903f", "#f3ae51", "#fcd588"] as const;
export const NO_DATA = "#2a354a";

const UPPER = [9.0, 35.4, 55.4, 125.4, 225.4]; // верхние границы первых пяти категорий

export const LABELS = [
  "Хорошо",
  "Умеренно",
  "Вредно для чувствительных",
  "Вредно",
  "Очень вредно",
  "Опасно",
] as const;

// Для фраз вида «Сейчас в Алматы …»
export const PREDICATES = [
  "хорошо",
  "умеренно",
  "вредно для чувствительных групп",
  "вредно",
  "очень вредно",
  "опасно",
] as const;

export const SMOG_LEVEL = 35.5; // с этого уровня воздух вреден для чувствительных групп

export function level(pm: number | null | undefined): number | null {
  if (pm == null || !Number.isFinite(pm)) return null;
  const value = Math.round(Math.max(pm, 0) * 10) / 10;
  const i = UPPER.findIndex((upper) => value <= upper);
  return i === -1 ? UPPER.length : i;
}

export function color(pm: number | null | undefined): string {
  const l = level(pm);
  return l == null ? NO_DATA : RAMP[l];
}

/** Цвет текста поверх заливки ступени: светлый на тёмных ступенях, тёмный на ярких. */
export function inkOn(lvl: number | null): string {
  return lvl != null && lvl >= 3 ? "#0b1423" : "#ebf1f7";
}

export const RANGES = ["0–9", "9–35", "35–55", "55–125", "125–225", "больше 225"] as const;
