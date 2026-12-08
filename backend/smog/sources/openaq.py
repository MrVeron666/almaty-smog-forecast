"""OpenAQ v3: станции в радиусе 25 км от центра Алматы и их почасовые средние PM2.5.

Нужен бесплатный ключ (https://explore.openaq.org/register), заголовок X-API-Key.
Лимиты: 60 запросов в минуту и 2000 в час, поэтому запросы идут не чаще раза в секунду.
"""
import time
from datetime import datetime, timezone

import httpx
import pandas as pd

from smog.config import CITY_CENTER, SEARCH_RADIUS_M
from smog.sources import get_json

BASE = "https://api.openaq.org/v3"
PM25_PARAMETER_ID = 2
MIN_INTERVAL_S = 1.05


class OpenAQ:
    def __init__(self, client: httpx.Client, api_key: str):
        self.client = client
        self.headers = {"X-API-Key": api_key}
        self._last_call = 0.0

    def _get(self, path: str, params: dict) -> dict:
        wait = MIN_INTERVAL_S - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()
        return get_json(self.client, f"{BASE}{path}", params=params, headers=self.headers)

    def stations(self) -> pd.DataFrame:
        """Все стационарные локации с датчиком PM2.5 в радиусе от центра города."""
        rows, page = [], 1
        while True:
            payload = self._get("/locations", {
                "coordinates": f"{CITY_CENTER[0]},{CITY_CENTER[1]}",
                "radius": SEARCH_RADIUS_M,
                "parameters_id": PM25_PARAMETER_ID,
                "limit": 1000,
                "page": page,
            })
            results = payload.get("results") or []
            for location in results:
                coords = location.get("coordinates") or {}
                if location.get("isMobile") or coords.get("latitude") is None:
                    continue
                sensors = [s for s in location.get("sensors") or []
                           if (s.get("parameter") or {}).get("id") == PM25_PARAMETER_ID]
                if not sensors:
                    continue
                rows.append({
                    "id": f"openaq:{location['id']}",
                    "source": "openaq",
                    "name": location.get("name"),
                    "lat": float(coords["latitude"]),
                    "lon": float(coords["longitude"]),
                    "kind": "reference" if location.get("isMonitor") else "low_cost",
                    "sensor_id": str(sensors[0]["id"]),
                    "last_seen": _parse_utc((location.get("datetimeLast") or {}).get("utc")),
                })
            if len(results) < 1000:
                break
            page += 1
        return pd.DataFrame(rows)

    def hours(self, station_id: str, sensor_id: str, start: datetime, end: datetime) -> pd.DataFrame:
        """Почасовые средние одного датчика за период: строки station_id, ts, pm25."""
        rows, page = [], 1
        while True:
            payload = self._get(f"/sensors/{sensor_id}/hours", {
                "datetime_from": start.astimezone(timezone.utc).isoformat(),
                "datetime_to": end.astimezone(timezone.utc).isoformat(),
                "limit": 1000,
                "page": page,
            })
            results = payload.get("results") or []
            for item in results:
                value = item.get("value")
                started = _parse_utc(((item.get("period") or {}).get("datetimeFrom") or {}).get("utc"))
                if value is None or started is None:
                    continue
                rows.append({"station_id": station_id, "ts": started, "pm25": float(value)})
            if len(results) < 1000:
                break
            page += 1
        return pd.DataFrame(rows, columns=["station_id", "ts", "pm25"])


def _parse_utc(value: str | None) -> int | None:
    if not value:
        return None
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
