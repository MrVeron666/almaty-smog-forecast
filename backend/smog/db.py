"""Хранилище на SQLite: станции, показания, погода, модель CAMS и выпущенные прогнозы.

Все отметки времени — секунды Unix в UTC. Для почасовых таблиц это начало часа.
"""
import sqlite3
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS stations (
    id          TEXT PRIMARY KEY,   -- openaq:123, sc:456, sim:alatau-1
    source      TEXT NOT NULL,
    name        TEXT,
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    district    TEXT,               -- slug района или NULL, если станция за городом
    kind        TEXT NOT NULL,      -- low_cost | reference
    sensor_id   TEXT,               -- id датчика PM2.5 у источника
    updated_at  INTEGER
);
CREATE TABLE IF NOT EXISTS readings (
    station_id  TEXT NOT NULL,
    ts          INTEGER NOT NULL,
    pm25        REAL NOT NULL,
    rh          REAL,               -- влажность с самого датчика, если он её меряет
    PRIMARY KEY (station_id, ts)
);
CREATE TABLE IF NOT EXISTS weather (
    district    TEXT NOT NULL,
    ts          INTEGER NOT NULL,
    temp2m REAL, temp180m REAL, rh REAL, wind REAL, wind_dir REAL,
    precip REAL, snow REAL, cloud REAL, blh REAL,
    updated_at  INTEGER,
    PRIMARY KEY (district, ts)
);
CREATE TABLE IF NOT EXISTS cams (
    district    TEXT NOT NULL,
    ts          INTEGER NOT NULL,
    pm25        REAL,
    updated_at  INTEGER,
    PRIMARY KEY (district, ts)
);
CREATE TABLE IF NOT EXISTS forecasts (
    issued_at   INTEGER NOT NULL,   -- час, на данных которого построен прогноз
    district    TEXT NOT NULL,
    ts          INTEGER NOT NULL,
    p10 REAL, p50 REAL, p90 REAL,
    PRIMARY KEY (issued_at, district, ts)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS readings_ts ON readings (ts);
"""

WEATHER_COLUMNS = ["temp2m", "temp180m", "rh", "wind", "wind_dir", "precip", "snow", "cloud", "blh"]


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


def _rows(df: pd.DataFrame, columns: list[str]) -> Iterable[tuple]:
    clean = df[columns].astype(object).where(df[columns].notna(), None)
    return clean.itertuples(index=False, name=None)


def upsert_stations(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    cols = ["id", "source", "name", "lat", "lon", "district", "kind", "sensor_id", "updated_at"]
    with conn:
        conn.executemany(
            f"INSERT OR REPLACE INTO stations ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            _rows(df, cols),
        )
    return len(df)


def upsert_readings(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    df = df.copy()
    if "rh" not in df:
        df["rh"] = None
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO readings (station_id, ts, pm25, rh) VALUES (?, ?, ?, ?)",
            _rows(df, ["station_id", "ts", "pm25", "rh"]),
        )
    return len(df)


def upsert_weather(conn: sqlite3.Connection, df: pd.DataFrame, updated_at: int) -> int:
    df = df.assign(updated_at=updated_at)
    cols = ["district", "ts", *WEATHER_COLUMNS, "updated_at"]
    for col in cols:
        if col not in df:
            df[col] = None
    with conn:
        conn.executemany(
            f"INSERT OR REPLACE INTO weather ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            _rows(df, cols),
        )
    return len(df)


def upsert_cams(conn: sqlite3.Connection, df: pd.DataFrame, updated_at: int) -> int:
    df = df.assign(updated_at=updated_at)
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO cams (district, ts, pm25, updated_at) VALUES (?, ?, ?, ?)",
            _rows(df, ["district", "ts", "pm25", "updated_at"]),
        )
    return len(df)


def save_forecast(conn: sqlite3.Connection, df: pd.DataFrame) -> int:
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO forecasts (issued_at, district, ts, p10, p50, p90) VALUES (?, ?, ?, ?, ?, ?)",
            _rows(df, ["issued_at", "district", "ts", "p10", "p50", "p90"]),
        )
    return len(df)


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def read_sql(conn: sqlite3.Connection, query: str, params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(query, conn, params=params)


def stations(conn: sqlite3.Connection) -> pd.DataFrame:
    return read_sql(conn, "SELECT * FROM stations")


def readings(conn: sqlite3.Connection, since: int = 0, until: int | None = None) -> pd.DataFrame:
    until = until if until is not None else 2**62
    return read_sql(
        conn,
        "SELECT r.station_id, r.ts, r.pm25, r.rh, s.district, s.kind, s.source "
        "FROM readings r JOIN stations s ON s.id = r.station_id "
        "WHERE r.ts >= ? AND r.ts < ?",
        (since, until),
    )


def weather(conn: sqlite3.Connection, since: int = 0) -> pd.DataFrame:
    return read_sql(conn, f"SELECT district, ts, {', '.join(WEATHER_COLUMNS)} FROM weather WHERE ts >= ?", (since,))


def cams(conn: sqlite3.Connection, since: int = 0) -> pd.DataFrame:
    return read_sql(conn, "SELECT district, ts, pm25 FROM cams WHERE ts >= ?", (since,))


def latest_forecast(conn: sqlite3.Connection) -> pd.DataFrame:
    return read_sql(
        conn,
        "SELECT * FROM forecasts WHERE issued_at = (SELECT MAX(issued_at) FROM forecasts) ORDER BY district, ts",
    )
