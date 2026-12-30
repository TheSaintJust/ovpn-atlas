from test_database import _record, _sighting

from app.core.models import ProfileState
from app.core.service_registry import create_services
from app.database import Database


def _seed(project):
    db = Database(project.paths.db_file)
    db.sync_sources([{"name": "Local", "source_key": "local-import", "type": "local_directory", "enabled": True}])
    db.ingest(_record("a" * 64, "local-import:jp.ovpn", filename="jp.ovpn", country="JP", provider="Zeta"),
              _sighting("local-import", "local-import:jp.ovpn", "jp.ovpn"))
    db.ingest(_record("b" * 64, "local-import:us.ovpn", filename="us.ovpn", country="US", provider="Alpha"),
              _sighting("local-import", "local-import:us.ovpn", "us.ovpn"))
    db.ingest(_record("c" * 64, "local-import:de.ovpn", filename="de.ovpn", country="US", provider="Alpha",
                      validation="invalid"),
              _sighting("local-import", "local-import:de.ovpn", "de.ovpn"))
    return create_services(project, db)


def test_multi_country_and_provider_filter(project):
    svc = _seed(project)
    rows, total = svc.servers.search(country_codes=["JP", "US"])
    assert total == 3 and {r.country_code for r in rows} == {"JP", "US"}
    rows, total = svc.servers.search(country_codes=["JP", "US"], providers=["Alpha"])
    assert total == 2 and all(r.provider == "Alpha" for r in rows)
    rows, total = svc.servers.search(lifecycle=ProfileState.VALIDATED)
    assert total == 2  # the invalid one stays DOWNLOADED
    rows, total = svc.servers.search(text="jp.ovpn")
    assert total == 1 and rows[0].filename == "jp.ovpn" and rows[0].lifecycle is ProfileState.VALIDATED
    svc.close()


def test_ranked_sort_prefers_low_ping(project):
    svc = _seed(project)
    # _record uses ping=10 for all; bump one record's ping manually
    svc.db.conn.execute("UPDATE configurations SET ping=5 WHERE filename='us.ovpn'")
    svc.db.conn.execute("UPDATE configurations SET ping=7 WHERE filename='jp.ovpn'")
    svc.db.conn.execute("UPDATE configurations SET ping=99 WHERE filename='de.ovpn'")
    svc.db.conn.commit()
    rows, total = svc.servers.search(sort="ranked", limit=2)
    assert [r.filename for r in rows] == ["us.ovpn", "jp.ovpn"]
    svc.close()
