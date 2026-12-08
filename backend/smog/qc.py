"""Контроль качества показаний и агрегация до «район × час».

Дешёвые оптические датчики (SDS011, PMS5003) считают частицы по рассеянию
света. Во влажном воздухе частицы набирают воду и разбухают, и датчик
завышает PM2.5 — зимой в Алматы при тумане и снеге это заметно.
Поправка по κ-Кёлеру (Crilley et al., 2018, Atmos. Meas. Tech.):

    PM_corr = PM_raw / (1 + (κ / 1.65) / (100 / RH − 1))

Для городского аэрозоля κ в литературе 0.2–0.6; берём 0.4 и ограничиваем
влажность 90 %, чтобы не «вычистить» реальный смог в тумане.

По умолчанию поправка применяется только к «сырым» датчикам sensor.community:
часть провайдеров OpenAQ (например, AirGradient) может уже корректировать
данные, и повторная поправка занизила бы загрязнение.
"""
import numpy as np
import pandas as pd

from smog.config import HOUR

KAPPA = 0.4
MAX_RH = 90.0
MAX_PM25 = 1000.0
RAW_SOURCES = {"sensor.community", "sim"}


def humidity_correct(pm25, rh):
    pm25 = np.asarray(pm25, dtype=float)
    rh = np.clip(np.asarray(rh, dtype=float), 0.0, MAX_RH)
    growth = 1.0 + (KAPPA / 1.65) / (100.0 / np.maximum(rh, 1.0) - 1.0)
    return np.where(np.isnan(rh), pm25, pm25 / growth)


def station_hourly(readings: pd.DataFrame, weather: pd.DataFrame | None, humidity_correction: str = "raw"
                   ) -> pd.DataFrame:
    """Показания станций -> почасовые средние по станции после поправок и фильтров.

    readings: station_id, ts, pm25, rh, district, kind, source
    weather:  district, ts, rh — влажность модели погоды, если у датчика своей нет
    humidity_correction: "raw" — только сырые датчики, "all" — все дешёвые, "off" — без поправки
    """
    if readings.empty:
        return pd.DataFrame(columns=["station_id", "district", "kind", "ts", "pm25"])
    df = readings.copy()
    df = df[(df["pm25"] >= 0) & (df["pm25"] <= MAX_PM25) & df["district"].notna()]
    df["ts"] = (df["ts"] // HOUR * HOUR).astype("int64")

    if humidity_correction != "off":
        rh = df["rh"].astype(float)
        if weather is not None and not weather.empty:
            model_rh = df[["district", "ts"]].merge(weather[["district", "ts", "rh"]], on=["district", "ts"],
                                                    how="left")["rh"].to_numpy()
            rh = rh.fillna(pd.Series(model_rh, index=df.index))
        target = df["kind"].eq("low_cost")
        if humidity_correction == "raw":
            target &= df["source"].isin(RAW_SOURCES)
        corrected = humidity_correct(df["pm25"], rh)
        df["pm25"] = np.where(target.to_numpy(), corrected, df["pm25"].to_numpy())

    hourly = df.groupby(["station_id", "district", "kind", "ts"], as_index=False)["pm25"].mean()
    return _drop_spikes(hourly)


def _drop_spikes(hourly: pd.DataFrame) -> pd.DataFrame:
    """Убирает одиночные выбросы: станция показывает в разы больше соседей по району в тот же час."""
    grouped = hourly.groupby(["district", "ts"])["pm25"]
    median = grouped.transform("median")
    count = grouped.transform("size")
    spike = (count >= 3) & (hourly["pm25"] > 4 * median + 50)
    return hourly[~spike].reset_index(drop=True)


def district_hourly(station_hours: pd.DataFrame) -> pd.DataFrame:
    """Медиана станций района за каждый час: district, ts, pm25, n_stations.

    Медиана, а не среднее — одна сломанная станция не испортит весь район.
    Эталонные станции (reference) весят как три дешёвых датчика.
    """
    if station_hours.empty:
        return pd.DataFrame(columns=["district", "ts", "pm25", "n_stations"])
    weighted = pd.concat(
        [station_hours, *([station_hours[station_hours["kind"] == "reference"]] * 2)], ignore_index=True
    )
    out = weighted.groupby(["district", "ts"]).agg(pm25=("pm25", "median")).reset_index()
    counts = station_hours.groupby(["district", "ts"]).size().rename("n_stations").reset_index()
    return out.merge(counts, on=["district", "ts"])
