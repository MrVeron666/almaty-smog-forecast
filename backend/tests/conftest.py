import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


@pytest.fixture
def districts():
    from smog.districts import load_districts

    return load_districts(ROOT / "data" / "districts.geojson")
