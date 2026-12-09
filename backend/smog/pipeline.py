"""Сценарии работы: демо, поиск станций, сбор, загрузка истории, обучение, прогноз."""
import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from smog import dataset, db, forecast
from smog.config import HOUR, Settings, floor_hour, now_ts
from smog.districts import Districts, load_districts
from smog.model import Bundle, train
from smog.simulate import simulate
from smog.sources import make_client, open_meteo, sensor_community
from smog.sources.openaq import OpenAQ

ARCHIVE_WORKERS = 6  # архив sensor.community — статические файлы, параллельная загрузка их не нагружает

log = logging.getLogger("smog")


def context(settings: Settings) -> tuple[sqlite3.Connection, Districts]:
    return db.connect(settings.db_path), load_districts(settings.districts_path)


# ---------- демо ----------

def build_demo(settings: Settings, days: int = 400) -> dict:
    if not settings.is_demo:
        raise RuntimeError("Демо-данные пишутся только в демо-базу: запустите с SMOG_MODE=demo")
    settings.db_path.unlink(missing_ok=True)
    conn, districts = context(settings)
    end = floor_hour(now_ts()) - HOUR
    log.info("Генерирую %d дней демо-данных…", days)
    demo = simulate(districts, end, days=days)
    db.upsert_stations(conn, demo.stations)
    db.upsert_readings(conn, demo.readings)
    db.upsert_weather(conn, demo.weather, end)
    db.upsert_cams(conn, demo.cams, end)
    db.set_meta(conn, "elevations", json.dumps(demo.elevations))
    db.set_meta(conn, "demo_generated_at", str(end))
    log.info("Станций: %d, показаний: %d", len(demo.stations), len(demo.readings))
    metrics = train_model(settings, conn, districts)
    issue_forecast(settings, conn, districts)
    return metrics


# ---------- реальные данные ----------

def discover_stations(settings: Settings, conn: sqlite3.Connection, districts: Districts) -> pd.DataFrame:
    """Находит станции OpenAQ и sensor.community и привязывает их к районам.

    Источники независимы: если один недоступен, работаем с остальными.
    """
    frames, sc_readings = [], pd.DataFrame()
    with make_client(settings.user_agent) as client:
        if settings.openaq_api_key:
            try:
                frames.append(OpenAQ(client, settings.openaq_api_key).stations())
            except Exception as error:
                log.warning("OpenAQ недоступен: %s", error)
        else:
            log.warning("OPENAQ_API_KEY не задан — работаю только с sensor.community (датчиков мало)")
        try:
            sc_stations, sc_readings = sensor_community.fetch_live(client)
            frames.append(sc_stations)
        except Exception as error:
            log.warning("sensor.community недоступен: %s", error)
    frames = [f for f in frames if not f.empty]
    if not frames:
        raise RuntimeError("Не нашёл ни одной станции. Проверьте интернет и ключ OpenAQ.")
    stations = pd.concat(frames, ignore_index=True)
    stations["district"] = [districts.locate(lat, lon) for lat, lon in zip(stations["lat"], stations["lon"])]
    stations["updated_at"] = now_ts()
    inside = stations[stations["district"].notna()]
    db.upsert_stations(conn, inside.drop(columns=["last_seen"], errors="ignore"))
    log.info("Станций в городе: %d (%s)", len(inside), inside.groupby("district").size().to_dict())
    if not sc_readings.empty:
        db.upsert_readings(conn, sc_readings[sc_readings["station_id"].isin(inside["id"])])
    return inside


def refresh_weather_and_cams(settings: Settings, conn: sqlite3.Connection, districts: Districts) -> None:
    with make_client(settings.user_agent) as client:
        weather, elevations = open_meteo.fetch_weather(client, districts.items)
        cams = open_meteo.fetch_cams(client, districts.items)
    stamp = now_ts()
    db.upsert_weather(conn, weather, stamp)
    db.upsert_cams(conn, cams, stamp)
    if elevations:
        db.set_meta(conn, "elevations", json.dumps(elevations))


def collect(settings: Settings, conn: sqlite3.Connection, districts: Districts) -> int:
    """Один цикл сбора: снимок sensor.community и раз в час — почасовые средние OpenAQ."""
    known = db.stations(conn)
    if known.empty:
        known = discover_stations(settings, conn, districts)
    added = 0
    with make_client(settings.user_agent) as client:
        try:
            _, sc_readings = sensor_community.fetch_live(client)
            if not sc_readings.empty:
                added += db.upsert_readings(conn, sc_readings[sc_readings["station_id"].isin(known["id"])])
        except Exception as error:
            log.warning("sensor.community: %s", error)

        last_openaq = int(db.get_meta(conn, "last_openaq_collect", "0"))
        if settings.openaq_api_key and now_ts() - last_openaq >= 50 * 60:
            api = OpenAQ(client, settings.openaq_api_key)
            end = datetime.now(timezone.utc)
            for station in known[known["source"] == "openaq"].itertuples():
                try:
                    added += db.upsert_readings(conn, api.hours(station.id, station.sensor_id, end - timedelta(hours=6), end))
                except Exception as error:  # одна сломанная станция не должна останавливать сбор
                    log.warning("OpenAQ %s: %s", station.id, error)
            db.set_meta(conn, "last_openaq_collect", str(now_ts()))
    db.set_meta(conn, "last_collect", str(now_ts()))
    return added


def backfill(settings: Settings, conn: sqlite3.Connection, districts: Districts, days: int,
             sensor_community_archive: bool = False, deadline: float | None = None) -> bool:
    """Загружает историю для обучения: показания, архив прогнозов погоды и CAMS.

    Загрузка продолжается с того места, где остановилась: каждая завершённая часть
    (погода, каждая станция) отмечается в базе. С deadline (time.monotonic()) функция
    останавливается между частями, когда время вышло, и возвращает False — так долгий
    первый запуск в GitHub Actions разбивается на несколько тактов и ничего не теряет.
    """
    start_iso = db.get_meta(conn, "backfill_start_day")
    if start_iso is None:
        start_iso = (date.today() - timedelta(days=days)).isoformat()
        db.set_meta(conn, "backfill_start_day", start_iso)
    start_day = date.fromisoformat(start_iso)
    end_day = date.today()
    stations = db.stations(conn)
    if stations.empty:
        stations = discover_stations(settings, conn, districts)

    def out_of_time() -> bool:
        if deadline is not None and time.monotonic() > deadline:
            log.info("Время такта вышло: продолжу загрузку истории в следующем запуске")
            return True
        return False

    def done(key: str) -> bool:
        return db.get_meta(conn, f"backfill:{key}") is not None

    def mark(key: str, value: str = "ok") -> None:
        db.set_meta(conn, f"backfill:{key}", value)

    with make_client(settings.user_agent) as client:
        if not done("weather"):
            log.info("Погода (архив прогнозов) и CAMS за %d дней…", (end_day - start_day).days)
            weather = open_meteo.fetch_weather_history(client, districts.items, start_day, end_day)
            cams = open_meteo.fetch_cams_history(client, districts.items, start_day, end_day)
            db.upsert_weather(conn, weather, now_ts())
            db.upsert_cams(conn, cams, now_ts())
            mark("weather")

        if settings.openaq_api_key:
            api = OpenAQ(client, settings.openaq_api_key)
            start = datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc)
            end = datetime.now(timezone.utc)
            openaq_stations = stations[stations["source"] == "openaq"]
            for i, station in enumerate(openaq_stations.itertuples(), 1):
                if done(f"openaq:{station.id}"):
                    continue
                if out_of_time():
                    return False
                began = time.monotonic()
                try:
                    count = db.upsert_readings(conn, api.hours(station.id, station.sensor_id, start, end))
                    log.info("OpenAQ [%d/%d] %s: %d часов за %.0f с", i, len(openaq_stations),
                             station.name, count, time.monotonic() - began)
                    mark(f"openaq:{station.id}")
                except Exception as error:
                    # не повторяем бесконечно: станцию со сломанной историей пропускаем
                    log.warning("OpenAQ %s: %s", station.id, error)
                    mark(f"openaq:{station.id}", "failed")

        if sensor_community_archive:
            sc = stations[stations["source"] == "sensor.community"]
            days_list = [start_day + timedelta(days=k) for k in range((end_day - start_day).days)]
            for station in sc.itertuples():
                if done(f"sc:{station.id}"):
                    continue
                if out_of_time():
                    return False
                total = _archive_days(client, station, days_list, conn)
                log.info("sensor.community %s: %d показаний из архива", station.name, total)
                mark(f"sc:{station.id}")
    refresh_weather_and_cams(settings, conn, districts)
    return True


def _archive_days(client, station, days_list: list[date], conn: sqlite3.Connection) -> int:
    """Архив одного датчика за много дней: качаем в несколько потоков, пишем в базу из одного."""
    def fetch(day: date) -> pd.DataFrame:
        try:
            return sensor_community.fetch_archive_day(client, station.id, station.sensor_id, day)
        except Exception as error:
            log.warning("архив sensor.community %s %s: %s", station.id, day, error)
            return pd.DataFrame(columns=["station_id", "ts", "pm25"])

    total = 0
    with ThreadPoolExecutor(max_workers=ARCHIVE_WORKERS) as pool:
        for frame in pool.map(fetch, days_list):
            if not frame.empty:
                total += db.upsert_readings(conn, frame)
    return total


def archive_catchup(settings: Settings, conn: sqlite3.Connection, day: date) -> int:
    """Дозагружает полный архив sensor.community за прошедшие сутки.

    Живой снимок даёт одно значение раз в 20 минут, а в архиве — каждые 2–3 минуты:
    почасовые средние по нему точнее, и модель учится на них при переобучении.
    """
    stations = db.stations(conn)
    sc = stations[stations["source"] == "sensor.community"]
    total = 0
    with make_client(settings.user_agent) as client:
        for station in sc.itertuples():
            try:
                total += db.upsert_readings(conn, sensor_community.fetch_archive_day(
                    client, station.id, station.sensor_id, day))
            except Exception as error:
                log.warning("архив sensor.community %s %s: %s", station.id, day, error)
    log.info("Архив sensor.community за %s: %d показаний с %d датчиков", day, total, len(sc))
    return total


def train_model(settings: Settings, conn: sqlite3.Connection | None = None,
                districts: Districts | None = None) -> dict:
    if conn is None or districts is None:
        conn, districts = context(settings)
    data = dataset.load(conn, settings, districts)
    metrics = train(data, settings.mode, settings.models_dir, log=log.info)
    overall = metrics["overall"]
    log.info("Тест: MAE модели %.1f, «как сейчас» %.1f, CAMS %.1f мкг/м³; попадание в интервал 80%%: %.0f%%",
             overall["mae_model"], overall["mae_persistence"], overall["mae_cams"] or float("nan"),
             overall["coverage_80"] * 100)
    return metrics


def recalibrate(settings: Settings, conn: sqlite3.Connection | None = None,
                districts: Districts | None = None) -> None:
    """Пересчитывает калибровку интервалов по ошибкам последних 14 дней (без переобучения).

    В эксплуатации запускается раз в сутки: так интервалы подстраиваются под сезон.
    """
    from smog.features import TRAIN_HORIZONS, build
    from smog.model import CALIBRATION_DAYS

    if conn is None or districts is None:
        conn, districts = context(settings)
    bundle = Bundle.load(settings.models_dir)
    last = conn.execute("SELECT MAX(ts) FROM readings").fetchone()[0]
    if last is None:
        return
    since = int(last) - (CALIBRATION_DAYS + 3) * 86400
    data = dataset.load(conn, settings, districts, since=since)
    frame = build(data.grid, data.obs, data.weather, data.cams, data.elevations, TRAIN_HORIZONS)
    frame = frame[frame["y"].notna() & (frame["issue_ts"] >= int(last) - CALIBRATION_DAYS * 86400)]
    if len(frame) < 2000:
        log.info("Мало свежих данных для калибровки (%d строк) — оставляю прежнюю", len(frame))
        return
    bundle.calibrate(frame)
    bundle.info["calibrated_at"] = now_ts()
    bundle.save(settings.models_dir)
    log.info("Калибровка интервалов обновлена по %d строкам", len(frame))


def issue_forecast(settings: Settings, conn: sqlite3.Connection | None = None,
                   districts: Districts | None = None) -> int:
    if conn is None or districts is None:
        conn, districts = context(settings)
    bundle = Bundle.load(settings.models_dir)
    issued_at = forecast.issue(conn, settings, districts, bundle)
    log.info("Прогноз выпущен на данных за %s UTC", datetime.fromtimestamp(issued_at, timezone.utc))
    return issued_at
