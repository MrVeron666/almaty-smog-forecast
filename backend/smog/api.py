"""Веб-сервер: JSON API для сайта и раздача собранного фронтенда.

    uvicorn smog.api:app --reload      (из папки backend)

В режиме live фоновый планировщик сам собирает данные каждые 10 минут,
раз в час обновляет погоду и выпускает прогноз, раз в сутки
пересчитывает калибровку интервалов.
"""
import asyncio
import json
import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from smog import db, payload, pipeline
from smog.config import ALMATY_TZ, get_settings, now_ts
from smog.districts import load_districts

log = logging.getLogger("smog")
settings = get_settings()
districts = load_districts(settings.districts_path)
_lock = threading.Lock()  # SQLite и сборка ответа — по одному потоку за раз
_cache: dict[str, tuple[tuple, dict]] = {}


def _connection():
    return db.connect(settings.db_path)


def _forecast_payload() -> dict:
    with _lock:
        conn = _connection()
        try:
            issued = conn.execute("SELECT MAX(issued_at) FROM forecasts").fetchone()[0]
            if issued is None:
                raise LookupError("Прогноза ещё нет: запустите `python -m smog demo`.")
            # прогноз могли перевыпустить в тот же час (новые данные) — тогда кэш тоже устарел
            version = (issued, db.get_meta(conn, "forecast_run_at"))
            cached = _cache.get("forecast")
            if cached and cached[0] == version:
                return cached[1]
            result = payload.build(conn, settings, districts)
            _cache["forecast"] = (version, result)
            return result
        finally:
            conn.close()


async def _scheduler() -> None:
    """Простой планировщик без внешних зависимостей: проверка раз в минуту."""
    last = {"collect": 0, "hourly": -1, "daily": -1}
    while True:
        try:
            now = datetime.now(ALMATY_TZ)
            if now_ts() - last["collect"] >= 600:
                await asyncio.to_thread(_job, "collect", lambda c: pipeline.collect(settings, c, districts))
                last["collect"] = now_ts()
            if now.minute >= 7 and last["hourly"] != now.hour:
                await asyncio.to_thread(_job, "weather", lambda c: pipeline.refresh_weather_and_cams(settings, c, districts))
                if (settings.models_dir / "model.joblib").exists():
                    await asyncio.to_thread(_job, "forecast", lambda c: pipeline.issue_forecast(settings, c, districts))
                last["hourly"] = now.hour
            if now.hour == 4 and last["daily"] != now.day and (settings.models_dir / "model.joblib").exists():
                await asyncio.to_thread(_job, "recalibrate", lambda c: pipeline.recalibrate(settings, c, districts))
                last["daily"] = now.day
        except Exception:  # планировщик не должен падать из-за сбоя одного источника
            log.exception("Ошибка планировщика")
        await asyncio.sleep(60)


def _job(name: str, fn) -> None:
    with _lock:
        conn = _connection()
        try:
            log.info("Задача %s…", name)
            fn(conn)
        except Exception:
            log.exception("Задача %s упала", name)
        finally:
            conn.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_scheduler()) if settings.scheduler else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Ауа — прогноз смога в Алматы", version="0.1.0", lifespan=lifespan)


@app.get("/api/forecast")
def forecast() -> JSONResponse:
    try:
        return JSONResponse(_forecast_payload(), headers={"Cache-Control": "public, max-age=300"})
    except LookupError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/districts")
def district_shapes() -> JSONResponse:
    return JSONResponse({
        "districts": json.loads(settings.districts_path.read_text(encoding="utf-8")),
        "city": json.loads(settings.city_path.read_text(encoding="utf-8")),
    }, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/stations")
def stations() -> list[dict]:
    with _lock:
        conn = _connection()
        try:
            return payload.stations(conn, settings)
        finally:
            conn.close()


@app.get("/api/metrics")
def metrics() -> dict:
    path = settings.models_dir / "metrics.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Модель ещё не обучена")
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/health")
def health() -> dict:
    with _lock:
        conn = _connection()
        try:
            return {
                "mode": settings.mode,
                "last_forecast": db.get_meta(conn, "last_forecast"),
                "last_collect": db.get_meta(conn, "last_collect"),
                "model": (settings.models_dir / "model.joblib").exists(),
            }
        finally:
            conn.close()


if settings.frontend_dist.exists():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        file = settings.frontend_dist / path
        if path and file.is_file() and settings.frontend_dist in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(settings.frontend_dist / "index.html")
