"""Сборка ответа /api/forecast: всё, что нужно сайту, одним JSON."""
import json
import sqlite3
import warnings

import numpy as np

from smog import advice, aqi, dataset, db
from smog.config import HOUR, Settings
from smog.districts import Districts
from smog.features import WEATHER_VARS

PAST_HOURS = 24


def _num(value, digits: int = 1):
    if value is None:
        return None
    value = float(value)
    return None if not np.isfinite(value) else round(value, digits)


def _series(arr, digits: int = 1) -> list:
    return [_num(v, digits) for v in arr]


def _category(pm25) -> dict | None:
    cat = aqi.category(pm25)
    if cat is None:
        return None
    return {"key": cat.key, "label": cat.label, "advice": cat.advice, "aqi": aqi.aqi(pm25)}


def metrics_summary(settings: Settings) -> dict | None:
    path = settings.models_dir / "metrics.json"
    if not path.exists():
        return None
    metrics = json.loads(path.read_text(encoding="utf-8"))
    keep = ("mae_model", "mae_persistence", "mae_cams", "mae_cams_corrected", "coverage_80", "category_hit")
    return {
        "test_days": metrics.get("test_days"),
        "overall": {k: metrics["overall"].get(k) for k in keep},
        "smog_hours": {k: metrics["smog_hours"].get(k) for k in keep} if metrics.get("smog_hours") else None,
        "by_horizon": [{"hours": row["hours"], **{k: row.get(k) for k in keep}} for row in metrics["by_horizon"]],
        "info": metrics.get("info"),
    }


def build(conn: sqlite3.Connection, settings: Settings, districts: Districts) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # часы, где нет данных ни по одному району
        return _build(conn, settings, districts)


def _build(conn: sqlite3.Connection, settings: Settings, districts: Districts) -> dict:
    forecast = db.latest_forecast(conn)
    if forecast.empty:
        raise LookupError("Прогноза ещё нет: запустите `python -m smog demo` или `python -m smog forecast`.")
    issued_at = int(forecast["issued_at"].iloc[0])
    horizon = settings.horizon_hours
    start = issued_at - (PAST_HOURS - 1) * HOUR
    timeline = np.arange(start, issued_at + (horizon + 1) * HOUR, HOUR)
    future = timeline[PAST_HOURS:]

    data = dataset.load(conn, settings, districts, since=start - 2 * 86400)
    rows = np.searchsorted(data.grid.ts, timeline)
    valid = (rows < len(data.grid.ts)) & (data.grid.ts[np.minimum(rows, len(data.grid.ts) - 1)] == timeline)

    def on_timeline(matrix: np.ndarray, col: int) -> np.ndarray:
        out = np.full(len(timeline), np.nan)
        out[valid] = matrix[rows[valid], col]
        return out

    stations = db.stations(conn)
    recent = db.read_sql(conn, "SELECT DISTINCT station_id FROM readings WHERE ts >= ?", (issued_at - 3 * HOUR,))
    active = stations[stations["id"].isin(recent["station_id"])].groupby("district").size().to_dict()

    out_districts, city_obs, city_p50 = [], [], []
    for col, district in enumerate(districts.items):
        fc = forecast[forecast["district"] == district.slug].set_index("ts").reindex(future)
        p10, p50, p90 = (fc[c].to_numpy(dtype=float) for c in ("p10", "p50", "p90"))
        observed = on_timeline(data.obs, col)[:PAST_HOURS]
        now_pm = observed[-1] if np.isfinite(observed[-1]) else None
        weather = {name: on_timeline(data.weather[name], col) for name in WEATHER_VARS}
        next12 = slice(PAST_HOURS, PAST_HOURS + 12)
        out_districts.append({
            "slug": district.slug,
            "name_ru": district.name_ru,
            "name_kk": district.name_kk,
            "stations": int(active.get(district.slug, 0)),
            "observed": _series(observed),
            "p10": _series(p10), "p50": _series(p50), "p90": _series(p90),
            "cams": _series(on_timeline(data.cams, col)),
            "now": {"pm25": _num(now_pm), "category": _category(now_pm), "estimated": now_pm is None},
            "advice": advice.district_advice(now_pm, future, p50, p90),
            "drivers": advice.drivers(weather, next12),
        })
        city_obs.append(observed)
        city_p50.append(p50)

    weather_city = {
        name: _series(np.nanmean(np.stack([on_timeline(data.weather[name], c) for c in range(len(districts.items))]),
                                 axis=0))
        for name in ("temp2m", "temp180m", "wind", "blh", "precip", "snow", "cloud")
    }
    city_now = np.nanmedian(np.stack(city_obs), axis=0)
    city_fc = np.nanmedian(np.stack(city_p50), axis=0)
    city_weather_arrays = {k: np.array([np.nan if v is None else v for v in vals]) for k, vals in weather_city.items()}

    return {
        "mode": settings.mode,
        "issued_at": issued_at,
        "timeline": timeline.tolist(),
        "now_index": PAST_HOURS - 1,
        "districts": out_districts,
        "city": {
            "observed": _series(city_now),
            "p50": _series(city_fc),
            "now": _category(city_now[-1]),
            "pm25_now": _num(city_now[-1]),
            "drivers": advice.drivers(city_weather_arrays, slice(PAST_HOURS, PAST_HOURS + 12)),
        },
        "weather": weather_city,
        "metrics": metrics_summary(settings),
        "categories": [
            {"key": c.key, "label": c.label, "from": c.pm_low, "to": None if c.key == "hazardous" else c.pm_high}
            for c in aqi.CATEGORIES
        ],
        "sources": _sources(settings),
    }


def stations(conn: sqlite3.Connection, settings: Settings) -> list[dict]:
    """Последние почасовые значения станций (после поправок) — для точек на карте."""
    last = conn.execute("SELECT MAX(issued_at) FROM forecasts").fetchone()[0]
    if last is None:
        return []
    from smog import qc
    readings = db.readings(conn, since=int(last) - 2 * HOUR, until=int(last) + HOUR)
    hours = qc.station_hourly(readings, db.weather(conn, int(last) - 2 * HOUR), settings.humidity_correction)
    latest = hours.sort_values("ts").groupby("station_id").tail(1)
    meta = db.stations(conn).set_index("id")
    result = []
    for row in latest.itertuples():
        info = meta.loc[row.station_id]
        result.append({
            "id": row.station_id, "name": info["name"], "source": info["source"], "kind": info["kind"],
            "lat": float(info["lat"]), "lon": float(info["lon"]), "district": row.district,
            "ts": int(row.ts), "pm25": round(float(row.pm25), 1),
        })
    return result


def _sources(settings: Settings) -> list[dict]:
    if settings.is_demo:
        return [{"name": "Демо-режим: синтетические данные симулятора", "url": None}]
    return [
        {"name": "OpenAQ (сеть AirGradient и др.)", "url": "https://openaq.org"},
        {"name": "sensor.community", "url": "https://sensor.community"},
        {"name": "Погода: Open-Meteo", "url": "https://open-meteo.com"},
        {"name": "Модель CAMS (Copernicus) через Open-Meteo", "url": "https://atmosphere.copernicus.eu"},
    ]
