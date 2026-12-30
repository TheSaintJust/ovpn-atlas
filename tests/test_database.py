from app.database import Database


def _record(sha, identity, filename="x.ovpn", country="JP", provider="Op",
            validation="valid", source="local-import"):
    return {
        "sha256": sha, "filename": filename, "country_code": country,
        "country_name": "Japan" if country == "JP" else "United States",
        "provider": provider, "source_key": source, "source_name": "Local",
        "identity_key": identity, "validation_status": validation,
        "validation_messages": [], "archive_path": f"archive/{sha[:6]}.ovpn",
        "library_path": "", "ping": 10, "speed": 100, "file_size": 10,
    }


def _sighting(source, identity, server):
    return {"source_key": source, "identity_key": identity, "server_name": server}


def test_persistence_across_reopen(project):
    db = Database(project.paths.db_file)
    db.sync_sources([{"name": "Local", "source_key": "local-import", "type": "local_directory", "enabled": True}])
    cid, outcome = db.ingest(_record("a" * 64, "local-import:x.ovpn"),
                             _sighting("local-import", "local-import:x.ovpn", "x.ovpn"))
    assert outcome == "new" and cid
    db.close()
    db2 = Database(project.paths.db_file)
    rows, total = db2.search_configs(query="x.ovpn")
    assert total == 1 and rows[0]["sha256"] == "a" * 64
    db2.close()


def test_search_filters_and_sort(project):
    db = Database(project.paths.db_file)
    db.sync_sources([{"name": "Local", "source_key": "local-import", "type": "local_directory", "enabled": True}])
    db.ingest(_record("a" * 64, "local-import:a.ovpn", filename="a.ovpn", provider="Zeta"),
              _sighting("local-import", "local-import:a.ovpn", "a.ovpn"))
    db.ingest(_record("b" * 64, "local-import:b.ovpn", filename="b.ovpn", country="US",
                      provider="Alpha", validation="invalid"),
              _sighting("local-import", "local-import:b.ovpn", "b.ovpn"))
    assert db.search_configs(country="US")[1] == 1
    assert db.search_configs(provider="Zeta")[1] == 1
    assert db.search_configs(validation_status="invalid")[1] == 1
    assert db.search_configs(query="a.ovpn")[1] == 1
    rows, _ = db.search_configs(sort="provider")
    assert [r["provider"] for r in rows] == ["Alpha", "Zeta"]
    stats = db.stats()
    assert stats["total"] == 2 and stats["invalid"] == 1 and stats["unknown_country"] == 0
    db.close()


def test_changed_supersedes_and_missing_flags(project):
    db = Database(project.paths.db_file)
    db.sync_sources([{"name": "Local", "source_key": "local-import", "type": "local_directory", "enabled": True}])
    ident = "local-import:server.ovpn"
    _id1, out1 = db.ingest(_record("c" * 64, ident), _sighting("local-import", ident, "server.ovpn"))
    _id2, out2 = db.ingest(_record("d" * 64, ident), _sighting("local-import", ident, "server.ovpn"))
    assert out1 == "new" and out2 == "changed"
    old = db.get_by_hash("c" * 64)
    assert old["archive_status"] == "superseded" and old["supersedes_id"] is None
    current = db.get_current_for_identity(ident)
    assert current["sha256"] == "d" * 64 and current["supersedes_id"] == old["id"]
    # mark missing: identity disappears from listing
    n = db.mark_missing_for_source("local-import", seen_identity_keys=set())
    assert n == 1
    gone = db.get_by_hash("d" * 64)
    assert gone["archive_status"] == "missing"
    # duplicate sighting from same hash does not create a new row
    _id3, out3 = db.ingest(_record("d" * 64, ident), _sighting("local-import", ident, "server.ovpn"))
    assert out3 == "duplicate"
    assert db.search_configs()[1] == 2
    db.close()
