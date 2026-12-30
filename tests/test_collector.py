import hashlib

import pytest

from conftest import VALID_CFG, write_source_files
from app.collector import CollectionEngine, CollectorLock, CollectorLocked
from app.database import Database
from app.deduplicator import sha256_bytes


def _engine(project):
    db = Database(project.paths.db_file)
    return project, db, CollectionEngine(project, db)


def _set_local_source(project):
    from app.source_manager import load_sources, save_sources
    sources, _ = load_sources(project.paths)
    sources = [s for s in sources if s["source_key"] != "vpngate"]
    save_sources(project.paths, sources)


def test_collect_local_dedupes_and_preserves_originals(project):
    _set_local_source(project)
    cfg2 = VALID_CFG.replace("203.0.113.10 1194", "203.0.113.20 1194")
    hashes = write_source_files(project, {
        "one.ovpn": VALID_CFG,
        "copy-of-one.ovpn": VALID_CFG,   # exact duplicate content
        "two.ovpn": cfg2,
        "bad.ovpn": "client\ndev tun\n",  # invalid: no remote
    })
    _cfg, db, engine = _engine(project)
    stats = engine.collect()
    # new counts every newly archived config row, including the invalid one
    assert stats["new"] == 3 and stats["duplicate"] == 1 and stats["invalid"] == 1, stats
    assert db.stats()["total"] == 3
    assert db.stats()["invalid"] == 1
    dup = db.duplicate_report()
    assert len(dup) == 1 and dup[0]["sightings"] == 2
    # archive holds every distinct content; library holds valid ones only
    archive_files = list(project.paths.archive_dir.rglob("*.ovpn"))
    library_files = list(project.paths.configurations_dir.rglob("*.ovpn"))
    assert len(archive_files) == 3 and len(library_files) == 2
    # user's source files are byte-identical afterwards (copied, never moved/modified)
    for rel, before in hashes.items():
        now = hashlib.sha256((project.paths.root / "import_local" / rel).read_bytes()).hexdigest()
        assert now == before
    db.close()


def test_second_collect_is_unchanged(project):
    _set_local_source(project)
    write_source_files(project, {"one.ovpn": VALID_CFG})
    _cfg, db, engine = _engine(project)
    engine.collect()
    stats = engine.collect()
    assert stats["new"] == 0 and stats["unchanged"] == 1, stats
    assert db.stats()["total"] == 1
    db.close()


def test_changed_and_missing_detection(project):
    _set_local_source(project)
    write_source_files(project, {"one.ovpn": VALID_CFG, "two.ovpn": VALID_CFG.replace("1194", "1195")})
    _cfg, db, engine = _engine(project)
    engine.collect()

    changed = VALID_CFG.replace("203.0.113.10", "203.0.113.99")
    (project.paths.root / "import_local" / "one.ovpn").write_bytes(changed.encode("utf-8"))
    (project.paths.root / "import_local" / "two.ovpn").unlink()
    stats = engine.collect()
    assert stats["changed"] == 1 and stats["missing"] == 1, stats

    old = db.get_by_hash(sha256_bytes(VALID_CFG.encode()))
    assert old["archive_status"] == "superseded"
    current = db.get_current_for_identity("local-import:one.ovpn")
    assert current["sha256"] == sha256_bytes(changed.encode())
    assert current["supersedes_id"] == old["id"]
    gone = db.get_by_hash(sha256_bytes(VALID_CFG.replace("1194", "1195").encode()))
    assert gone["archive_status"] == "missing"
    # missing file's bytes are still preserved in the archive
    assert (project.paths.root / gone["archive_path"]).exists()
    db.close()


def test_collector_lock_blocks_overlap(project):
    _set_local_source(project)
    write_source_files(project, {"one.ovpn": VALID_CFG})
    _cfg, db, engine = _engine(project)
    lock = CollectorLock(project.paths).acquire()
    try:
        with pytest.raises(CollectorLocked):
            engine.collect()
    finally:
        lock.release()
    db.close()


def test_interrupted_run_is_recovered(project):
    _set_local_source(project)
    write_source_files(project, {"one.ovpn": VALID_CFG})
    _cfg, db, engine = _engine(project)
    stuck_id = db.start_run("incremental")  # simulate a crash mid-run: never finished
    stats = engine.collect()
    assert stats["recovered_runs"] == 1
    runs = {r["id"]: r for r in db.list_runs()}
    assert runs[stuck_id]["status"] == "interrupted"
    assert stats["new"] == 1
    db.close()
