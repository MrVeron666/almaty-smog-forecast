"""Автопилот: один «такт» конвейера для запуска по расписанию (GitHub Actions, каждые 20 минут).

Такт сам решает, что пора сделать, по отметкам в базе, поэтому его можно запускать
сколько угодно часто и с любыми задержками — лишней работы он не сделает:

    live  первый запуск — история за 400 дней и обучение; дальше каждый такт —
          сбор показаний; раз в час — погода, CAMS и новый прогноз; раз в сутки —
          архив sensor.community за вчера и калибровка интервалов; раз в неделю
          ночью — переобучение.
    demo  раз в 6 часов заново генерирует симуляцию, чтобы даты на сайте были свежими.
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from smog import db, pipeline
from smog.config import ALMATY_TZ, HOUR, Settings, floor_hour, now_ts

log = logging.getLogger("smog")

BOOTSTRAP_DAYS = 400  # прошлая зима целиком: без неё модель не видела настоящего смога
BOOTSTRAP_BUDGET_S = 30 * 60  # история качается порциями: после каждой база сохраняется, а workflow сразу запускает следующую
DEMO_DAYS = 400
DEMO_REFRESH = 6 * HOUR
RETRAIN_EVERY = 7 * 86400
RETRAIN_LOCAL_HOURS = range(2, 6)  # ночью, когда сайт почти никто не открывает
DAILY_LOCAL_HOUR = 8  # архив sensor.community за сутки UTC выкладывается ночью

# Шаги, после которых у сайта новые данные и его стоит опубликовать заново
PUBLISHING_STEPS = {"demo", "forecast"}


@dataclass
class TickResult:
    steps: list[str] = field(default_factory=list)
    more: bool = False  # история скачана не вся — следующий такт стоит запустить сразу

    @property
    def changed(self) -> bool:
        return bool(PUBLISHING_STEPS & set(self.steps))


def tick(settings: Settings, now: int | None = None) -> TickResult:
    now = now_ts() if now is None else now
    result = _tick_demo(settings, now) if settings.is_demo else _tick_live(settings, now)
    log.info("Такт завершён: %s", ", ".join(result.steps) or "делать нечего")
    return result


def _has_model(settings: Settings) -> bool:
    return (settings.models_dir / "model.joblib").exists()


def _tick_demo(settings: Settings, now: int) -> TickResult:
    generated = 0
    if settings.db_path.exists():
        conn = db.connect(settings.db_path)
        try:
            generated = int(db.get_meta(conn, "demo_generated_at", "0") or 0)
        finally:
            conn.close()
    if _has_model(settings) and now - generated < DEMO_REFRESH:
        return TickResult()
    pipeline.build_demo(settings, days=DEMO_DAYS)
    return TickResult(["demo"])


def _tick_live(settings: Settings, now: int) -> TickResult:
    conn, districts = pipeline.context(settings)
    result = TickResult()
    try:
        # Первый запуск: история и обучение. История качается порциями по ~100 минут:
        # каждая часть отмечается в базе, и следующий такт продолжает с того же места.
        if db.get_meta(conn, "bootstrap_done") is None:
            finished = pipeline.backfill(settings, conn, districts, BOOTSTRAP_DAYS, sensor_community_archive=True,
                                         deadline=time.monotonic() + BOOTSTRAP_BUDGET_S)
            result.steps.append("backfill")
            if not finished:
                result.more = True
                return result
            db.set_meta(conn, "bootstrap_done", str(now))
        if not _has_model(settings):
            pipeline.train_model(settings, conn, districts)
            db.set_meta(conn, "last_train", str(now))
            result.steps.append("train")
        else:
            pipeline.collect(settings, conn, districts)
            result.steps.append("collect")

        local = datetime.fromtimestamp(now, ALMATY_TZ)
        trained_now = "train" in result.steps

        if local.hour >= DAILY_LOCAL_HOUR and not trained_now:
            # архив иногда выкладывают с опозданием — тогда пробуем снова в следующих тактах
            yesterday_utc = (datetime.fromtimestamp(now, timezone.utc) - timedelta(days=1)).date()
            if db.get_meta(conn, "archive_day") != yesterday_utc.isoformat():
                if pipeline.archive_catchup(settings, conn, yesterday_utc) > 0:
                    db.set_meta(conn, "archive_day", yesterday_utc.isoformat())
                    result.steps.append("archive")
            today = local.date().isoformat()
            if db.get_meta(conn, "last_daily") != today:
                pipeline.recalibrate(settings, conn, districts)
                db.set_meta(conn, "last_daily", today)
                result.steps.append("recalibrate")

        last_train = int(db.get_meta(conn, "last_train", "0") or 0)
        if now - last_train >= RETRAIN_EVERY and local.hour in RETRAIN_LOCAL_HOURS and not trained_now:
            pipeline.train_model(settings, conn, districts)
            db.set_meta(conn, "last_train", str(now))
            result.steps.append("train")

        hour = floor_hour(now)
        if "train" in result.steps or int(db.get_meta(conn, "forecast_hour", "0") or 0) != hour:
            pipeline.refresh_weather_and_cams(settings, conn, districts)
            pipeline.issue_forecast(settings, conn, districts)
            db.set_meta(conn, "forecast_hour", str(hour))
            result.steps.append("forecast")
    finally:
        conn.close()
    return result
