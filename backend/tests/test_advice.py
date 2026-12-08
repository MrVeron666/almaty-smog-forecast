from datetime import datetime

import numpy as np

from smog import advice
from smog.config import ALMATY_TZ, HOUR

START = int(datetime(2026, 12, 1, 0, 0, tzinfo=ALMATY_TZ).timestamp())  # полночь по Алматы


def _hours(n=48):
    return np.array([START + i * HOUR for i in range(n)])


def test_ventilation_window_is_the_cleanest_daytime_hour():
    ts = _hours()
    p50 = np.full(48, 150.0)
    p50[3] = 5.0  # 03:00 — чисто, но ночью проветривать не советуем
    p50[15] = 40.0  # 15:00 — лучший дневной час
    result = advice.district_advice(150.0, ts, p50, p50 + 20)
    assert result["ventilate"]["start"] == ts[15]


def test_clearing_time_is_the_first_hour_below_harmful_level():
    ts = _hours()
    p50 = np.concatenate([np.full(30, 120.0), np.full(18, 20.0)])
    result = advice.district_advice(120.0, ts, p50, p50 + 10)
    assert result["clears_at"] == ts[30]
    assert result["peak"]["pm25"] == 120.0


def test_trend_detects_worsening():
    ts = _hours()
    p50 = np.full(48, 100.0)
    assert advice.district_advice(40.0, ts, p50, p50)["trend"] == "worse"
    assert advice.district_advice(250.0, ts, p50, p50)["trend"] == "better"


def test_drivers_explain_stagnation_and_cleaning():
    calm = {
        "temp2m": np.full(12, -12.0), "temp180m": np.full(12, -8.0),
        "wind": np.full(12, 0.5), "blh": np.full(12, 90.0), "precip": np.zeros(12),
    }
    kinds = {d["kind"] for d in advice.drivers(calm, slice(0, 12))}
    assert {"inversion", "calm", "lid"} <= kinds or {"inversion", "calm", "frost"} <= kinds

    front = {
        "temp2m": np.full(12, -2.0), "temp180m": np.full(12, -4.0),
        "wind": np.full(12, 7.0), "blh": np.full(12, 900.0), "precip": np.full(12, 0.5),
    }
    effects = {d["kind"]: d["effect"] for d in advice.drivers(front, slice(0, 12))}
    assert effects == {"snow": "good", "wind": "good"}
