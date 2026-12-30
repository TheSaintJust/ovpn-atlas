import sqlite3

from app.database import SCHEMA_VERSION, Database

OLD_SCHEMA = """
CREATE TABLE sources (id INTEGER PRIMARY KEY, source_key TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  type TEXT NOT NULL, location TEXT DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1,
  config_json TEXT DEFAULT '{}', last_checked_at TEXT, last_success_at TEXT, last_error TEXT DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE configurations (id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, filename TEXT NOT NULL,
  country_code TEXT DEFAULT '', country_name TEXT DEFAULT '', provider TEXT DEFAULT '',
  source_id INTEGER, source_name TEXT DEFAULT '', identity_key TEXT DEFAULT '',
  validation_status TEXT NOT NULL DEFAULT 'valid', validation_messages TEXT DEFAULT '[]',
  archive_status TEXT NOT NULL DEFAULT 'archived', archive_path TEXT DEFAULT '', library_path TEXT DEFAULT '',
  ping INTEGER DEFAULT 0, speed INTEGER DEFAULT 0, file_size INTEGER DEFAULT 0, supersedes_id INTEGER,
  first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
"""


def _make_old_db(path):
    conn = sqlite3.connect(str(path))
    conn.executescript(OLD_SCHEMA)
    now = "2026-01-01T00:00:00Z"
    conn.execute("INSERT INTO sources(source_key,name,type,enabled,created_at,updated_at) VALUES('s','S','local_directory',1,?,?)", (now, now))
    conn.execute(
        "INSERT INTO configurations(sha256,filename,validation_status,first_seen_at,last_seen_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
        ("a" * 64, "good.ovpn", "valid", now, now, now, now))
    conn.execute(
        "INSERT INTO configurations(sha256,filename,validation_status,first_seen_at,last_seen_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
        ("b" * 64, "bad.ovpn", "invalid", now, now, now, now))
    conn.commit()
    conn.close()


def test_v1_to_v2_migration_preserves_data_and_backs_up(tmp_path):
    db_path = tmp_path / "database" / "ovpn.db"
    db_path.parent.mkdir(parents=True)
    _make_old_db(db_path)
    db = Database(db_path)
    assert db._user_version() == SCHEMA_VERSION == 2
    good = db.get_by_hash("a" * 64)
    bad = db.get_by_hash("b" * 64)
    assert good["lifecycle_state"] == "validated"
    assert bad["lifecycle_state"] == "downloaded"
    assert good["trust_tier"] == "unknown" and good["connection_successes"] == 0
    backups = list((tmp_path / "database" / "backups").glob("pre-migration-v0-*.db"))
    assert len(backups) == 1
    # idempotent: a second migrate() is a no-op
    assert db.migrate() is False
    db.close()


def test_fresh_database_is_current_version(project):
    db = Database(project.paths.db_file)
    assert db._user_version() == SCHEMA_VERSION
    cols = {r[1] for r in db.conn.execute("PRAGMA table_info(configurations)").fetchall()}
    assert {"lifecycle_state", "trust_tier", "last_connection_at",
            "connection_successes", "connection_failures"} <= cols
    tables = {r[0] for r in db.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"policy_confirmations", "connection_history"} <= tables
    db.close()
