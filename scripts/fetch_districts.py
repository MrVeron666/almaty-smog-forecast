"""Скачивает актуальные границы районов Алматы из OpenStreetMap (через Nominatim).

    python scripts/fetch_districts.py            # -> data/raw/districts.osm.geojson
    python scripts/build_districts.py data/raw/districts.osm.geojson

Nominatim разрешает не больше одного запроса в секунду и требует
понятный User-Agent: здесь весь файл скачивается одним запросом.
"""
import json
from pathlib import Path

import httpx

from build_districts import DISTRICTS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "districts.osm.geojson"


def main() -> None:
    ids = ",".join(f"R{rel}" for rel in DISTRICTS)
    response = httpx.get(
        "https://nominatim.openstreetmap.org/lookup",
        params={"osm_ids": ids, "format": "geojson", "polygon_geojson": 1, "polygon_threshold": 0.0001},
        headers={"User-Agent": "almaty-smog-forecast (github.com)"},
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
    for feature in data["features"]:
        feature["properties"]["osm_relation_id"] = feature["properties"]["osm_id"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{OUT}: {len(data['features'])} районов")


if __name__ == "__main__":
    main()
