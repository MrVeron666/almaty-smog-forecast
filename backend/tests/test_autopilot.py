"""Автопилот решает, что делать, по отметкам в базе — проверяем расписание без сети и без обучения."""
from datetime import datetime

import pytest

from smog import autopilot, db
from smog.config import ALMATY_TZ, get_settings


def at(text: str) -> int:
    """Время по Алматы → unix-секунды."""
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=ALMATY_TZ).timestamp())


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("SMOG_MODE", "live")
    monkeypatch.setenv("SMOG_DB", str(tmp_path / "smog.sqlite"))
    monkeypatch.setenv("SMOG_MODELS_DIR", str(tmp_path / "models"))
    settings = get_settings()
    calls: list[str] = []

    def fake_train(s, conn, districts):
        calls.append("train")
        s.models_dir.mkdir(parents=True, exist_ok=True)
        (s.models_dir / "model.joblib").write_bytes(b"model")

    fakes = {
        "backfill": lambda *a, **k: calls.append("backfill") or True,
        "collect": lambda *a, **k: calls.append("collect"),
        "archive_catchup": lambda *a, **k: calls.append("archive") or 120,
        "recalibrate": lambda *a, **k: calls.append("recalibrate"),
        "refresh_weather_and_cams": lambda *a, **k: calls.append("weather"),
        "issue_forecast": lambda *a, **k: calls.append("forecast"),
        "train_model": fake_train,
    }
    for name, fake in fakes.items():
        monkeypatch.setattr(autopilot.pipeline, name, fake)
    return settings, calls


def test_first_run_bootstraps_then_forecasts(live):
    settings, calls = live
    result = autopilot.tick(settings, now=at("2026-12-08 15:07"))
    assert calls == ["backfill", "train", "weather", "forecast"]
    assert result.changed


def test_hourly_rhythm(live):
    settings, calls = live
    autopilot.tick(settings, now=at("2026-12-08 15:07"))
    calls.clear()

    # тот же час: сбор и отложенная суточная работа (в такт с обучением её не делали), сайт не пересобирается
    result = autopilot.tick(settings, now=at("2026-12-08 15:27"))
    assert calls == ["collect", "archive", "recalibrate"] and not result.changed

    calls.clear()
    result = autopilot.tick(settings, now=at("2026-12-08 15:47"))
    assert calls == ["collect"] and not result.changed

    # новый час: сбор и прогноз
    calls.clear()
    result = autopilot.tick(settings, now=at("2026-12-08 16:07"))
    assert calls == ["collect", "weather", "forecast"] and result.changed


def test_daily_work_waits_for_morning(live):
    settings, calls = live
    autopilot.tick(settings, now=at("2026-12-08 15:07"))
    autopilot.tick(settings, now=at("2026-12-08 16:07"))
    calls.clear()
    autopilot.tick(settings, now=at("2026-12-09 03:07"))  # ночью архив за вчера ещё рано качать
    assert "archive" not in calls and "recalibrate" not in calls
    calls.clear()
    autopilot.tick(settings, now=at("2026-12-09 08:07"))
    assert "archive" in calls and "recalibrate" in calls


def test_weekly_retrain_only_at_night(live):
    settings, calls = live
    autopilot.tick(settings, now=at("2026-12-08 15:07"))
    calls.clear()
    autopilot.tick(settings, now=at("2026-12-15 16:07"))  # прошла неделя, но день
    assert "train" not in calls
    calls.clear()
    autopilot.tick(settings, now=at("2026-12-16 03:07"))
    assert "train" in calls and calls[-1] == "forecast"


def test_interrupted_bootstrap_resumes_with_training(live):
    settings, calls = live
    conn = db.connect(settings.db_path)
    db.set_meta(conn, "bootstrap_done", "1")  # история уже скачана, а модель обучить не успели
    conn.close()
    autopilot.tick(settings, now=at("2026-12-08 15:07"))
    assert calls[:2] == ["train", "weather"]


def test_demo_refreshes_every_six_hours(tmp_path, monkeypatch):
    monkeypatch.setenv("SMOG_MODE", "demo")
    monkeypatch.setenv("SMOG_DB", str(tmp_path / "demo.sqlite"))
    monkeypatch.setenv("SMOG_MODELS_DIR", str(tmp_path / "models"))
    settings = get_settings()
    builds: list[int] = []

    def fake_demo(s, days):
        builds.append(days)
        s.models_dir.mkdir(parents=True, exist_ok=True)
        (s.models_dir / "model.joblib").write_bytes(b"model")
        conn = db.connect(s.db_path)
        db.set_meta(conn, "demo_generated_at", str(at("2026-12-08 15:00")))
        conn.close()

    monkeypatch.setattr(autopilot.pipeline, "build_demo", fake_demo)
    assert autopilot.tick(settings, now=at("2026-12-08 15:07")).changed
    assert not autopilot.tick(settings, now=at("2026-12-08 20:47")).changed
    assert autopilot.tick(settings, now=at("2026-12-08 21:07")).changed
    assert len(builds) == 2


def test_bootstrap_in_portions(live, monkeypatch):
    """Если история не докачалась за такт, обучения нет, а следующий такт продолжает загрузку."""
    settings, calls = live
    portions = iter([False, True])
    monkeypatch.setattr(autopilot.pipeline, "backfill", lambda *a, **k: calls.append("backfill") or next(portions))
    result = autopilot.tick(settings, now=at("2026-12-08 15:07"))
    assert calls == ["backfill"] and not result.changed and result.steps == ["backfill"] and result.more
    calls.clear()
    result = autopilot.tick(settings, now=at("2026-12-08 15:27"))
    assert calls == ["backfill", "train", "weather", "forecast"] and result.changed and not result.more
