"""Признаки для прогноза: что известно в момент выпуска прогноза t о часе T = t + h.

Правило против утечки будущего: всё, что относится к загрязнению, берётся
только на момент t и раньше. На момент T известен лишь прогноз погоды
и модели CAMS — их мы и используем как «будущие» признаки.
"""
import warnings

import numpy as np
import pandas as pd

from smog.config import HOUR

TRAIN_HORIZONS = (1, 2, 3, 4, 6, 8, 10, 12, 15, 18, 21, 24, 27, 30, 36, 42, 48)
WEATHER_VARS = ("temp2m", "temp180m", "rh", "wind", "precip", "snow", "cloud", "blh")


class Grid:
    """Почасовая сетка «время × район» в виде numpy-матриц."""

    def __init__(self, slugs: list[str], start: int, end: int):
        self.slugs = list(slugs)
        self.ts = np.arange(start, end + HOUR, HOUR, dtype=np.int64)
        self.index = pd.Index(self.ts)

    def matrix(self, frame: pd.DataFrame, value: str) -> np.ndarray:
        """Длинная таблица district, ts, value -> матрица [время, район] с NaN на пропусках."""
        if frame is None or frame.empty:
            return np.full((len(self.ts), len(self.slugs)), np.nan)
        wide = frame.pivot_table(index="ts", columns="district", values=value, aggfunc="mean")
        return wide.reindex(index=self.index, columns=self.slugs).to_numpy(dtype=float)


def impute(obs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Заполняет пропуски района: медиана города в этот час × типичное отношение района к городу.

    Нужна для признаков-лагов, когда у района нет живых датчиков. Цель (y) не заполняется никогда.
    """
    with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)  # часы, где нет данных ни по одному району
        city = np.nanmedian(obs, axis=1)
        ratio = np.nanmedian(obs / city[:, None], axis=0)
    ratio = np.where(np.isfinite(ratio), ratio, 1.0)
    filled = np.where(np.isnan(obs), city[:, None] * ratio[None, :], obs)
    # если в какой-то час нет данных ни по одному району — тянем последнее значение не дальше 3 часов
    filled = pd.DataFrame(filled).ffill(limit=3).to_numpy()
    return filled, np.isnan(obs)


def _rolling(arr: np.ndarray, window: int, how: str) -> np.ndarray:
    frame = pd.DataFrame(arr).rolling(window, min_periods=max(1, window // 2))
    return getattr(frame, how)().to_numpy()


def _shift(arr: np.ndarray, k: int) -> np.ndarray:
    """Значение k часов назад (k > 0) или k часов вперёд (k < 0)."""
    out = np.full_like(arr, np.nan, dtype=float)
    if k > 0:
        out[k:] = arr[:-k]
    elif k < 0:
        out[:k] = arr[-k:]
    else:
        out[:] = arr
    return out


def build(grid: Grid, obs: np.ndarray, weather: dict[str, np.ndarray], cams: np.ndarray,
          elevations: dict[str, float], horizons, issue_rows: np.ndarray | None = None,
          with_target: bool = True) -> pd.DataFrame:
    """Таблица признаков: одна строка = (момент выпуска t, район, горизонт h)."""
    T, D = obs.shape
    filled, _ = impute(obs)
    log_pm = np.log1p(filled)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        city = np.nanmedian(filled, axis=1)[:, None].repeat(D, axis=1)
    cams_filled = pd.DataFrame(cams).interpolate(limit=6, limit_direction="both").to_numpy()
    log_ratio = np.log((filled + 5) / (cams_filled + 5))

    issue = {
        "pm_now": filled,
        "pm_lag1": _shift(filled, 1), "pm_lag3": _shift(filled, 3), "pm_lag6": _shift(filled, 6),
        "pm_lag12": _shift(filled, 12), "pm_lag24": _shift(filled, 24),
        "pm_mean6": _rolling(filled, 6, "mean"), "pm_mean24": _rolling(filled, 24, "mean"),
        "pm_max24": _rolling(filled, 24, "max"),
        "pm_trend3": log_pm - np.log1p(_shift(filled, 3)),
        "city_now": city, "city_mean24": _rolling(city, 24, "mean"),
        "cams_now": cams_filled,
        "bias_now": log_ratio, "bias_mean24": _rolling(log_ratio, 24, "mean"),
        "temp_now": weather["temp2m"],
    }

    inversion = weather["temp180m"] - weather["temp2m"]
    target_base = {
        **{name: weather[name] for name in WEATHER_VARS},
        "inversion": inversion,
        "inversion_max6": _rolling(inversion, 6, "max"),
        "wind_mean6": _rolling(weather["wind"], 6, "mean"),
        "blh_min6": _rolling(weather["blh"], 6, "min"),
        "precip_sum6": _rolling(weather["precip"], 6, "sum"),
        "cams": cams_filled,
    }

    if issue_rows is None:
        issue_rows = np.arange(T)
    district_code = np.arange(D)
    elevation = np.array([elevations.get(s, np.nan) for s in grid.slugs])

    frames = []
    for h in horizons:
        target_ts = grid.ts[issue_rows] + h * HOUR
        local_hour = ((target_ts // HOUR) + 5) % 24
        local_day = (target_ts + 5 * HOUR) // 86400
        doy = (pd.to_datetime(target_ts, unit="s") + pd.Timedelta(hours=5)).dayofyear.to_numpy()
        parts = {name: arr[issue_rows] for name, arr in issue.items()}
        for name, arr in target_base.items():
            parts[f"t_{name}"] = _shift(arr, -h)[issue_rows]
        parts["t_cams_vs_now"] = parts["t_cams"] - parts["cams_now"]
        # «CAMS с поправкой»: прогноз CAMS × текущее отношение датчики/CAMS (в лог-шкале — сумма).
        # Деревья плохо умножают признаки друг на друга, поэтому даём произведение готовым.
        log_cams_t = np.log(parts["t_cams"] + 5)
        parts["cams_corrected_now"] = log_cams_t + parts["bias_now"]
        parts["cams_corrected_24h"] = log_cams_t + parts["bias_mean24"]
        same_hour = _shift(filled, 24 - h) if h <= 24 else _shift(filled, 48 - h)
        parts["pm_same_hour_prev_day"] = same_hour[issue_rows]

        n = len(issue_rows)
        frame = pd.DataFrame({name: arr.reshape(-1) for name, arr in parts.items()})
        frame["horizon"] = h
        frame["hour_sin"] = np.repeat(np.sin(2 * np.pi * local_hour / 24), D)
        frame["hour_cos"] = np.repeat(np.cos(2 * np.pi * local_hour / 24), D)
        frame["weekend"] = np.repeat(((local_day + 3) % 7 >= 5).astype(float), D)  # 1970-01-01 — четверг
        frame["doy_sin"] = np.repeat(np.sin(2 * np.pi * doy / 365.25), D)
        frame["doy_cos"] = np.repeat(np.cos(2 * np.pi * doy / 365.25), D)
        frame["district_code"] = np.tile(district_code, n)
        frame["elevation"] = np.tile(elevation, n)
        frame["issue_ts"] = np.repeat(grid.ts[issue_rows], D)
        frame["target_ts"] = np.repeat(target_ts, D)
        frame["district"] = np.tile(grid.slugs, n)
        if with_target:
            frame["y"] = _shift(obs, -h)[issue_rows].reshape(-1)
            frame["persistence"] = filled[issue_rows].reshape(-1)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


META_COLUMNS = ("issue_ts", "target_ts", "district", "y", "persistence")


def feature_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if c not in META_COLUMNS]
