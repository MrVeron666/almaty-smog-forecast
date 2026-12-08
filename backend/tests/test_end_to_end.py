"""Весь путь в демо-режиме: симуляция -> обучение -> прогноз -> API."""
import importlib
import math

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("smog")
    mp = pytest.MonkeyPatch()
    mp.setenv("SMOG_MODE", "demo")
    mp.setenv("SMOG_DB", str(tmp / "demo.sqlite"))
    mp.setenv("SMOG_MODELS_DIR", str(tmp / "models"))
    mp.setenv("SMOG_SCHEDULER", "0")
    from smog import pipeline
    from smog.config import get_settings

    metrics = pipeline.build_demo(get_settings(), days=45)
    assert metrics["overall"]["mae_model"] > 0

    import smog.api
    api = importlib.reload(smog.api)  # настройки читаются при импорте
    yield TestClient(api.app)
    mp.undo()


def test_forecast_payload(client):
    data = client.get("/api/forecast").json()
    assert data["mode"] == "demo"
    assert len(data["timeline"]) == 72
    assert len(data["districts"]) == 8
    for d in data["districts"]:
        assert len(d["observed"]) == 24 and len(d["p50"]) == 48
        assert all(lo <= mid <= hi for lo, mid, hi in zip(d["p10"], d["p50"], d["p90"]))
        assert all(v is None or math.isfinite(v) for v in d["cams"])
    assert data["metrics"]["overall"]["coverage_80"] is not None


def test_stations_and_shapes(client):
    stations = client.get("/api/stations").json()
    assert stations and {"lat", "lon", "pm25", "district"} <= stations[0].keys()
    shapes = client.get("/api/districts").json()
    assert len(shapes["districts"]["features"]) == 8


def test_health(client):
    assert client.get("/api/health").json()["model"] is True


def test_static_export_matches_api(client, tmp_path):
    """Статический сайт на GitHub Pages получает ровно то же, что и API."""
    import json

    from smog.config import get_settings
    from smog.export import export_site

    health = export_site(get_settings(), tmp_path)
    assert health["mode"] == "demo"
    files = {p.name for p in tmp_path.iterdir()}
    assert {"forecast.json", "districts.json", "stations.json", "metrics.json", "health.json"} <= files
    exported = json.loads((tmp_path / "forecast.json").read_text(encoding="utf-8"))
    assert exported == client.get("/api/forecast").json()
    shapes = json.loads((tmp_path / "districts.json").read_text(encoding="utf-8"))
    assert len(shapes["districts"]["features"]) == 8
