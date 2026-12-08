"""Настройки из переменных окружения (и файла .env в корне проекта)."""
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

# С 1 марта 2024 года весь Казахстан живёт по UTC+5, перехода на летнее время нет.
# Смещение задано явно, чтобы не зависеть от версии базы часовых поясов в системе.
ALMATY_TZ = timezone(timedelta(hours=5), name="Алматы")

# Центр города и радиус поиска датчиков (у OpenAQ максимум 25 км)
CITY_CENTER = (43.2389, 76.8897)
SEARCH_RADIUS_M = 25_000

HOUR = 3600


@dataclass(frozen=True)
class Settings:
    mode: str  # "demo" — синтетические данные, "live" — реальные источники
    db_path: Path
    models_dir: Path
    districts_path: Path
    city_path: Path
    frontend_dist: Path
    openaq_api_key: str | None
    user_agent: str
    humidity_correction: str  # raw | all | off, см. smog/qc.py
    scheduler: bool
    horizon_hours: int = 48

    @property
    def is_demo(self) -> bool:
        return self.mode == "demo"


def get_settings() -> Settings:
    mode = os.getenv("SMOG_MODE", "demo").strip().lower()
    if mode not in {"demo", "live"}:
        raise ValueError(f"SMOG_MODE должен быть demo или live, а не {mode!r}")
    # Границы районов лежат в репозитории, а база и модели — в «папке состояния»
    # (по умолчанию корень проекта; в Docker — отдельный том).
    state = Path(os.getenv("SMOG_STATE_DIR", ROOT))
    default_db = state / "data" / ("demo.sqlite" if mode == "demo" else "smog.sqlite")
    return Settings(
        mode=mode,
        db_path=Path(os.getenv("SMOG_DB", default_db)),
        models_dir=Path(os.getenv("SMOG_MODELS_DIR", state / "models" / mode)),
        districts_path=ROOT / "data" / "districts.geojson",
        city_path=ROOT / "data" / "city.geojson",
        frontend_dist=Path(os.getenv("SMOG_FRONTEND_DIST", ROOT / "frontend" / "dist")),
        openaq_api_key=os.getenv("OPENAQ_API_KEY") or None,
        user_agent=os.getenv("SMOG_USER_AGENT", "almaty-smog-forecast/0.1 (+https://github.com)"),
        humidity_correction=os.getenv("SMOG_HUMIDITY_CORRECTION", "raw").strip().lower(),
        scheduler=os.getenv("SMOG_SCHEDULER", "1" if mode == "live" else "0") != "0",
    )


def floor_hour(ts: float) -> int:
    return int(ts // HOUR * HOUR)


def now_ts() -> int:
    return int(datetime.now(timezone.utc).timestamp())


def to_local(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, ALMATY_TZ)
