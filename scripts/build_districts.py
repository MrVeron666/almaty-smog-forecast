"""Собирает data/districts.geojson из исходных границ районов.

Источник по умолчанию — границы из OpenStreetMap, выгруженные в проекте
akilbekov/almaty.geo.json (public domain). Свежую выгрузку прямо из OSM
делает scripts/fetch_districts.py, после него этот скрипт запускается снова.

    python scripts/build_districts.py path/to/almaty-districts.geo.json
"""
import json
import sys
from pathlib import Path

from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "districts.geojson"
OUT_CITY = ROOT / "data" / "city.geojson"

# OSM relation id -> метаданные района
DISTRICTS = {
    3072216: ("alatau", "Алатауский", "Алатау", "Alatau"),
    3072807: ("almaly", "Алмалинский", "Алмалы", "Almaly"),
    3072808: ("auezov", "Ауэзовский", "Әуезов", "Auezov"),
    3390291: ("bostandyk", "Бостандыкский", "Бостандық", "Bostandyk"),
    3072130: ("zhetysu", "Жетысуский", "Жетісу", "Zhetysu"),
    3072217: ("medeu", "Медеуский", "Медеу", "Medeu"),
    5460063: ("nauryzbay", "Наурызбайский", "Наурызбай", "Nauryzbay"),
    3072001: ("turksib", "Турксибский", "Түрксіб", "Turksib"),
}

# Часть районов (Медеуский, Бостандыкский, Наурызбайский) уходит далеко в горы.
# Погоду и модель CAMS берём в городской части района, а не в геометрическом центре.
URBAN_BOX = box(76.70, 43.185, 77.20, 43.45)
SIMPLIFY_DEG = 0.00025  # ~25 м


def round_coords(obj, ndigits=5):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(v, ndigits) for v in obj]
        return [round_coords(v, ndigits) for v in obj]
    return obj


def relation_id(props: dict) -> int:
    for key in ("osm-relation-id", "osmRelationId", "osm_relation_id", "osm_id"):
        if key in props:
            return int(str(props[key]).lstrip("R"))
    raise KeyError(f"нет id отношения OSM в свойствах: {props}")


def main(src_path: str) -> None:
    src = json.loads(Path(src_path).read_text(encoding="utf-8"))
    features, shapes = [], []
    for feature in src["features"]:
        rel = relation_id(feature["properties"])
        if rel not in DISTRICTS:
            continue
        slug, name_ru, name_kk, name_en = DISTRICTS[rel]
        geom = shape(feature["geometry"]).simplify(SIMPLIFY_DEG, preserve_topology=True)
        urban = geom.intersection(URBAN_BOX)
        core = max(getattr(urban, "geoms", [urban]), key=lambda p: p.area)
        point = core.representative_point()
        shapes.append(geom)
        features.append({
            "type": "Feature",
            "properties": {
                "slug": slug,
                "name_ru": name_ru,
                "name_kk": name_kk,
                "name_en": name_en,
                "osm_relation_id": rel,
                "point": [round(point.x, 4), round(point.y, 4)],
            },
            "geometry": round_coords(mapping(geom)),
        })

    missing = set(v[0] for v in DISTRICTS.values()) - {f["properties"]["slug"] for f in features}
    if missing:
        raise SystemExit(f"в исходном файле нет районов: {sorted(missing)}")

    features.sort(key=lambda f: f["properties"]["slug"])
    attribution = "© участники OpenStreetMap, ODbL"
    OUT.write_text(json.dumps({"type": "FeatureCollection", "attribution": attribution,
                               "features": features}, ensure_ascii=False), encoding="utf-8")
    city = unary_union(shapes).buffer(0)
    OUT_CITY.write_text(json.dumps({"type": "FeatureCollection", "attribution": attribution, "features": [
        {"type": "Feature", "properties": {"name_ru": "Алматы"}, "geometry": round_coords(mapping(city))}
    ]}, ensure_ascii=False), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(features)} районов, {OUT.stat().st_size // 1024} КБ")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
