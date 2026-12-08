"""Выпуск прогноза: последний час с данными -> 48 часов вперёд по каждому району."""
import sqlite3

import numpy as np
import pandas as pd

from smog import dataset, db
from smog.config import HOUR, Settings, floor_hour, now_ts
from smog.districts import Districts
from smog.features import build
from smog.model import Bundle


def issue(conn: sqlite3.Connection, settings: Settings, districts: Districts, bundle: Bundle) -> int:
    """Строит прогноз и сохраняет его в таблицу forecasts. Возвращает час выпуска."""
    last_reading = conn.execute("SELECT MAX(ts) FROM readings").fetchone()[0]
    if last_reading is None:
        raise RuntimeError("Нет показаний датчиков — прогнозировать не от чего.")
    since = int(last_reading) - 4 * 86400
    data = dataset.load(conn, settings, districts, since=since)
    if data.last_obs_ts is None:
        raise RuntimeError("За последние дни нет данных хотя бы по половине районов.")

    issued_at = data.last_obs_ts
    if not settings.is_demo:
        # текущий час ещё не закончился — его среднее неполное
        issued_at = min(issued_at, floor_hour(now_ts()) - HOUR)
    row = int(np.searchsorted(data.grid.ts, issued_at))
    horizons = range(1, settings.horizon_hours + 1)
    frame = build(data.grid, data.obs, data.weather, data.cams, data.elevations, horizons,
                  issue_rows=np.array([row]), with_target=False)
    preds = bundle.predict(frame)
    result = pd.DataFrame({
        "issued_at": issued_at,
        "district": frame["district"].to_numpy(),
        "ts": frame["target_ts"].to_numpy(),
        "p10": preds[:, 0].round(1),
        "p50": preds[:, 1].round(1),
        "p90": preds[:, 2].round(1),
    })
    db.save_forecast(conn, result)
    db.set_meta(conn, "last_forecast", str(issued_at))
    db.set_meta(conn, "forecast_run_at", str(now_ts()))  # для сброса кэша ответа API
    return issued_at
