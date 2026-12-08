// Формы ответов API (см. backend/smog/payload.py)
import type { FeatureCollection } from "geojson";

export type Num = number | null;

export interface Category {
  key: string;
  label: string;
  advice: string;
  aqi: number | null;
}

export interface Window {
  start: number;
  end: number;
  pm25: number;
}

export interface Driver {
  kind: "inversion" | "calm" | "wind" | "lid" | "frost" | "snow" | "rain";
  effect: "good" | "bad";
  title: string;
  text: string;
}

export interface District {
  slug: string;
  name_ru: string;
  name_kk: string;
  stations: number;
  observed: Num[]; // прошлые 24 часа, последний — «сейчас»
  p10: Num[]; // 48 часов прогноза
  p50: Num[];
  p90: Num[];
  cams: Num[]; // вся шкала времени (72 часа)
  now: { pm25: Num; category: Category | null; estimated: boolean };
  advice: {
    trend: "worse" | "better" | "flat" | "unknown";
    ventilate: Window | null;
    walk: Window | null;
    peak: { ts: number; pm25: number };
    clears_at: number | null;
  };
  drivers: Driver[];
}

export interface MetricsRow {
  mae_model: Num;
  mae_persistence: Num;
  mae_cams: Num;
  mae_cams_corrected: Num;
  coverage_80: Num;
  category_hit: Num;
}

export interface Forecast {
  mode: "demo" | "live";
  issued_at: number;
  timeline: number[]; // начала часов, UTC, секунды
  now_index: number;
  districts: District[];
  city: { observed: Num[]; p50: Num[]; now: Category | null; pm25_now: Num; drivers: Driver[] };
  weather: Record<"temp2m" | "temp180m" | "wind" | "blh" | "precip" | "snow" | "cloud", Num[]>;
  metrics: {
    test_days: number;
    overall: MetricsRow;
    smog_hours: MetricsRow | null;
    by_horizon: (MetricsRow & { hours: string })[];
    info: { trained_at: number; data_from: number; data_to: number; rows: number } | null;
  } | null;
  sources: { name: string; url: string | null }[];
}

export interface Station {
  id: string;
  name: string;
  source: string;
  kind: string;
  lat: number;
  lon: number;
  district: string;
  pm25: number;
}

export interface Shapes {
  districts: FeatureCollection;
  city: FeatureCollection;
}
