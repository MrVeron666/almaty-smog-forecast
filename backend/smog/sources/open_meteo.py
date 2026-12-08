"""Open-Meteo: прогноз погоды, архив прогнозов и модель загрязнения CAMS.

Ключ не нужен (некоммерческое использование). Все районы запрашиваются
одним вызовом: координаты передаются списком через запятую.
Время в ответах — UTC (параметр timezone по умолчанию GMT).
"""
from datetime import date, timedelta

import httpx
import pandas as pd

from smog.districts import District
from smog.sources import get_json, to_unix

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# Имя переменной Open-Meteo -> колонка в нашей базе
WEATHER_VARIABLES = {
    "temperature_2m": "temp2m",
    "temperature_180m": "temp180m",  # разница с temp2m показывает инверсию
    "relative_humidity_2m": "rh",
    "wind_speed_10m": "wind",
    "wind_direction_10m": "wind_dir",
    "precipitation": "precip",
    "snowfall": "snow",
    "cloud_cover": "cloud",
    "boundary_layer_height": "blh",  # высота слоя перемешивания
}


def _coords(districts: list[District]) -> dict:
    return {
        "latitude": ",".join(f"{d.lat:.4f}" for d in districts),
        "longitude": ",".join(f"{d.lon:.4f}" for d in districts),
    }


def _parse(payload, districts: list[District], rename: dict[str, str]) -> tuple[pd.DataFrame, dict[str, float]]:
    items = payload if isinstance(payload, list) else [payload]
    frames, elevations = [], {}
    for district, item in zip(districts, items, strict=True):
        hourly = item["hourly"]
        n = len(hourly["time"])
        # переменной может не быть у выбранной моделью сетки — тогда колонка из NaN
        frame = pd.DataFrame({new: hourly.get(old) or [None] * n for old, new in rename.items()},
                             index=range(n)).astype("float64")
        frame["ts"] = to_unix(hourly["time"]).astype("int64").to_numpy()
        frame["district"] = district.slug
        frames.append(frame)
        if item.get("elevation") is not None:
            elevations[district.slug] = float(item["elevation"])
    return pd.concat(frames, ignore_index=True), elevations


def fetch_weather(client: httpx.Client, districts: list[District], past_days: int = 2,
                  forecast_days: int = 3) -> tuple[pd.DataFrame, dict[str, float]]:
    params = {
        **_coords(districts),
        "hourly": ",".join(WEATHER_VARIABLES),
        "wind_speed_unit": "ms",
        "past_days": past_days,
        "forecast_days": forecast_days,
    }
    return _parse(get_json(client, FORECAST_URL, params=params), districts, WEATHER_VARIABLES)


def fetch_weather_history(client: httpx.Client, districts: list[District], start: date,
                          end: date, chunk_days: int = 60) -> pd.DataFrame:
    """Архив прогнозов (Historical Forecast API): то, что модель погоды знала в прошлом."""
    frames = []
    for chunk_start, chunk_end in _chunks(start, end, chunk_days):
        params = {
            **_coords(districts),
            "hourly": ",".join(WEATHER_VARIABLES),
            "wind_speed_unit": "ms",
            "start_date": chunk_start.isoformat(),
            "end_date": chunk_end.isoformat(),
        }
        frame, _ = _parse(get_json(client, HISTORICAL_FORECAST_URL, params=params), districts, WEATHER_VARIABLES)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def fetch_cams(client: httpx.Client, districts: list[District], past_days: int = 2,
               forecast_days: int = 3) -> pd.DataFrame:
    params = {
        **_coords(districts),
        "hourly": "pm2_5",
        "domains": "cams_global",
        "past_days": past_days,
        "forecast_days": forecast_days,
    }
    frame, _ = _parse(get_json(client, AIR_QUALITY_URL, params=params), districts, {"pm2_5": "pm25"})
    return frame


def fetch_cams_history(client: httpx.Client, districts: list[District], start: date, end: date,
                       chunk_days: int = 60) -> pd.DataFrame:
    """История CAMS (глобальный домен доступен с августа 2022 года)."""
    start = max(start, date(2022, 8, 1))
    frames = []
    for chunk_start, chunk_end in _chunks(start, end, chunk_days):
        params = {
            **_coords(districts),
            "hourly": "pm2_5",
            "domains": "cams_global",
            "start_date": chunk_start.isoformat(),
            "end_date": chunk_end.isoformat(),
        }
        frame, _ = _parse(get_json(client, AIR_QUALITY_URL, params=params), districts, {"pm2_5": "pm25"})
        frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _chunks(start: date, end: date, days: int):
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=days - 1), end)
        yield current, chunk_end
        current = chunk_end + timedelta(days=1)
