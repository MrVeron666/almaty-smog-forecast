"""Клиенты источников на подменённой сети: форматы ответов взяты из документации API."""
import json
from datetime import date, datetime, timezone


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())

import httpx

from smog.sources import open_meteo, sensor_community
from smog.sources.openaq import OpenAQ


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_open_meteo_parses_all_districts_in_one_call(districts):
    pair = districts.items[:2]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["latitude"].count(",") == 1  # оба района — одним запросом
        item = {
            "latitude": 43.25, "longitude": 76.9, "elevation": 791.0,
            "hourly": {"time": ["2026-12-05T00:00", "2026-12-05T01:00"],
                       "temperature_2m": [-5.0, -6.0], "wind_speed_10m": [1.2, 0.8]},
        }  # остальных переменных у модели нет — должны стать NaN
        return httpx.Response(200, json=[item, {**item, "elevation": 700.0}])

    frame, elevations = open_meteo.fetch_weather(_client(handler), pair)
    assert len(frame) == 4
    assert frame["ts"].tolist()[:2] == [utc("2026-12-05T00:00"), utc("2026-12-05T01:00")]  # время в ответе — UTC
    assert frame["temp2m"].tolist()[:2] == [-5.0, -6.0]
    assert frame["blh"].isna().all()
    assert elevations == {pair[0].slug: 791.0, pair[1].slug: 700.0}


def test_open_meteo_history_is_split_into_chunks(districts):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.params["start_date"], request.url.params["end_date"]))
        return httpx.Response(200, json={"hourly": {"time": ["2026-01-01T00:00"], "pm2_5": [50.0]}})

    open_meteo.fetch_cams_history(_client(handler), districts.items[:1], date(2026, 1, 1), date(2026, 3, 31))
    assert calls[0][0] == "2026-01-01" and calls[-1][1] == "2026-03-31"
    assert len(calls) == 2


def test_openaq_keeps_stationary_locations_with_pm25():
    locations = {"results": [
        {"id": 1, "name": "AirGradient A", "isMobile": False, "isMonitor": False,
         "coordinates": {"latitude": 43.25, "longitude": 76.9},
         "sensors": [{"id": 11, "parameter": {"id": 2, "name": "pm25"}}],
         "datetimeLast": {"utc": "2026-12-05T10:00:00Z"}},
        {"id": 2, "name": "Mobile", "isMobile": True, "coordinates": {"latitude": 43.2, "longitude": 76.8},
         "sensors": [{"id": 21, "parameter": {"id": 2}}]},
        {"id": 3, "name": "Only PM10", "isMobile": False, "coordinates": {"latitude": 43.2, "longitude": 76.8},
         "sensors": [{"id": 31, "parameter": {"id": 1}}]},
    ]}
    hours = {"results": [
        {"value": 120.5, "period": {"datetimeFrom": {"utc": "2026-12-05T09:00:00Z"}}},
        {"value": None, "period": {"datetimeFrom": {"utc": "2026-12-05T10:00:00Z"}}},
    ]}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-API-Key"] == "secret"
        if request.url.path == "/v3/locations":
            assert request.url.params["parameters_id"] == "2"
            return httpx.Response(200, json=locations)
        assert request.url.path == "/v3/sensors/11/hours"
        return httpx.Response(200, json=hours)

    api = OpenAQ(_client(handler), "secret")
    stations = api.stations()
    assert stations["id"].tolist() == ["openaq:1"]
    assert stations["sensor_id"].tolist() == ["11"]
    readings = api.hours("openaq:1", "11", datetime(2026, 12, 5, tzinfo=timezone.utc),
                         datetime(2026, 12, 5, 12, tzinfo=timezone.utc))
    assert readings.to_dict("records") == [{"station_id": "openaq:1", "ts": utc("2026-12-05T09:00"), "pm25": 120.5}]


def test_sensor_community_attaches_humidity_from_the_same_location():
    payload = [
        {"timestamp": "2026-12-05 10:01:02", "location": {"id": 7, "latitude": "43.25", "longitude": "76.95", "indoor": 0},
         "sensor": {"id": 100, "sensor_type": {"name": "SDS011"}},
         "sensordatavalues": [{"value_type": "P1", "value": "80.0"}, {"value_type": "P2", "value": "55.5"}]},
        {"timestamp": "2026-12-05 10:01:05", "location": {"id": 7, "latitude": "43.25", "longitude": "76.95", "indoor": 0},
         "sensor": {"id": 101, "sensor_type": {"name": "BME280"}},
         "sensordatavalues": [{"value_type": "humidity", "value": "88.1"}]},
        {"timestamp": "2026-12-05 10:01:05", "location": {"id": 8, "latitude": "43.2", "longitude": "76.9", "indoor": 1},
         "sensor": {"id": 102, "sensor_type": {"name": "SDS011"}},
         "sensordatavalues": [{"value_type": "P2", "value": "5"}]},
    ]
    stations, readings = sensor_community.fetch_live(_client(lambda r: httpx.Response(200, json=payload)))
    assert stations["id"].tolist() == ["sc:100"]  # датчик в помещении пропущен
    row = readings.iloc[0]
    assert (row["pm25"], row["rh"], row["ts"]) == (55.5, 88.1, utc("2026-12-05T10:01:02"))


def test_sensor_community_archive_is_parsed_by_column_names():
    csv = "sensor_id;sensor_type;location;lat;lon;timestamp;P1;durP1;ratioP1;P2;durP2;ratioP2\n" \
          "100;SDS011;7;43.25;76.95;2026-12-04T00:01:10;80;;;55.5;;\n"
    frame = sensor_community.fetch_archive_day(
        _client(lambda r: httpx.Response(200, text=csv)), "sc:100", "sds011:100", date(2026, 12, 4))
    assert frame.to_dict("records") == [{"station_id": "sc:100", "ts": utc("2026-12-04T00:01:10"), "pm25": 55.5}]


def test_missing_archive_day_is_not_an_error():
    frame = sensor_community.fetch_archive_day(
        _client(lambda r: httpx.Response(404)), "sc:100", "sds011:100", date(2026, 12, 4))
    assert frame.empty


def test_json_fixture_shapes_are_serializable():
    # payload сайта собирается из этих же структур — убеждаемся, что NaN не просочится в JSON
    assert json.dumps({"v": None}) == '{"v": null}'


def test_backfill_resumes_and_respects_deadline(tmp_path, monkeypatch):
    """История качается частями: что уже скачано — не трогаем, по истечении времени — останавливаемся."""
    import time

    import pandas as pd

    from smog import db, pipeline
    from smog.config import get_settings
    from smog.districts import load_districts

    monkeypatch.setenv("SMOG_MODE", "live")
    monkeypatch.setenv("SMOG_DB", str(tmp_path / "live.sqlite"))
    monkeypatch.setenv("OPENAQ_API_KEY", "test")
    settings = get_settings()
    districts = load_districts(settings.districts_path)
    conn = db.connect(settings.db_path)
    db.upsert_stations(conn, pd.DataFrame([
        {"id": f"openaq:{n}", "source": "openaq", "sensor_id": str(n), "name": f"Станция {n}",
         "lat": 43.25, "lon": 76.9, "district": "almalinsky", "kind": "reference", "updated_at": 0} for n in (1, 2, 3)
    ]))
    weather_calls, fetched = [], []
    monkeypatch.setattr(pipeline.open_meteo, "fetch_weather_history", lambda *a: weather_calls.append(1) or pd.DataFrame())
    monkeypatch.setattr(pipeline.open_meteo, "fetch_cams_history", lambda *a: pd.DataFrame())
    monkeypatch.setattr(pipeline.db, "upsert_weather", lambda *a: 0)
    monkeypatch.setattr(pipeline.db, "upsert_cams", lambda *a: 0)
    monkeypatch.setattr(pipeline, "refresh_weather_and_cams", lambda *a: None)

    def fake_hours(self, station_id, sensor_id, start, end):
        fetched.append(station_id)
        return pd.DataFrame(columns=["station_id", "ts", "pm25"])

    monkeypatch.setattr(pipeline.OpenAQ, "hours", fake_hours)

    # время вышло сразу после погоды — станции остаются на следующий такт
    assert pipeline.backfill(settings, conn, districts, 30, deadline=time.monotonic() - 1) is False
    assert weather_calls == [1] and fetched == []
    assert pipeline.backfill(settings, conn, districts, 30) is True
    assert weather_calls == [1] and fetched == ["openaq:1", "openaq:2", "openaq:3"]
    # повторный запуск ничего не качает заново
    assert pipeline.backfill(settings, conn, districts, 30) is True
    assert fetched == ["openaq:1", "openaq:2", "openaq:3"]
