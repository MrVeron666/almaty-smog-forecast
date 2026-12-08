// Шкала качества воздуха по PM2.5 (границы EPA, редакция 2024) и цвета «дымки».
//
// Цвет — порядковая шкала: на тёмной карте чем грязнее воздух, тем ярче и гуще дымка.
// Каждая палитра проверена валидатором: яркость растёт монотонно, соседние ступени
// различимы, нижняя ступень видна на фоне ночи (контраст ≥ 2:1).
// Сравнить палитры на своей карте: http://127.0.0.1:8000/?palette=rose

export const PALETTES = {
  lavender: { name: "Лаванда", ramp: ["#55486c", "#715e8f", "#9074b4", "#b08bd7", "#cea7f1", "#e8c9ff"] },
  rose: { name: "Роза", ramp: ["#6c4248", "#91555d", "#b76971", "#dc7f86", "#f99da0", "#ffc3c0"] },
  dusk: { name: "Сумерки", ramp: ["#3a526a", "#616491", "#9474ac", "#cc83b4", "#fa9baa", "#ffc3b0"] },
  // две краски: бирюзовый «чисто» -> коралловый «грязно» (допустимо для шкалы с понятным смыслом и легендой)
  teal: { name: "Бирюза и коралл", ramp: ["#1f5a5d", "#48736a", "#918259", "#d28a69", "#fe9b93", "#ffc0c4"] },
  amber: { name: "Янтарь", ramp: ["#614a28", "#836032", "#a9783a", "#d3903f", "#f3ae51", "#fcd588"] },
} as const;

export type PaletteKey = keyof typeof PALETTES;
const DEFAULT_PALETTE: PaletteKey = "dusk";

function pickPalette(): PaletteKey {
  const fromUrl = new URLSearchParams(window.location.search).get("palette");
  return fromUrl && fromUrl in PALETTES ? (fromUrl as PaletteKey) : DEFAULT_PALETTE;
}

export const PALETTE = pickPalette();
export const RAMP = PALETTES[PALETTE].ramp;
export const NO_DATA = "#2a354a";

/** Передаёт цвета палитры в CSS: акцент прогноза и его тёмный вариант для светлых подсказок. */
export function applyPaletteToCss(): void {
  const root = document.documentElement.style;
  root.setProperty("--haze", RAMP[4]);
  root.setProperty("--haze-ink", RAMP[1]);
}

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
