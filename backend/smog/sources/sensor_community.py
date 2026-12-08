"""sensor.community (бывший Luftdaten): гражданские датчики, без ключа.

Живые данные — измерения за последние 5 минут в радиусе от центра. Сборщик
запускается каждые 10 минут, а почасовое среднее считается при агрегации.
Влажность берётся с датчика BME280/DHT22 в той же точке, если он есть:
оптические датчики пыли завышают показания во влажном воздухе.
"""
from datetime import date, datetime, timezone
from io import StringIO

import httpx
import pandas as pd

from smog.config import CITY_CENTER, SEARCH_RADIUS_M
from smog.sources import get_json, to_unix

LIVE_URL = "https://data.sensor.community/airrohr/v1/filter/area={lat},{lon},{km}"
ARCHIVE_URL = "https://archive.sensor.community/{day}/{day}_{type}_sensor_{sensor}.csv"
DUST_SENSORS = {"SDS011", "PMS1003", "PMS3003", "PMS5003", "PMS6003", "PMS7003", "SPS30", "HPM", "NextPM"}


def fetch_live(client: httpx.Client) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Возвращает (станции, показания) за последние минуты."""
    url = LIVE_URL.format(lat=CITY_CENTER[0], lon=CITY_CENTER[1], km=SEARCH_RADIUS_M // 1000)
    payload = get_json(client, url)

    humidity_by_location: dict[int, float] = {}
    for item in payload:
        for value in item.get("sensordatavalues", []):
            if value.get("value_type") == "humidity":
                try:
                    humidity_by_location[item["location"]["id"]] = float(value["value"])
                except (TypeError, ValueError, KeyError):
                    pass

    stations, readings = {}, []
    for item in payload:
        location = item.get("location") or {}
        sensor = item.get("sensor") or {}
        sensor_type = (sensor.get("sensor_type") or {}).get("name", "")
        if sensor_type not in DUST_SENSORS or str(location.get("indoor", "0")) == "1":
            continue
        pm25 = next((v.get("value") for v in item.get("sensordatavalues", []) if v.get("value_type") == "P2"), None)
        try:
            pm25 = float(pm25)
            lat, lon = float(location["latitude"]), float(location["longitude"])
        except (TypeError, ValueError, KeyError):
            continue
        station_id = f"sc:{sensor['id']}"
        stations[station_id] = {
            "id": station_id, "source": "sensor.community", "name": f"{sensor_type} #{sensor['id']}",
            "lat": lat, "lon": lon, "kind": "low_cost", "sensor_id": f"{sensor_type.lower()}:{sensor['id']}",
        }
        stamp = datetime.strptime(item["timestamp"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        readings.append({
            "station_id": station_id,
            "ts": int(stamp.timestamp()),
            "pm25": pm25,
            "rh": humidity_by_location.get(location.get("id")),
        })
    return pd.DataFrame(list(stations.values())), pd.DataFrame(readings)


def fetch_archive_day(client: httpx.Client, station_id: str, sensor_id: str, day: date) -> pd.DataFrame:
    """Архив за сутки (выкладывается раз в день). Если файла нет — пустая таблица.

    Формат файлов архива менялся, поэтому колонки ищутся по имени, а разделитель
    определяется автоматически.
    """
    sensor_type, number = sensor_id.split(":", 1)
    url = ARCHIVE_URL.format(day=day.isoformat(), type=sensor_type, sensor=number)
    response = client.get(url)
    if response.status_code == 404:
        return pd.DataFrame(columns=["station_id", "ts", "pm25"])
    response.raise_for_status()
    raw = pd.read_csv(StringIO(response.text), sep=None, engine="python")
    if "P2" not in raw or "timestamp" not in raw:
        return pd.DataFrame(columns=["station_id", "ts", "pm25"])
    frame = pd.DataFrame({"ts": to_unix(raw["timestamp"]).to_numpy(),
                          "pm25": pd.to_numeric(raw["P2"], errors="coerce").to_numpy()}).dropna()
    frame["ts"] = frame["ts"].astype("int64")
    frame["station_id"] = station_id
    return frame[["station_id", "ts", "pm25"]]
