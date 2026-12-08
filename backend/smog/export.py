"""Выгрузка того же, что отдаёт API, в готовые JSON-файлы — для статического сайта на GitHub Pages.

    python -m smog export --out ../frontend/dist/data

Сайт в статической сборке (VITE_STATIC=1) читает data/forecast.json и соседей
вместо /api/forecast, поэтому сервер в интернете не нужен.
"""
import json
from pathlib import Path

from smog import db, payload
from smog.config import Settings
from smog.districts import load_districts


def _write(path: Path, data) -> None:
    # allow_nan=False — так же строго, как JSONResponse в API: NaN в JSON браузер не прочитает
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def export_site(settings: Settings, out: Path) -> dict:
    """Пишет forecast/districts/stations/metrics/health.json в папку out и возвращает health."""
    out.mkdir(parents=True, exist_ok=True)
    districts = load_districts(settings.districts_path)
    conn = db.connect(settings.db_path)
    try:
        if conn.execute("SELECT MAX(issued_at) FROM forecasts").fetchone()[0] is None:
            raise LookupError("Прогноза ещё нет: сначала выпустите его (demo, tick или forecast).")
        _write(out / "forecast.json", payload.build(conn, settings, districts))
        _write(out / "stations.json", payload.stations(conn, settings))
        health = {
            "mode": settings.mode,
            "last_forecast": db.get_meta(conn, "last_forecast"),
            "forecast_run_at": db.get_meta(conn, "forecast_run_at"),
            "last_collect": db.get_meta(conn, "last_collect"),
            "last_train": db.get_meta(conn, "last_train"),
        }
    finally:
        conn.close()
    _write(out / "districts.json", {
        "districts": json.loads(settings.districts_path.read_text(encoding="utf-8")),
        "city": json.loads(settings.city_path.read_text(encoding="utf-8")),
    })
    metrics = settings.models_dir / "metrics.json"
    if metrics.exists():
        _write(out / "metrics.json", json.loads(metrics.read_text(encoding="utf-8")))
    _write(out / "health.json", health)
    return health
