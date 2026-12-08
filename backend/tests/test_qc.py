import numpy as np
import pandas as pd

from smog import qc


def test_humidity_correction_grows_with_humidity_and_skips_missing():
    raw = np.array([100.0, 100.0, 100.0, 100.0])
    rh = np.array([30.0, 60.0, 85.0, np.nan])
    corrected = qc.humidity_correct(raw, rh)
    assert corrected[0] > corrected[1] > corrected[2]  # чем влажнее, тем сильнее поправка вниз
    assert corrected[3] == 100.0  # без влажности не трогаем
    assert corrected[2] > 25  # ограничение влажности не даёт «вычистить» смог в ноль


def test_humidity_correction_is_capped_at_90_percent():
    assert qc.humidity_correct([100.0], [99.0])[0] == qc.humidity_correct([100.0], [90.0])[0]


def _readings(values, source="sensor.community", kind="low_cost", rh=None):
    return pd.DataFrame({
        "station_id": [f"s{i}" for i in range(len(values))],
        "ts": 3600 * 10,
        "pm25": values,
        "rh": rh,
        "district": "almaly",
        "kind": kind,
        "source": source,
    })


def test_spike_is_dropped_when_neighbours_disagree():
    hourly = qc.station_hourly(_readings([40.0, 45.0, 50.0, 600.0]), None, "off")
    assert set(hourly["pm25"]) == {40.0, 45.0, 50.0}


def test_only_raw_sources_are_humidity_corrected_by_default():
    sc = qc.station_hourly(_readings([100.0], rh=[85.0]), None, "raw")
    openaq = qc.station_hourly(_readings([100.0], source="openaq", rh=[85.0]), None, "raw")
    assert sc["pm25"].iloc[0] < 100.0
    assert openaq["pm25"].iloc[0] == 100.0


def test_district_median_gives_reference_station_more_weight():
    hourly = pd.DataFrame({
        "station_id": ["a", "b", "ref"], "district": "almaly", "ts": 0,
        "kind": ["low_cost", "low_cost", "reference"], "pm25": [10.0, 12.0, 30.0],
    })
    result = qc.district_hourly(hourly)
    assert result["n_stations"].iloc[0] == 3
    assert result["pm25"].iloc[0] == 30.0  # эталон считается за три голоса
