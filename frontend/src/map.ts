// Карта: ночной Алматы, над районами — дымка, густота и яркость которой показывают PM2.5.
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import {
  AttributionControl,
  Map as MapLibre,
  Marker,
  NavigationControl,
  setWorkerUrl,
  type ExpressionSpecification,
  type LngLatBoundsLike,
  type StyleSpecification,
} from "maplibre-gl";

import * as format from "./format";
import { level, NO_DATA, RAMP } from "./scale";
import * as store from "./store";
import type { Shapes, Station } from "./types";

// Без явного адреса воркер не найдётся после сборки Vite
setWorkerUrl(workerUrl);

const NIGHT = "#0b1423";
const BASEMAP = "https://basemaps.cartocdn.com/gl/dark-matter-nolabels-gl-style/style.json";
const TERRAIN_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
const CITY_BOUNDS: LngLatBoundsLike = [[76.75, 43.175], [77.09, 43.395]];

// Если подложка недоступна (нет интернета, блокировка) — карта всё равно работает на ровном фоне
const FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": NIGHT } }],
};

const levelColor: ExpressionSpecification = [
  "match", ["coalesce", ["feature-state", "level"], -1],
  0, RAMP[0], 1, RAMP[1], 2, RAMP[2], 3, RAMP[3], 4, RAMP[4], 5, RAMP[5],
  NO_DATA,
];

export async function createMap(container: HTMLElement, shapes: Shapes, stations: Station[]): Promise<MapLibre> {
  const style = await loadBasemap();
  const map = new MapLibre({
    container,
    style,
    bounds: CITY_BOUNDS,
    fitBoundsOptions: { padding: padding() },
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
    maxZoom: 15,
    minZoom: 9,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new AttributionControl({ compact: true }), "bottom-right");
  map.addControl(new NavigationControl({ showCompass: false }), "bottom-right");

  // Тайлы рельефа необязательны: без них просто не будет теней гор
  map.on("error", (event) => {
    const sourceId = (event as unknown as { sourceId?: string }).sourceId;
    if (sourceId !== "terrain") console.warn(event.error);
  });

  await new Promise<void>((resolve) => map.once("load", () => resolve()));
  addLayers(map, shapes, stations);
  addLabels(map, shapes);
  bindInteractions(map);

  const update = () => paint(map, stations);
  store.subscribe((state, previous) => {
    if (state.hour !== previous.hour || state.selected !== previous.selected) update();
  });
  update();
  const markNarrow = () => container.classList.toggle("is-narrow", container.clientWidth < 640);
  markNarrow();
  window.addEventListener("resize", () => {
    markNarrow();
    map.fitBounds(CITY_BOUNDS, { padding: padding(), animate: false });
  });
  return map;
}

function padding() {
  // на широком экране слева текст и список районов, справа — панель района
  const wide = window.innerWidth >= 1100;
  return wide ? { top: 40, bottom: 40, left: 440, right: 40 } : { top: 20, bottom: 20, left: 20, right: 20 };
}

async function loadBasemap(): Promise<StyleSpecification> {
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 5000);
    const response = await fetch(BASEMAP, { signal: controller.signal });
    window.clearTimeout(timer);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return tint((await response.json()) as StyleSpecification);
  } catch (error) {
    console.info("Подложка карты недоступна, показываю районы на ровном фоне", error);
    return FALLBACK_STYLE;
  }
}

/** Перекрашивает стандартную тёмную подложку в ночной индиго проекта. */
function tint(style: StyleSpecification): StyleSpecification {
  for (const layer of style.layers) {
    const id = layer.id.toLowerCase();
    const paint = (layer as { paint?: Record<string, unknown> }).paint ?? {};
    if (layer.type === "background") paint["background-color"] = NIGHT;
    else if (layer.type === "fill" && id.includes("water")) paint["fill-color"] = "#071021";
    else if (layer.type === "fill" && id.includes("building")) paint["fill-color"] = "#131e31";
    else if (layer.type === "fill") paint["fill-color"] = "#0e1829";
    else if (layer.type === "line" && /road|highway|bridge|tunnel|rail/.test(id)) paint["line-color"] = "#1f2c44";
    else if (layer.type === "line" && id.includes("water")) paint["line-color"] = "#0a1630";
    (layer as { paint?: Record<string, unknown> }).paint = paint;
  }
  return style;
}

function firstForeignLayer(map: MapLibre): string | undefined {
  // наши слои кладём поверх подложки, но под её подписями, если они есть
  return map.getStyle().layers.find((layer) => layer.type === "symbol")?.id;
}

function addLayers(map: MapLibre, shapes: Shapes, stations: Station[]): void {
  const before = firstForeignLayer(map);

  map.addSource("terrain", {
    type: "raster-dem",
    tiles: [TERRAIN_TILES],
    tileSize: 256,
    encoding: "terrarium",
    maxzoom: 12,
    attribution: "Рельеф: Mapzen Terrain Tiles, AWS Open Data",
  });
  map.addLayer({
    id: "hillshade",
    type: "hillshade",
    source: "terrain",
    paint: {
      "hillshade-shadow-color": "#04080f",
      "hillshade-highlight-color": "#33476a",
      "hillshade-accent-color": "#0b1423",
      "hillshade-exaggeration": 0.55,
    },
  }, before);

  map.addSource("districts", {
    type: "geojson",
    data: shapes.districts,
    promoteId: "slug",
    attribution: "Границы районов © участники OpenStreetMap",
  });
  map.addSource("city", { type: "geojson", data: shapes.city });
  map.addSource("stations", {
    type: "geojson",
    data: {
      type: "FeatureCollection",
      features: stations.map((s) => ({
        type: "Feature",
        properties: { level: level(s.pm25) ?? -1, pm25: s.pm25, name: s.name },
        geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      })),
    },
  });

  map.addLayer({
    id: "district-haze",
    type: "fill",
    source: "districts",
    paint: {
      "fill-color": levelColor,
      // гуще дымка — грязнее воздух: прозрачность растёт вместе с концентрацией
      "fill-opacity": [
        "interpolate", ["linear"], ["coalesce", ["feature-state", "pm"], 0],
        0, 0.3, 35, 0.48, 125, 0.68, 250, 0.84,
      ],
    },
  }, before);
  map.addLayer({
    id: "district-hover",
    type: "fill",
    source: "districts",
    paint: {
      "fill-color": "#ebf1f7",
      "fill-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.08, 0],
    },
  }, before);
  // 2 px «ночи» между районами — соседние заливки читаются раздельно без обводки
  map.addLayer({
    id: "district-gap",
    type: "line",
    source: "districts",
    paint: { "line-color": NIGHT, "line-width": 2 },
  }, before);
  map.addLayer({
    id: "city-outline",
    type: "line",
    source: "city",
    paint: { "line-color": "#99a9be", "line-opacity": 0.35, "line-width": 1 },
  }, before);
  map.addLayer({
    id: "district-selected",
    type: "line",
    source: "districts",
    paint: {
      "line-color": "#ebf1f7",
      "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 2.5, 0],
    },
  }, before);
  map.addLayer({
    id: "stations",
    type: "circle",
    source: "stations",
    minzoom: 10.5,
    paint: {
      "circle-radius": 4,
      "circle-color": [
        "match", ["get", "level"],
        0, RAMP[0], 1, RAMP[1], 2, RAMP[2], 3, RAMP[3], 4, RAMP[4], 5, RAMP[5], NO_DATA,
      ],
      "circle-stroke-color": NIGHT,
      "circle-stroke-width": 2,
      "circle-opacity": 1,
      "circle-stroke-opacity": 1,
    },
  }, before);
}

const labels = new globalThis.Map<string, HTMLButtonElement>();

function addLabels(map: MapLibre, shapes: Shapes): void {
  for (const feature of shapes.districts.features) {
    const props = feature.properties as { slug: string; name_ru: string; point: [number, number] };
    const button = document.createElement("button");
    button.type = "button";
    button.className = "map-label";
    button.dataset.slug = props.slug;
    const name = document.createElement("span");
    name.className = "map-label__name";
    name.textContent = props.name_ru;
    const value = document.createElement("span");
    value.className = "map-label__value";
    button.append(name, value);
    button.addEventListener("click", () => store.set({ selected: props.slug }));
    new Marker({ element: button, anchor: "center" }).setLngLat(props.point).addTo(map);
    labels.set(props.slug, button);
  }
}

function bindInteractions(map: MapLibre): void {
  let hovered: string | null = null;
  const setHover = (slug: string | null) => {
    if (hovered) map.setFeatureState({ source: "districts", id: hovered }, { hover: false });
    hovered = slug;
    if (slug) map.setFeatureState({ source: "districts", id: slug }, { hover: true });
    map.getCanvas().style.cursor = slug ? "pointer" : "";
  };
  map.on("mousemove", "district-haze", (event) => {
    const slug = event.features?.[0]?.properties?.slug as string | undefined;
    if (slug && slug !== hovered) setHover(slug);
  });
  map.on("mouseleave", "district-haze", () => setHover(null));
  map.on("click", "district-haze", (event) => {
    const slug = event.features?.[0]?.properties?.slug as string | undefined;
    if (slug) store.set({ selected: slug });
  });
}

function paint(map: MapLibre, stations: Station[]): void {
  const { data, hour, selected } = store.get();
  for (const d of data.districts) {
    const reading = store.readingAt(data, d, hour);
    map.setFeatureState(
      { source: "districts", id: d.slug },
      { pm: reading.pm ?? 0, level: level(reading.pm) ?? -1, selected: d.slug === selected },
    );
    const label = labels.get(d.slug);
    if (label) {
      const value = label.querySelector<HTMLElement>(".map-label__value");
      if (value) value.textContent = format.pm(reading.pm);
      label.classList.toggle("is-selected", d.slug === selected);
      label.setAttribute("aria-pressed", String(d.slug === selected));
      label.setAttribute(
        "aria-label",
        `${d.name_ru} район: ${format.pm(reading.pm)} мкг/м³${reading.forecast ? ", прогноз" : ""}`,
      );
    }
  }
  // точки датчиков показывают последние измерения — в прогнозные часы они не к месту
  const showStations = hour === data.now_index && stations.length > 0;
  map.setPaintProperty("stations", "circle-opacity", showStations ? 1 : 0);
  map.setPaintProperty("stations", "circle-stroke-opacity", showStations ? 1 : 0);
}
