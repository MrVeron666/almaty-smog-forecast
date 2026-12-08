"""Районы Алматы: границы, точки для погоды и определение района по координатам."""
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.prepared import prep


@dataclass(frozen=True)
class District:
    slug: str
    name_ru: str
    name_kk: str
    name_en: str
    lat: float  # точка в городской части района: погода и модель CAMS
    lon: float


class Districts:
    def __init__(self, geojson: dict):
        self.geojson = geojson
        self.items: list[District] = []
        self._shapes = {}
        for feature in geojson["features"]:
            props = feature["properties"]
            lon, lat = props["point"]
            district = District(props["slug"], props["name_ru"], props["name_kk"], props["name_en"], lat, lon)
            self.items.append(district)
            self._shapes[district.slug] = prep(shape(feature["geometry"]))
        self.by_slug = {d.slug: d for d in self.items}
        self.slugs = [d.slug for d in self.items]

    def locate(self, lat: float, lon: float) -> str | None:
        """Район, в который попадает точка, или None, если она за городом."""
        point = Point(lon, lat)
        for slug, geom in self._shapes.items():
            if geom.covers(point):
                return slug
        return None


@lru_cache(maxsize=4)
def load_districts(path: Path) -> Districts:
    return Districts(json.loads(Path(path).read_text(encoding="utf-8")))
