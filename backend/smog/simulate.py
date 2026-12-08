"""Демо-режим: правдоподобные синтетические данные, чтобы всё работало без ключей и сети.

Это НЕ реальные измерения. Симулятор воспроизводит известные причины смога
в Алматы, чтобы на демо-данных модель училась тем же закономерностям:

* антициклон (индекс A от 0 до 1): штиль, ясно, сильная инверсия ночью;
* котловина: холодный воздух и дым стекают в нижние северные районы;
* печное отопление частного сектора (Алатауский, Наурызбайский,
  Турксибский районы) — вечерний и ночной пик, сильнее в мороз;
* пробки утром и вечером в будни, плотнее всего в центре;
* ветер, снег и дождь очищают воздух; днём слой перемешивания выше.

Концентрация в районе — простая «ящичная» модель:
    C(t) = C(t−1)·e^(−k) + S·E(t)/H(t) + обмен с соседними районами,
где E — выбросы, H — высота слоя перемешивания, k — скорость очищения.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from shapely.geometry import Point, shape

from smog.config import HOUR
from smog.districts import Districts

# Высота над уровнем моря (м, приблизительно) и доли источников выбросов
PROFILE = {
    #            высота, отопление частного сектора, транспорт
    "turksib":   (680, 1.50, 0.90),
    "zhetysu":   (700, 1.30, 1.00),
    "alatau":    (730, 1.60, 0.90),
    "almaly":    (790, 0.60, 1.40),
    "auezov":    (830, 0.90, 1.10),
    "medeu":     (870, 0.50, 1.00),
    "bostandyk": (890, 0.60, 1.10),
    "nauryzbay": (950, 1.40, 0.70),
}

# Климатическая норма температуры в Алматы по месяцам, °C
MONTHLY_TEMP = np.array([-4.7, -3.0, 3.9, 11.5, 16.6, 21.4, 23.8, 23.0, 17.6, 9.8, 2.6, -2.6])

FORECAST_HOURS = 120  # на сколько часов вперёд «известны» прогноз погоды и CAMS


@dataclass
class DemoData:
    stations: pd.DataFrame
    readings: pd.DataFrame
    weather: pd.DataFrame
    cams: pd.DataFrame
    elevations: dict[str, float]
    truth: pd.DataFrame  # «истинная» концентрация по районам, для проверки


def _ar1(rng, n, rho, sigma, size=None):
    shape_ = (n,) if size is None else (n, size)
    out = np.zeros(shape_)
    noise = rng.normal(0.0, sigma * np.sqrt(1 - rho**2), shape_)
    out[0] = rng.normal(0.0, sigma, shape_[1:] if size else None)
    for i in range(1, n):
        out[i] = rho * out[i - 1] + noise[i]
    return out


def _season_temp(day_of_year: np.ndarray) -> np.ndarray:
    month_pos = (day_of_year - 15.0) / 30.44
    lo = np.floor(month_pos).astype(int) % 12
    frac = month_pos - np.floor(month_pos)
    return MONTHLY_TEMP[lo] * (1 - frac) + MONTHLY_TEMP[(lo + 1) % 12] * frac


def _random_points(rng, geom, n):
    minx, miny, maxx, maxy = geom.bounds
    points = []
    while len(points) < n:
        p = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
        if geom.contains(p) and p.y > 43.18:  # станции ставят в жилой части, не в горах
            points.append(p)
    return points


def simulate(districts: Districts, end_ts: int, days: int = 400, seed: int = 7) -> DemoData:
    rng = np.random.default_rng(seed)
    slugs = districts.slugs
    D = len(slugs)
    n_past = days * 24
    T = n_past + FORECAST_HOURS
    ts = end_ts - (n_past - 1) * HOUR + np.arange(T) * HOUR  # последний «прошлый» час = end_ts
    times = pd.to_datetime(ts, unit="s", utc=True)
    local_hour = ((times.hour + 5) % 24).to_numpy()
    weekday = (times + pd.Timedelta(hours=5)).dayofweek.to_numpy()
    doy = times.dayofyear.to_numpy().astype(float)

    elev = np.array([PROFILE[s][0] for s in slugs], dtype=float)
    heat_share = np.array([PROFILE[s][1] for s in slugs])
    traffic_share = np.array([PROFILE[s][2] for s in slugs])

    # --- синоптика: антициклон, температура, осадки (общие для города) ---
    winter = np.clip((10.0 - _season_temp(doy)) / 15.0, 0, 1)  # 0 летом, ~1 зимой
    z = _ar1(rng, T, rho=0.985, sigma=1.0)
    # Демо-сценарий для наглядности: последние двое суток копится смог под антициклоном,
    # через ~30 часов приходит фронт со снегом и ветром и очищает город.
    z[n_past - 60: n_past + 30] += np.linspace(0.5, 2.0, 90)
    z[n_past + 30: n_past + 54] -= 3.5
    anticyclone = 1 / (1 + np.exp(-(1.5 * z + 0.9 * winter - 0.4)))
    night = ((local_hour >= 19) | (local_hour <= 7)).astype(float)
    sun = np.clip(np.sin((local_hour - 7.5) / 10.0 * np.pi), 0, None)

    temp_anomaly = _ar1(rng, T, rho=0.99, sigma=3.5)
    diurnal = (4.0 + 3.0 * anticyclone) * np.cos((local_hour - 15) / 24 * 2 * np.pi)
    temp_city = _season_temp(doy) + temp_anomaly + diurnal - 2.0 * anticyclone * night * winter

    # осадки: марковская цепь, чаще при слабом антициклоне
    wet = np.zeros(T, dtype=bool)
    for i in range(1, T):
        p_start = 0.025 * (1 - anticyclone[i]) ** 2
        wet[i] = rng.random() < (0.85 if wet[i - 1] else p_start)
    wet[n_past + 32: n_past + 44] = True  # снегопад демо-сценария
    precip = np.where(wet, rng.exponential(0.7, T), 0.0)

    # --- погода по районам ---
    lapse = -0.0065 * (elev - 800)  # чем выше район, тем холоднее
    pool = 0.004 * (850 - elev)  # холодный воздух стекает вниз: ночью инверсия сильнее
    temp2m = temp_city[:, None] + lapse[None, :] - (pool[None, :] * anticyclone[:, None] * night[:, None])
    temp2m += rng.normal(0, 0.4, (T, D))
    inversion = (-1.2 + (2.8 + pool[None, :]) * (anticyclone * night)[:, None] - 0.6 * sun[:, None]
                 + rng.normal(0, 0.4, (T, D)))
    temp180m = temp2m + inversion

    wind_noise = np.exp(_ar1(rng, T, rho=0.9, sigma=0.3))
    front = (precip > 0) | (anticyclone < 0.15)
    wind_city = np.maximum(0.2, (2.8 - 2.2 * anticyclone) * wind_noise * np.where(front, 1.8, 1.0))
    wind = np.clip(wind_city[:, None] * rng.lognormal(0, 0.12, (T, D)), 0.1, 15)
    wind_dir = np.where(night > 0, 185.0, 10.0)[:, None] + rng.normal(0, 30, (T, D))  # горно-долинная циркуляция
    wind_dir = np.where(front[:, None], 300.0 + rng.normal(0, 20, (T, D)), wind_dir) % 360

    cloud = np.clip(100 * (1 - anticyclone) ** 0.7 + 25 * wet + rng.normal(0, 10, T), 0, 100)
    rh_city = 62 + 18 * winter - 18 * sun + 20 * wet + 8 * anticyclone * night * winter + rng.normal(0, 4, T)
    rh = np.clip(rh_city[:, None] + rng.normal(0, 2, (T, D)), 20, 100)
    blh_city = (60 + 140 * (1 - anticyclone)) + sun * (150 + 900 * (1 - anticyclone)) * (1 - 0.5 * winter)
    blh = np.clip(blh_city[:, None] * (1 + 0.0006 * (elev[None, :] - 800)) * rng.lognormal(0, 0.1, (T, D)), 40, 3000)
    snow = np.where(temp2m < 0.5, precip[:, None] * 0.7, 0.0)
    precip_d = np.repeat(precip[:, None], D, axis=1)

    # --- выбросы и концентрация ---
    heat_profile = np.select(
        [(local_hour >= 18) & (local_hour <= 23), (local_hour >= 6) & (local_hour <= 9), local_hour <= 5],
        [1.0, 0.75, 0.6], 0.35)
    is_weekend = weekday >= 5
    rush = np.select([(local_hour >= 8) & (local_hour <= 10), (local_hour >= 17) & (local_hour <= 20),
                      (local_hour >= 11) & (local_hour <= 16)], [1.0, 1.0, 0.6], 0.15)
    rush = rush * np.where(is_weekend, 0.7, 1.0)
    heating_need = np.clip((16.0 - temp2m) / 20.0, 0, None) ** 1.3
    emission_noise = np.exp(_ar1(rng, T, rho=0.95, sigma=0.15, size=D))
    emissions = (heat_share[None, :] * heating_need * heat_profile[:, None] * 2.2
                 + traffic_share[None, :] * rush[:, None] * 0.45 + 0.12) * emission_noise

    k = 0.025 + 0.08 * wind + 0.35 * np.minimum(precip_d, 2.0) + 0.12 * blh / 1000.0
    scale, background = 520.0, 7.0
    conc = np.zeros((T, D))
    conc[0] = 20.0
    for i in range(1, T):
        prev = conc[i - 1]
        decay = np.exp(-k[i])
        exchange = (0.04 + 0.03 * wind[i]) * (prev.mean() - prev)
        conc[i] = prev * decay + scale * emissions[i] / blh[i] + exchange + background * (1 - decay)
    conc = np.clip(conc, 1.0, None)

    # --- модель CAMS: сетка ~45 км, видит только сглаженный город и недооценивает пики ---
    city = pd.Series(conc.mean(axis=1))
    cams_city = 0.5 * city.rolling(9, center=True, min_periods=1).mean().to_numpy() + 6.0
    cams_city = np.clip(cams_city * np.exp(_ar1(rng, T, rho=0.97, sigma=0.15)), 1, None)
    cams = cams_city[:, None] * (1 + rng.normal(0, 0.03, D))[None, :]

    # --- прогноз погоды и CAMS на будущее: правда + ошибка, растущая с заблаговременностью ---
    lead = np.clip(np.arange(T) - (n_past - 1), 0, None).astype(float)[:, None]
    future = lead > 0
    temp2m_f = temp2m + future * rng.normal(0, 1, (T, D)) * (0.5 + 0.04 * lead)
    temp180m_f = temp180m + future * rng.normal(0, 1, (T, D)) * (0.6 + 0.05 * lead)
    wind_f = wind * np.exp(future * rng.normal(0, 1, (T, D)) * (0.1 + 0.006 * lead))
    blh_f = np.clip(blh * np.exp(future * rng.normal(0, 1, (T, D)) * (0.1 + 0.006 * lead)), 40, 3000)
    cams_f = cams * np.exp(future * rng.normal(0, 1, (T, D)) * (0.05 + 0.004 * lead))

    def long_frame(values: dict[str, np.ndarray]) -> pd.DataFrame:
        frame = pd.DataFrame({name: arr.reshape(-1) for name, arr in values.items()})
        frame.insert(0, "ts", np.repeat(ts, D))
        frame.insert(0, "district", np.tile(slugs, T))
        return frame

    weather = long_frame({
        "temp2m": temp2m_f, "temp180m": temp180m_f, "rh": rh, "wind": wind_f, "wind_dir": wind_dir,
        "precip": precip_d, "snow": snow, "cloud": np.repeat(cloud[:, None], D, axis=1), "blh": blh_f,
    }).round(2)
    cams_df = long_frame({"pm25": cams_f}).round(2)
    truth = long_frame({"pm25": conc}).iloc[: n_past * D].round(2)

    stations, readings = _stations_and_readings(rng, districts, slugs, ts[:n_past], conc[:n_past], rh[:n_past])
    return DemoData(stations, readings, weather, cams_df, dict(zip(slugs, elev.tolist())), truth)


def _stations_and_readings(rng, districts: Districts, slugs, ts, conc, rh):
    """Датчики: у каждого своя систематическая ошибка, шум, пропуски, «разбухание» во влажности."""
    geoms = {f["properties"]["slug"]: shape(f["geometry"]) for f in districts.geojson["features"]}
    station_rows, frames = [], []
    for d, slug in enumerate(slugs):
        n = int(rng.integers(3, 8))
        for j, point in enumerate(_random_points(rng, geoms[slug], n)):
            reference = slug in {"almaly", "bostandyk"} and j == 0
            station_id = f"sim:{slug}-{j + 1}"
            station_rows.append({
                "id": station_id, "source": "sim", "name": f"Демо-датчик {districts.by_slug[slug].name_ru} {j + 1}",
                "lat": round(point.y, 5), "lon": round(point.x, 5), "district": slug,
                "kind": "reference" if reference else "low_cost", "sensor_id": station_id, "updated_at": int(ts[-1]),
            })
            local = conc[:, d] * np.exp(_ar1(rng, len(ts), rho=0.97, sigma=0.12))  # микрорайонные отличия
            if reference:
                values = local * rng.lognormal(0, 0.03, len(ts))
            else:
                kappa = rng.uniform(0.25, 0.55)  # каждый датчик «разбухает» по-своему
                growth = 1 + (kappa / 1.65) / (100 / np.clip(rh[:, d], 1, 90) - 1)
                values = local * rng.lognormal(0, 0.18) * growth * rng.lognormal(0, 0.1, len(ts))
                broken = rng.random(len(ts)) < 0.004  # редкие сбои — их должен отсечь контроль качества
                values = np.where(broken, values * rng.uniform(5, 9, len(ts)) + 80, values)
            keep = rng.random(len(ts)) > 0.04  # 4 % пропусков
            if rng.random() < 0.3:  # у части датчиков бывают отключения на сутки-двое
                start = int(rng.integers(0, len(ts) - 48))
                keep[start:start + int(rng.integers(12, 48))] = False
            frames.append(pd.DataFrame({"station_id": station_id, "ts": ts[keep], "pm25": values[keep].round(1)}))
    return pd.DataFrame(station_rows), pd.concat(frames, ignore_index=True)
