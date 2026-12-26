import gzip

import httpx
import pytest

from backend.config import get_settings
from backend.models.db import init_db
from backend.snapshot import export_snapshot, restore_snapshot
from ingest.tle_fetcher import save_tles
from service.tle_service import TleService
from tests.tle_samples import GOES_16, ISS


@pytest.fixture
def published(tmp_path, set_env):
    """Compressed snapshot with one satellite; afterwards the settings point to an empty data directory."""
    init_db()
    save_tles([ISS])
    export_snapshot(tmp_path / "astm.db.gz")
    set_env("ASTM_DATA_DIR", str(tmp_path / "new"))
    set_env("ASTM_SNAPSHOT_URL", "https://github.test/astm.db.gz")
    return (tmp_path / "astm.db.gz").read_bytes()


def _serve(content, status=200):
    def handler(_):
        return httpx.Response(status, stream=httpx.ByteStream(content))
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_new_installation_starts_with_the_published_data(published):
    assert restore_snapshot(get_settings(), _serve(published))
    init_db()

    assert TleService().get_satellite(25544)["sat_name"] == "ISS (ZARYA)"


def test_existing_database_is_never_replaced(published):
    init_db()
    save_tles([GOES_16])

    assert not restore_snapshot(get_settings(), _serve(published))
    assert [row["norad_id"] for row in TleService().get_all_tles()] == [41866]


@pytest.mark.parametrize("spoil, status", [
    (lambda data: data[:len(data) // 2], 200),
    (lambda _: gzip.compress(b"not a database"), 200),
    (lambda _: b"Not Found", 404),
])
def test_unusable_snapshot_leaves_nothing_behind(published, spoil, status):
    settings = get_settings()

    assert not restore_snapshot(settings, _serve(spoil(published), status))
    assert list(settings.data_dir.iterdir()) == []
