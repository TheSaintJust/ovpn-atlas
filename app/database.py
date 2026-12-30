"""SQLite storage layer for OVPN Manager.

One row in `configurations` per distinct file content (SHA256).
`identity_state` tracks the current version per source/server identity,
which powers change detection (superseded) and missing detection.
Historical rows are never deleted by this layer.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import Config, now_iso

SCHEMA_VERSION = 2  # desktop programme schema (lifecycle/trust/history additions)

VALIDATION_STATUSES = ("valid", "warning", "invalid")
ARCHIVE_STATUSES = ("archived", "superseded", "missing")
SORTS = {"newest": "c.first_seen_at DESC, c.id DESC",
         "oldest": "c.first_seen_at ASC, c.id ASC",
         "provider": "LOWER(c.provider) ASC, c.filename ASC"}


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        self.init_schema()

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def init_schema(self):
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY,
                source_key TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                location TEXT DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                config_json TEXT DEFAULT '{}',
                last_checked_at TEXT,
                last_success_at TEXT,
                last_error TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS configurations (
                id INTEGER PRIMARY KEY,
                sha256 TEXT UNIQUE NOT NULL,
                filename TEXT NOT NULL,
                country_code TEXT DEFAULT '',
                country_name TEXT DEFAULT '',
                provider TEXT DEFAULT '',
                source_id INTEGER REFERENCES sources(id),
                source_name TEXT DEFAULT '',
                identity_key TEXT DEFAULT '',
                validation_status TEXT NOT NULL DEFAULT 'valid',
                validation_messages TEXT DEFAULT '[]',
                archive_status TEXT NOT NULL DEFAULT 'archived',
                archive_path TEXT DEFAULT '',
                library_path TEXT DEFAULT '',
                ping INTEGER DEFAULT 0,
                speed INTEGER DEFAULT 0,
                file_size INTEGER DEFAULT 0,
                supersedes_id INTEGER REFERENCES configurations(id),
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS identity_state (
                identity_key TEXT PRIMARY KEY,
                source_key TEXT NOT NULL,
                server_name TEXT DEFAULT '',
                current_config_id INTEGER REFERENCES configurations(id),
                status TEXT NOT NULL DEFAULT 'present',
                country_code TEXT DEFAULT '',
                country_name TEXT DEFAULT '',
                provider TEXT DEFAULT '',
                last_seen_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS config_sightings (
                id INTEGER PRIMARY KEY,
                config_id INTEGER NOT NULL REFERENCES configurations(id),
                source_id INTEGER REFERENCES sources(id),
                identity_key TEXT DEFAULT '',
                server_name TEXT DEFAULT '',
                seen_at TEXT NOT NULL,
                UNIQUE(config_id, source_id, identity_key)
            );
            CREATE TABLE IF NOT EXISTS collection_runs (
                id INTEGER PRIMARY KEY,
                job_type TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL DEFAULT 'running',
                stats_json TEXT DEFAULT '{}',
                error TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS exports (
                id INTEGER PRIMARY KEY,
                created_at TEXT NOT NULL,
                format TEXT NOT NULL,
                destination TEXT NOT NULL,
                item_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_cfg_country ON configurations(country_code);
            CREATE INDEX IF NOT EXISTS idx_cfg_provider ON configurations(provider);
            CREATE INDEX IF NOT EXISTS idx_cfg_source ON configurations(source_id);
            CREATE INDEX IF NOT EXISTS idx_cfg_validation ON configurations(validation_status);
            CREATE INDEX IF NOT EXISTS idx_cfg_archive ON configurations(archive_status);
            CREATE INDEX IF NOT EXISTS idx_cfg_identity ON configurations(identity_key);
            CREATE INDEX IF NOT EXISTS idx_cfg_first_seen ON configurations(first_seen_at);
            CREATE INDEX IF NOT EXISTS idx_sight_cfg ON config_sightings(config_id);
            CREATE INDEX IF NOT EXISTS idx_runs_started ON collection_runs(started_at);
            """
        )
        self.conn.commit()
        self.migrate()

    # -- migrations (ADR-006: additive only, backup before migrate) -------
    def _user_version(self):
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def migrate(self):
        current = self._user_version()
        if current >= SCHEMA_VERSION:
            return False
        has_data = self.conn.execute(
            "SELECT (SELECT COUNT(*) FROM configurations) + (SELECT COUNT(*) FROM sources)").fetchone()[0] > 0
        if has_data:
            backups = self.path.parent / "backups"
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            self.backup(backups / f"pre-migration-v{current}-{stamp}.db")
        self._migrate_to_v2()
        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.conn.commit()
        return True

    def _migrate_to_v2(self):
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(configurations)").fetchall()}
        additions = [
            ("lifecycle_state", "ALTER TABLE configurations ADD COLUMN lifecycle_state TEXT NOT NULL DEFAULT 'downloaded'"),
            ("trust_tier", "ALTER TABLE configurations ADD COLUMN trust_tier TEXT NOT NULL DEFAULT 'unknown'"),
            ("last_connection_at", "ALTER TABLE configurations ADD COLUMN last_connection_at TEXT"),
            ("connection_successes", "ALTER TABLE configurations ADD COLUMN connection_successes INTEGER NOT NULL DEFAULT 0"),
            ("connection_failures", "ALTER TABLE configurations ADD COLUMN connection_failures INTEGER NOT NULL DEFAULT 0"),
        ]
        with self.conn:
            for name, ddl in additions:
                if name not in cols:
                    self.conn.execute(ddl)
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS policy_confirmations (
                       id INTEGER PRIMARY KEY,
                       config_id INTEGER NOT NULL REFERENCES configurations(id),
                       sha256 TEXT NOT NULL,
                       decision TEXT NOT NULL,
                       note TEXT DEFAULT '',
                       acknowledged_at TEXT NOT NULL
                   )""")
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS connection_history (
                       id INTEGER PRIMARY KEY,
                       config_id INTEGER REFERENCES configurations(id),
                       identity_key TEXT DEFAULT '',
                       started_at TEXT,
                       ended_at TEXT,
                       outcome TEXT NOT NULL,
                       final_state TEXT DEFAULT '',
                       error TEXT DEFAULT '',
                       external_ip TEXT DEFAULT '',
                       assigned_ip TEXT DEFAULT ''
                   )""")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_cfg_lifecycle ON configurations(lifecycle_state)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_cfg_trust ON configurations(trust_tier)")
            # backfill pre-existing rows: valid/warning were validated by the collector; invalid stayed downloaded
            self.conn.execute(
                """UPDATE configurations SET lifecycle_state='validated'
                   WHERE lifecycle_state='downloaded' AND validation_status<>'invalid'""")

    # -- sources ---------------------------------------------------------
    def sync_sources(self, sources):
        now = now_iso()
        for s in sources:
            key = s.get("source_key") or s.get("name")
            if not key:
                continue
            loc = s.get("url") or s.get("path") or s.get("repo") or ""
            self.conn.execute(
                """INSERT INTO sources(source_key,name,type,location,enabled,config_json,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(source_key) DO UPDATE SET name=excluded.name,type=excluded.type,
                     location=excluded.location,enabled=excluded.enabled,config_json=excluded.config_json,
                     updated_at=excluded.updated_at""",
                (key, s.get("name", key), s.get("type", ""), str(loc),
                 1 if s.get("enabled", True) else 0, json.dumps(s), now, now))
        self.conn.commit()

    def list_sources(self):
        rows = self.conn.execute("SELECT * FROM sources ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def source_by_key(self, key):
        r = self.conn.execute("SELECT * FROM sources WHERE source_key=?", (key,)).fetchone()
        return dict(r) if r else None

    def set_source_enabled(self, key, enabled):
        self.conn.execute("UPDATE sources SET enabled=?, updated_at=? WHERE source_key=?",
                          (1 if enabled else 0, now_iso(), key))
        self.conn.commit()

    def mark_source_checked(self, key, success, error=""):
        now = now_iso()
        if success:
            self.conn.execute(
                "UPDATE sources SET last_checked_at=?, last_success_at=?, last_error='', updated_at=? WHERE source_key=?",
                (now, now, now, key))
        else:
            self.conn.execute(
                "UPDATE sources SET last_checked_at=?, last_error=?, updated_at=? WHERE source_key=?",
                (now, str(error)[:500], now, key))
        self.conn.commit()

    # -- runs ------------------------------------------------------------
    def start_run(self, job_type):
        cur = self.conn.execute(
            "INSERT INTO collection_runs(job_type,started_at,status) VALUES(?,?, 'running')",
            (job_type, now_iso()))
        self.conn.commit()
        return cur.lastrowid

    def finish_run(self, run_id, status, stats=None, error=""):
        self.conn.execute(
            "UPDATE collection_runs SET finished_at=?, status=?, stats_json=?, error=? WHERE id=?",
            (now_iso(), status, json.dumps(stats or {}), str(error)[:1000], run_id))
        self.conn.commit()

    def recover_interrupted_runs(self):
        rows = self.conn.execute(
            "SELECT id FROM collection_runs WHERE status='running'").fetchall()
        for r in rows:
            self.conn.execute(
                "UPDATE collection_runs SET finished_at=?, status='interrupted', error=? WHERE id=?",
                (now_iso(), "Recovered after interruption; last known good files untouched", r["id"]))
        self.conn.commit()
        return len(rows)

    def list_runs(self, limit=50):
        rows = self.conn.execute(
            "SELECT * FROM collection_runs ORDER BY started_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["stats"] = json.loads(d.pop("stats_json") or "{}")
            except Exception:
                d["stats"] = {}
            out.append(d)
        return out

    def last_run_at(self, job_types=None, statuses=("success", "partial")):
        q = "SELECT MAX(finished_at) AS t FROM collection_runs WHERE finished_at IS NOT NULL"
        params = []
        if job_types:
            q += " AND job_type IN (%s)" % ",".join("?" * len(job_types))
            params += list(job_types)
        if statuses:
            q += " AND status IN (%s)" % ",".join("?" * len(statuses))
            params += list(statuses)
        row = self.conn.execute(q, params).fetchone()
        return row["t"] if row else None

    # -- configurations --------------------------------------------------
    def get_by_hash(self, sha256):
        r = self.conn.execute("SELECT * FROM configurations WHERE sha256=?", (sha256,)).fetchone()
        return dict(r) if r else None

    def get_current_for_identity(self, identity_key):
        r = self.conn.execute(
            """SELECT c.* FROM identity_state i JOIN configurations c ON c.id=i.current_config_id
               WHERE i.identity_key=?""", (identity_key,)).fetchone()
        return dict(r) if r else None

    def _other_present_identity_points_to(self, config_id, exclude_identity):
        r = self.conn.execute(
            """SELECT COUNT(*) AS n FROM identity_state
               WHERE current_config_id=? AND status='present' AND identity_key<>?""",
            (config_id, exclude_identity)).fetchone()
        return r["n"] > 0

    def ingest(self, record, sighting):
        """Insert/update one collected file. Returns (config_id, outcome).

        outcome: new | duplicate | changed | reactivated
        record keys: sha256, filename, country_code, country_name, provider,
        source_key, source_name, identity_key, validation_status,
        validation_messages(list), archive_path, library_path, ping, speed, file_size
        sighting keys: source_key, identity_key, server_name
        """
        now = now_iso()
        sha = record["sha256"]
        identity_key = record.get("identity_key", "")
        src = self.source_by_key(record.get("source_key", "")) if record.get("source_key") else None
        source_id = src["id"] if src else None
        prev_current = self.get_current_for_identity(identity_key) if identity_key else None

        existing = self.get_by_hash(sha)
        if existing is None:
            lifecycle_value = record.get("lifecycle_state") or (
                "downloaded" if record.get("validation_status") == "invalid" else "validated")
            cur = self.conn.execute(
                """INSERT INTO configurations(sha256,filename,country_code,country_name,provider,source_id,
                   source_name,identity_key,validation_status,validation_messages,archive_status,
                   archive_path,library_path,ping,speed,file_size,supersedes_id,first_seen_at,last_seen_at,
                   created_at,updated_at,lifecycle_state)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sha, record.get("filename", ""), record.get("country_code", ""),
                 record.get("country_name", ""), record.get("provider", ""), source_id,
                 record.get("source_name", ""), identity_key,
                 record.get("validation_status", "valid"),
                 json.dumps(record.get("validation_messages", [])),
                 "archived", record.get("archive_path", ""), record.get("library_path", ""),
                 int(record.get("ping") or 0), int(record.get("speed") or 0),
                 int(record.get("file_size") or 0),
                 prev_current["id"] if prev_current else None, now, now, now, now, lifecycle_value))
            config_id = cur.lastrowid
            outcome = "changed" if prev_current else "new"
        else:
            config_id = existing["id"]
            outcome = "duplicate"
            # fill library/archive paths if the first sighting lacked them
            self.conn.execute(
                """UPDATE configurations SET last_seen_at=?, updated_at=?,
                   archive_path=CASE WHEN archive_path='' THEN ? ELSE archive_path END,
                   library_path=CASE WHEN library_path='' THEN ? ELSE library_path END
                   WHERE id=?""",
                (now, now, record.get("archive_path", ""), record.get("library_path", ""), config_id))
            if existing["archive_status"] in ("superseded", "missing") and identity_key:
                # content is current again for this identity (reactivation handled below)
                pass

        if sighting.get("source_key"):
            srow = self.source_by_key(sighting["source_key"])
            self.conn.execute(
                """INSERT INTO config_sightings(config_id,source_id,identity_key,server_name,seen_at)
                   VALUES(?,?,?,?,?) ON CONFLICT(config_id,source_id,identity_key)
                   DO UPDATE SET seen_at=excluded.seen_at, server_name=excluded.server_name""",
                (config_id, srow["id"] if srow else None, identity_key,
                 sighting.get("server_name", ""), now))

        if identity_key:
            if prev_current and prev_current["id"] != config_id:
                if not self._other_present_identity_points_to(prev_current["id"], identity_key):
                    self.conn.execute(
                        "UPDATE configurations SET archive_status='superseded', updated_at=? WHERE id=?",
                        (now, prev_current["id"]))
                if outcome == "duplicate":
                    outcome = "changed"
            self.conn.execute(
                """INSERT INTO identity_state(identity_key,source_key,server_name,current_config_id,
                   status,country_code,country_name,provider,last_seen_at)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(identity_key) DO UPDATE SET source_key=excluded.source_key,
                     server_name=excluded.server_name,current_config_id=excluded.current_config_id,
                     status='present',country_code=excluded.country_code,
                     country_name=excluded.country_name,provider=excluded.provider,
                     last_seen_at=excluded.last_seen_at""",
                (identity_key, record.get("source_key", ""), sighting.get("server_name", ""),
                 config_id, "present", record.get("country_code", ""), record.get("country_name", ""),
                 record.get("provider", ""), now))
            # current again -> archived (unless another identity superseded logic says otherwise)
            self.conn.execute(
                "UPDATE configurations SET archive_status='archived', updated_at=? WHERE id=? AND archive_status<>'archived'",
                (now, config_id))
        self.conn.commit()
        return config_id, outcome

    def touch_sighting(self, sha256, source_key, identity_key, server_name):
        """Update last-seen for an unchanged file without re-ingesting bytes."""
        existing = self.get_by_hash(sha256)
        if not existing:
            return False
        now = now_iso()
        config_id = existing["id"]
        srow = self.source_by_key(source_key) if source_key else None
        if srow:
            self.conn.execute(
                """INSERT INTO config_sightings(config_id,source_id,identity_key,server_name,seen_at)
                   VALUES(?,?,?,?,?) ON CONFLICT(config_id,source_id,identity_key)
                   DO UPDATE SET seen_at=excluded.seen_at, server_name=excluded.server_name""",
                (config_id, srow["id"], identity_key, server_name, now))
        self.conn.execute(
            "UPDATE configurations SET last_seen_at=?, updated_at=? WHERE id=?", (now, now, config_id))
        if identity_key:
            self.conn.execute(
                """UPDATE identity_state SET status='present', last_seen_at=?, current_config_id=?
                   WHERE identity_key=?""", (now, config_id, identity_key))
            self.conn.execute(
                "UPDATE configurations SET archive_status='archived', updated_at=? WHERE id=? AND archive_status='missing'",
                (now, config_id))
        self.conn.commit()
        return True

    def mark_missing_for_source(self, source_key, seen_identity_keys):
        """Flag identities of this source absent from the latest full listing."""
        seen = set(seen_identity_keys or [])
        rows = self.conn.execute(
            "SELECT identity_key,current_config_id FROM identity_state WHERE source_key=? AND status='present'",
            (source_key,)).fetchall()
        now = now_iso()
        newly_missing_configs = 0
        for r in rows:
            if r["identity_key"] in seen:
                continue
            self.conn.execute(
                "UPDATE identity_state SET status='missing', last_seen_at=? WHERE identity_key=?",
                (now, r["identity_key"]))
            cid = r["current_config_id"]
            if cid and not self._other_present_identity_points_to(cid, r["identity_key"]):
                cur = self.conn.execute(
                    "UPDATE configurations SET archive_status='missing', updated_at=? WHERE id=? AND archive_status='archived'",
                    (now, cid))
                newly_missing_configs += cur.rowcount
        self.conn.commit()
        return newly_missing_configs

    # -- search / stats ----------------------------------------------------
    def search_configs(self, country="", provider="", source="", query="",
                       validation_status="", archive_status="",
                       date_from="", date_to="", sort="newest", limit=50, offset=0):
        where, params = [], []
        if country:
            where.append("(c.country_code=? OR c.country_name=?)")
            params += [country, country]
        if provider:
            where.append("c.provider LIKE ?")
            params.append(f"%{provider}%")
        if source:
            where.append("(s.source_key=? OR s.name LIKE ? OR c.source_name LIKE ?)")
            params += [source, f"%{source}%", f"%{source}%"]
        if query:
            where.append("(c.filename LIKE ? OR c.sha256 LIKE ?)")
            params += [f"%{query}%", f"%{query}%"]
        if validation_status:
            where.append("c.validation_status=?")
            params.append(validation_status)
        if archive_status:
            where.append("c.archive_status=?")
            params.append(archive_status)
        if date_from:
            where.append("c.first_seen_at>=?")
            params.append(date_from)
        if date_to:
            where.append("c.first_seen_at<=?")
            params.append(date_to)
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        base = f"FROM configurations c LEFT JOIN sources s ON s.id=c.source_id"
        total = self.conn.execute(f"SELECT COUNT(*) AS n {base}{wsql}", params).fetchone()["n"]
        order = SORTS.get(sort, SORTS["newest"])
        rows = self.conn.execute(
            f"""SELECT c.*, s.source_key AS joined_source_key, s.name AS joined_source_name
                {base}{wsql} ORDER BY {order} LIMIT ? OFFSET ?""",
            params + [int(limit), int(offset)]).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["validation_messages"] = json.loads(d.get("validation_messages") or "[]")
            except Exception:
                d["validation_messages"] = []
            out.append(d)
        return out, total

    def search_profiles(self, country_codes=(), providers=(), source_keys=(), text="",
                        validation_status="", archive_status="", lifecycle="",
                        sort="newest", limit=50, offset=0):
        """Multi-value profile search for ServerQueryService (CONTRACTS §8)."""
        where, params = [], []
        codes = [str(c).upper() for c in (country_codes or []) if str(c).strip()]
        if codes:
            where.append("c.country_code IN (%s)" % ",".join("?" * len(codes)))
            params += codes
        provs = [str(p) for p in (providers or []) if str(p).strip()]
        if provs:
            where.append("c.provider IN (%s)" % ",".join("?" * len(provs)))
            params += provs
        srcs = [str(s) for s in (source_keys or []) if str(s).strip()]
        if srcs:
            where.append("(s.source_key IN (%s) OR c.source_name IN (%s))"
                         % (",".join("?" * len(srcs)), ",".join("?" * len(srcs))))
            params += srcs + srcs
        if text:
            where.append("(c.filename LIKE ? OR c.sha256 LIKE ? OR c.identity_key LIKE ?)")
            params += [f"%{text}%"] * 3
        if validation_status:
            where.append("c.validation_status=?")
            params.append(validation_status)
        if archive_status:
            where.append("c.archive_status=?")
            params.append(archive_status)
        if lifecycle:
            where.append("c.lifecycle_state=?")
            params.append(lifecycle)
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        base = "FROM configurations c LEFT JOIN sources s ON s.id=c.source_id"
        total = self.conn.execute(f"SELECT COUNT(*) AS n {base}{wsql}", params).fetchone()["n"]
        orders = dict(SORTS)
        orders["ranked"] = ("CASE WHEN c.ping>0 THEN 0 ELSE 1 END, c.ping ASC, "
                            "c.speed DESC, c.last_seen_at DESC, c.id DESC")
        order = orders.get(sort, SORTS["newest"])
        rows = self.conn.execute(
            f"""SELECT c.*, s.source_key AS joined_source_key, s.name AS joined_source_name
                {base}{wsql} ORDER BY {order} LIMIT ? OFFSET ?""",
            params + [int(limit), int(offset)]).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["validation_messages"] = json.loads(d.get("validation_messages") or "[]")
            except Exception:
                d["validation_messages"] = []
            out.append(d)
        return out, total

    def get_configs_by_ids(self, ids):
        ids = [int(i) for i in (ids or [])]
        if not ids:
            return []
        q = ("SELECT c.*, s.source_key AS joined_source_key, s.name AS joined_source_name "
             "FROM configurations c LEFT JOIN sources s ON s.id=c.source_id "
             "WHERE c.id IN (%s)") % ",".join("?" * len(ids))
        rows = self.conn.execute(q, ids).fetchall()
        by_id = {}
        for r in rows:
            d = dict(r)
            try:
                d["validation_messages"] = json.loads(d.get("validation_messages") or "[]")
            except Exception:
                d["validation_messages"] = []
            by_id[d["id"]] = d
        return [by_id[i] for i in ids if i in by_id]

    def distinct_filter_values(self):
        def vals(sql):
            return [r[0] for r in self.conn.execute(sql).fetchall() if r[0] not in (None, "")]
        return {
            "countries": vals("SELECT DISTINCT country_code FROM configurations WHERE country_code<>'' ORDER BY 1"),
            "providers": vals("SELECT DISTINCT provider FROM configurations WHERE provider<>'' ORDER BY 1"),
            "sources": vals("SELECT DISTINCT source_key FROM sources ORDER BY 1"),
        }

    def stats(self):
        def one(sql, p=()):
            return self.conn.execute(sql, p).fetchone()[0]
        return {
            "total": one("SELECT COUNT(*) FROM configurations"),
            "active": one("SELECT COUNT(*) FROM configurations WHERE archive_status='archived'"),
            "missing": one("SELECT COUNT(*) FROM configurations WHERE archive_status='missing'"),
            "superseded": one("SELECT COUNT(*) FROM configurations WHERE archive_status='superseded'"),
            "invalid": one("SELECT COUNT(*) FROM configurations WHERE validation_status='invalid'"),
            "warning": one("SELECT COUNT(*) FROM configurations WHERE validation_status='warning'"),
            "new_last_7d": one(
                "SELECT COUNT(*) FROM configurations WHERE first_seen_at>=datetime('now','-7 days')"),
            "duplicates": one(
                "SELECT COUNT(*) FROM (SELECT config_id FROM config_sightings GROUP BY config_id HAVING COUNT(*)>1)"),
            "duplicate_sightings": one(
                "SELECT COALESCE(SUM(n-1),0) FROM (SELECT COUNT(*) AS n FROM config_sightings GROUP BY config_id)"),
            "enabled_sources": one("SELECT COUNT(*) FROM sources WHERE enabled=1"),
            "total_sources": one("SELECT COUNT(*) FROM sources"),
            "countries": one("SELECT COUNT(DISTINCT country_code) FROM configurations WHERE country_code<>''"),
            "unknown_country": one("SELECT COUNT(*) FROM configurations WHERE country_code=''"),
            "last_successful_update": self.last_run_at(
                statuses=("success", "partial")),
        }

    def by_country(self):
        rows = self.conn.execute(
            """SELECT COALESCE(NULLIF(country_name,''),country_code,'Unknown') AS label, COUNT(*) AS n
               FROM configurations GROUP BY label ORDER BY n DESC""").fetchall()
        return {r["label"]: r["n"] for r in rows}

    def by_provider(self):
        rows = self.conn.execute(
            "SELECT COALESCE(NULLIF(provider,''),'Unknown') AS label, COUNT(*) AS n "
            "FROM configurations GROUP BY label ORDER BY n DESC").fetchall()
        return {r["label"]: r["n"] for r in rows}

    def duplicate_report(self):
        rows = self.conn.execute(
            """SELECT c.id,c.sha256,c.filename,c.country_code,c.provider,c.validation_status,
                      COUNT(sg.id) AS sightings
               FROM configurations c JOIN config_sightings sg ON sg.config_id=c.id
               GROUP BY c.id HAVING COUNT(sg.id)>1 ORDER BY sightings DESC, c.filename""").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            srcs = self.conn.execute(
                """SELECT sg.server_name, s.source_key, sg.seen_at FROM config_sightings sg
                   LEFT JOIN sources s ON s.id=sg.source_id WHERE sg.config_id=? ORDER BY sg.seen_at""",
                (d["id"],)).fetchall()
            d["sightings_detail"] = [dict(x) for x in srcs]
            out.append(d)
        return out

    def record_export(self, fmt, destination, item_count):
        self.conn.execute(
            "INSERT INTO exports(created_at,format,destination,item_count) VALUES(?,?,?,?)",
            (now_iso(), fmt, str(destination), int(item_count)))
        self.conn.commit()

    def list_exports(self, limit=50):
        rows = self.conn.execute(
            "SELECT * FROM exports ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def integrity_check(self):
        row = self.conn.execute("PRAGMA integrity_check").fetchone()
        return row[0] if row else "unknown"

    def backup(self, destination):
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest_conn = sqlite3.connect(str(dest))
        try:
            self.conn.backup(dest_conn)
        finally:
            dest_conn.close()
        return dest


def init_db(config=None):
    cfg = config or Config()
    db = Database(cfg.paths.db_file)
    return db


if __name__ == "__main__":
    import sys
    cfg = Config()
    db = Database(cfg.paths.db_file)
    print(f"Database initialised: {cfg.paths.db_file}")
    print(f"Integrity: {db.integrity_check()}")
    db.close()
    raise SystemExit(0 if len(sys.argv) < 3 or sys.argv[1] == "init" else 2)
