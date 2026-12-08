"""Сборка данных из базы в матрицы «время × район» для обучения и прогноза."""
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

from smog import db, qc
from smog.config import HOUR, Settings
from smog.districts import Districts
from smog.features import WEATHER_VARS, Grid


@dataclass
class Data:
    grid: Grid
    obs: np.ndarray                    # медиана станций района, NaN — нет данных
    n_stations: np.ndarray             # сколько станций дали данные в этот час
    weather: dict[str, np.ndarray]
    cams: np.ndarray
    elevations: dict[str, float]
    last_obs_ts: int | None            # последний час, когда были данные хотя бы по половине районов


def load(conn: sqlite3.Connection, settings: Settings, districts: Districts, since: int = 0,
         until: int | None = None) -> Data:
    weather_df = db.weather(conn, since)
    cams_df = db.cams(conn, since)
    readings = db.readings(conn, since, until)
    station_hours = qc.station_hourly(readings, weather_df, settings.humidity_correction)
    district_hours = qc.district_hourly(station_hours)

    stamps = [frame["ts"] for frame in (weather_df, cams_df, district_hours) if not frame.empty]
    if not stamps:
        raise RuntimeError("В базе нет данных. Запустите `python -m smog demo` или сбор реальных данных.")
    all_ts = pd.concat(stamps)
    start, end = int(all_ts.min()), int(all_ts.max())
    grid = Grid(districts.slugs, start - start % HOUR, end - end % HOUR)

    obs = grid.matrix(district_hours, "pm25")
    n_stations = np.nan_to_num(grid.matrix(district_hours, "n_stations")).astype(int)
    weather = {name: grid.matrix(weather_df, name) for name in WEATHER_VARS}
    cams = grid.matrix(cams_df, "pm25")

    coverage = np.isfinite(obs).sum(axis=1)
    enough = np.flatnonzero(coverage >= max(1, len(districts.slugs) // 2))
    last_obs_ts = int(grid.ts[enough[-1]]) if len(enough) else None

    elevations = {}
    raw = db.get_meta(conn, "elevations")
    if raw:
        import json
        elevations = json.loads(raw)
    return Data(grid, obs, n_stations, weather, cams, elevations, last_obs_ts)
