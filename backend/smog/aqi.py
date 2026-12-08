"""Категории качества воздуха по PM2.5.

Границы — шкала AQI Агентства по охране окружающей среды США (EPA),
редакция 2024 года. Строго она определена для среднесуточных значений;
для почасового прогноза мы используем её как ориентир, так делают
большинство сервисов качества воздуха.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    advice: str
    pm_low: float
    pm_high: float
    aqi_low: int
    aqi_high: int


CATEGORIES: tuple[Category, ...] = (
    Category("good", "Хорошо", "Отличный момент проветрить и выйти на улицу.", 0.0, 9.0, 0, 50),
    Category("moderate", "Умеренно", "Можно гулять. Очень чувствительным людям — без долгих нагрузок.", 9.1, 35.4, 51, 100),
    Category("sensitive", "Вредно для чувствительных", "Детям, пожилым и людям с астмой лучше сократить время на улице.",
             35.5, 55.4, 101, 150),
    Category("unhealthy", "Вредно", "Не проветривайте, отложите пробежку, на улице — маска FFP2.", 55.5, 125.4, 151, 200),
    Category("very_unhealthy", "Очень вредно", "Оставайтесь дома, включите очиститель воздуха.", 125.5, 225.4, 201, 300),
    Category("hazardous", "Опасно", "Опасный уровень: избегайте улицы, закройте окна.", 225.5, 10_000.0, 301, 500),
)


def category(pm25: float | None) -> Category | None:
    if pm25 is None or pm25 != pm25:  # None или NaN
        return None
    value = round(max(pm25, 0.0), 1)  # EPA обрезает до 0,1 мкг/м³
    for cat in CATEGORIES:
        if value <= cat.pm_high:
            return cat
    return CATEGORIES[-1]


def aqi(pm25: float | None) -> int | None:
    """Индекс AQI (0–500) по концентрации PM2.5 линейной интерполяцией внутри категории."""
    cat = category(pm25)
    if cat is None:
        return None
    value = min(round(max(pm25, 0.0), 1), 500.0)
    if cat.key == "hazardous":
        high_pm, high_aqi = 325.4, 500
    else:
        high_pm, high_aqi = cat.pm_high, cat.aqi_high
    span = (high_aqi - cat.aqi_low) / (high_pm - cat.pm_low)
    return min(500, round(cat.aqi_low + span * (value - cat.pm_low)))
