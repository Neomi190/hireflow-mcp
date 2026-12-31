from backend.commands.seed import load
from backend.models.database import Database
from backend.services.jobs import JobService


def test_starter_list_loads_once(tmp_path):
    service = JobService(Database(tmp_path / "test.db"))
    added, skipped = load(service)
    assert added > 0 and skipped == 0
    assert load(service) == (0, added)
    assert service.list_companies()["total"] == added
