"""Человеческие выводы из прогноза: когда проветривать, когда гулять и почему так.

Все времена здесь — местные (UTC+5).
"""
from dataclasses import dataclass

import numpy as np

from smog import aqi
from smog.config import HOUR, to_local


@dataclass
class Window:
    start: int
    end: int
    pm25: float

    def as_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "pm25": round(self.pm25, 1)}


def best_window(ts: np.ndarray, score: np.ndarray, value: np.ndarray, length: int,
                first_hour: int, last_hour: int) -> Window | None:
    """Самое чистое окно из `length` часов подряд, целиком внутри [first_hour, last_hour] местного времени."""
    best = None
    for i in range(len(ts) - length + 1):
        hours = [to_local(int(t)).hour for t in ts[i:i + length]]
        if any(h < first_hour or h > last_hour for h in hours):
            continue
        s = float(np.mean(score[i:i + length]))
        if best is None or s < best[0]:
            best = (s, i)
    if best is None:
        return None
    i = best[1]
    return Window(int(ts[i]), int(ts[i + length - 1]) + HOUR, float(np.mean(value[i:i + length])))


def district_advice(now_pm: float | None, ts: np.ndarray, p50: np.ndarray, p90: np.ndarray) -> dict:
    """ts — начала часов прогноза (UTC), p50/p90 — квантили на эти часы."""
    cautious = p50 + 0.5 * (p90 - p50)  # предпочитаем окна, где модель уверена в чистом воздухе
    next24 = slice(0, 24)
    ventilate = best_window(ts[next24], cautious[next24], p50[next24], 1, 7, 22)
    walk = best_window(ts, cautious, p50, 2, 7, 20)

    peak_i = int(np.argmax(p50[next24]))
    upcoming = float(np.mean(p50[:6]))
    if now_pm is None:
        trend = "unknown"
    elif upcoming > now_pm * 1.25 + 3:
        trend = "worse"
    elif upcoming < now_pm * 0.8 - 3:
        trend = "better"
    else:
        trend = "flat"

    clears_at = None
    moderate_max = aqi.CATEGORIES[1].pm_high
    if now_pm is not None and now_pm > moderate_max:
        below = np.flatnonzero(p50 <= moderate_max)
        if len(below):
            clears_at = int(ts[below[0]])

    return {
        "trend": trend,
        "ventilate": ventilate.as_dict() if ventilate else None,
        "walk": walk.as_dict() if walk else None,
        "peak": {"ts": int(ts[peak_i]), "pm25": round(float(p50[peak_i]), 1)},
        "clears_at": clears_at,
    }


def drivers(weather: dict[str, np.ndarray], hours: slice) -> list[dict]:
    """Погодные причины, которые сильнее всего влияют на смог в ближайшие часы.

    weather — ряды на часы прогноза: temp2m, temp180m, wind, blh, precip.
    """
    def window(name):
        arr = np.asarray(weather[name][hours], dtype=float)
        return arr[np.isfinite(arr)]

    found = []
    inversion = window("temp180m") - window("temp2m") if len(window("temp180m")) else np.array([])
    if len(inversion) and inversion.max() > 1.0:
        found.append((inversion.max(), {
            "kind": "inversion", "effect": "bad",
            "title": f"Инверсия +{inversion.max():.0f} °C",
            "text": "На высоте теплее, чем у земли: тёплый слой работает как крышка и держит дым внизу.",
        }))
    wind = window("wind")
    if len(wind) and wind.mean() < 1.5:
        found.append((3 - wind.mean(), {
            "kind": "calm", "effect": "bad",
            "title": f"Штиль, {wind.mean():.1f} м/с",
            "text": "Ветра почти нет — смогу некуда уходить из котловины.",
        }))
    elif len(wind) and wind.max() > 5:
        found.append((wind.max() / 2, {
            "kind": "wind", "effect": "good",
            "title": f"Ветер до {wind.max():.0f} м/с",
            "text": "Ветер выдувает загрязнённый воздух из города.",
        }))
    blh = window("blh")
    if len(blh) and blh.min() < 200:
        found.append((2.5, {
            "kind": "lid", "effect": "bad",
            "title": f"Слой перемешивания {blh.min():.0f} м",
            "text": "Весь дым города смешивается в тонком слое у земли — концентрация растёт.",
        }))
    temp = window("temp2m")
    if len(temp) and temp.min() < -10:
        found.append((abs(temp.min()) / 6, {
            "kind": "frost", "effect": "bad",
            "title": f"Мороз до {temp.min():.0f} °C",
            "text": "В холод сильнее топят, в том числе углём в частном секторе.",
        }))
    precip = window("precip")
    if len(precip) and precip.sum() > 1.0:
        snowy = len(temp) and np.nanmean(temp) < 0.5
        found.append((precip.sum(), {
            "kind": "snow" if snowy else "rain", "effect": "good",
            "title": f"{'Снег' if snowy else 'Дождь'}, {precip.sum():.0f} мм",
            "text": "Осадки вымывают частицы из воздуха.",
        }))
    found.sort(key=lambda item: -item[0])
    return [item for _, item in found[:3]]
