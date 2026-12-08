// Общее состояние страницы. Источник правды один: выбранный район и выбранный час.
import type { District, Forecast, Num } from "./types";

export interface State {
  data: Forecast;
  selected: string; // slug района
  hour: number; // индекс на шкале времени (0..71)
  playing: boolean;
}

type Listener = (state: State, previous: State) => void;

let state: State;
const listeners = new Set<Listener>();

export function init(initial: State): void {
  state = initial;
}

export function get(): State {
  return state;
}

export function set(patch: Partial<State>): void {
  const previous = state;
  state = { ...state, ...patch };
  for (const listener of listeners) listener(state, previous);
}

export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function district(data: Forecast, slug: string): District {
  return data.districts.find((d) => d.slug === slug) ?? data.districts[0];
}

export interface Reading {
  pm: Num;
  forecast: boolean; // true — это прогноз, false — измерение
  p10: Num;
  p90: Num;
}

/** Значение района в час `index`: измерение для прошлого, медиана прогноза для будущего. */
export function readingAt(data: Forecast, d: District, index: number): Reading {
  if (index <= data.now_index) {
    return { pm: d.observed[index] ?? null, forecast: false, p10: null, p90: null };
  }
  const i = index - data.now_index - 1;
  return { pm: d.p50[i] ?? null, forecast: true, p10: d.p10[i] ?? null, p90: d.p90[i] ?? null };
}

export function cityAt(data: Forecast, index: number): Num {
  return index <= data.now_index ? data.city.observed[index] : data.city.p50[index - data.now_index - 1];
}
