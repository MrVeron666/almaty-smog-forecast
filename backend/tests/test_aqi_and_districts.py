import pytest

from smog import aqi


@pytest.mark.parametrize("pm, key", [
    (0, "good"), (9.0, "good"), (9.04, "good"), (9.1, "moderate"), (35.4, "moderate"), (35.5, "sensitive"),
    (55.4, "sensitive"), (55.5, "unhealthy"), (125.5, "very_unhealthy"), (225.5, "hazardous"), (900, "hazardous"),
])
def test_category_edges(pm, key):
    assert aqi.category(pm).key == key


@pytest.mark.parametrize("pm, index", [(0, 0), (9.0, 50), (9.1, 51), (35.4, 100), (35.5, 101), (55.4, 150),
                                       (125.4, 200), (225.4, 300), (325.4, 500), (999, 500)])
def test_aqi_breakpoints(pm, index):
    assert aqi.aqi(pm) == index


def test_missing_values_have_no_category():
    assert aqi.category(None) is None
    assert aqi.category(float("nan")) is None


def test_each_weather_point_lies_inside_its_district(districts):
    assert len(districts.items) == 8
    for d in districts.items:
        assert districts.locate(d.lat, d.lon) == d.slug


def test_points_outside_the_city_have_no_district(districts):
    assert districts.locate(43.6, 77.5) is None  # Талгарский район области
    assert districts.locate(43.2389, 76.9455) is not None  # центр города
