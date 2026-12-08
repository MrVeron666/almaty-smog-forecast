"""Главное для прогноза — не подсмотреть будущее. Проверяем это на рядах, где значение = номер часа."""
import numpy as np

from smog.config import HOUR
from smog.features import WEATHER_VARS, Grid, build

SLUGS = ["almaly", "medeu"]


def _frame(horizons, with_target=True):
    T = 100
    grid = Grid(SLUGS, 0, (T - 1) * HOUR)
    hours = np.arange(T, dtype=float)[:, None].repeat(2, axis=1)
    obs = hours.copy()
    weather = {name: hours.copy() for name in WEATHER_VARS}
    cams = hours.copy()
    return build(grid, obs, weather, cams, {"almaly": 800, "medeu": 870}, horizons,
                 issue_rows=np.array([50]), with_target=with_target)


def test_pollution_features_only_look_back():
    frame = _frame([6])
    row = frame[frame["district"] == "almaly"].iloc[0]
    assert row["pm_now"] == 50  # момент выпуска t = 50
    assert row["pm_lag24"] == 26
    assert row["pm_mean24"] <= 50
    assert row["pm_max24"] == 50


def test_target_and_forecast_features_are_for_target_hour():
    frame = _frame([6])
    row = frame[frame["district"] == "almaly"].iloc[0]
    assert row["y"] == 56  # цель — значение в t + h
    assert row["t_temp2m"] == 56  # погода — прогноз на час цели
    assert row["t_cams"] == 56
    assert row["target_ts"] == 56 * HOUR


def test_same_hour_previous_day_never_peeks_ahead():
    for h in (6, 24, 30, 48):
        row = _frame([h]).iloc[0]
        assert row["pm_same_hour_prev_day"] <= 50, h


def test_inference_frame_has_no_target():
    frame = _frame(range(1, 49), with_target=False)
    assert "y" not in frame
    assert len(frame) == 48 * len(SLUGS)
