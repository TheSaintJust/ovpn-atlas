"""Incremental collection engine.

Per source: list entries (conditionally when possible) -> download only
new/changed files -> validate -> deduplicate by SHA256 -> archive the
original bytes -> file a library copy -> record in SQLite. Local source
files are only read. Historical files/records are never deleted.
"""
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

from app import source_manager
from app.categorizer import categorize, sanitize_component
from app.config import now_iso
from app.deduplicator import archive_filename, collision_safe_name, sha256_bytes, sha256_file
from app.source_manager import HttpClient
from app.validator import validate_bytes

log = logging.getLogger("ovpn.collector")


class CollectorLocked(RuntimeError):
    pass


class CollectorLock:
    """Single-instance lock file with stale-lock recovery (interrupted runs)."""

    STALE_SEC = 2 * 3600

    def __init__(self, paths):
        self.file = Path(paths.lock_file)
        self.acquired = False

    def acquire(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        if self.file.exists():
            try:
                info = json.loads(self.file.read_text(encoding="utf-8"))
                age = time.time() - float(info.get("started_epoch", 0))
                if age < self.STALE_SEC:
                    raise CollectorLocked(
                        f"Another collection is running (pid {info.get('pid')}, "
                        f"started {info.get('started_at')}). It will release the lock when done.")
            except CollectorLocked:
                raise
            except Exception:
                pass  # unreadable lock: treat as stale
            self.file.unlink(missing_ok=True)
        fd = os.open(str(self.file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "started_at": now_iso(), "started_epoch": time.time()}, f)
        self.acquired = True
        return self

    def release(self):
        if self.acquired:
            self.file.unlink(missing_ok=True)
            self.acquired = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *a):
        self.release()


class CollectionEngine:
    def __init__(self, config, db, progress_cb=None, http=None):
        self.cfg = config
        self.db = db
        self.progress_cb = progress_cb
        self.http = http or HttpClient(
            timeout_sec=int(config.get("http.timeout_sec", 30)),
            max_retries=int(config.get("http.max_retries", 3)),
            backoff_base_sec=float(config.get("http.backoff_base_sec", 1.0)))

    # -- helpers ---------------------------------------------------------
    def _progress(self, **kw):
        if self.progress_cb:
            try:
                self.progress_cb(kw)
            except Exception:
                pass

    def _manifest_path(self, source_key):
        return self.cfg.paths.manifests_dir / f"{sanitize_component(source_key, 'source')}.json"

    def _load_manifest(self, source_key):
        p = self._manifest_path(source_key)
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.setdefault("entries", {})
                    return data
            except Exception:
                pass
        return {"entries": {}}

    def _save_manifest(self, source_key, manifest):
        p = self._manifest_path(source_key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        tmp.replace(p)

    def _backup_db(self):
        keep = int(self.cfg.get("retention.db_backups", 10) or 0)
        if keep <= 0:
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = self.cfg.paths.backups_dir / f"ovpn-{stamp}.db"
        try:
            self.db.backup(dest)
            backups = sorted(self.cfg.paths.backups_dir.glob("ovpn-*.db"))
            for old in backups[:-keep]:
                old.unlink(missing_ok=True)
            return dest
        except Exception as e:
            log.warning("Database backup failed: %s", e)
            return None

    def _store_bytes(self, target: Path, data: bytes):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

    def _store_archive(self, source_key, filename, data, sha):
        directory = self.cfg.paths.archive_dir / sanitize_component(source_key, "source")
        directory.mkdir(parents=True, exist_ok=True)
        name = archive_filename(filename, sha)
        target = directory / name
        if target.exists():
            if sha256_file(target) == sha:
                return target.relative_to(self.cfg.paths.root).as_posix()
            name = f"{target.stem}.{sha[:16]}.ovpn"
            target = directory / name
            if target.exists() and sha256_file(target) == sha:
                return target.relative_to(self.cfg.paths.root).as_posix()
        self._store_bytes(target, data)
        return target.relative_to(self.cfg.paths.root).as_posix()

    def _store_library(self, category, data, sha):
        target = self.cfg.paths.configurations_dir / category.library_relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if sha256_file(target) == sha:
                return target.relative_to(self.cfg.paths.root).as_posix()
            name = collision_safe_name(target.name, sha, lambda n: (target.parent / n).exists())
            target = target.parent / name
            if target.exists() and sha256_file(target) == sha:
                return target.relative_to(self.cfg.paths.root).as_posix()
        self._store_bytes(target, data)
        return target.relative_to(self.cfg.paths.root).as_posix()

    # -- main entry --------------------------------------------------------
    def collect(self, job_type="incremental", force=False, source_keys=None):
        recovered = self.db.recover_interrupted_runs()
        if recovered:
            log.warning("Recovered %d interrupted run(s)", recovered)
        self._backup_db()
        with CollectorLock(self.cfg.paths):
            run_id = self.db.start_run(job_type)
            stats = {"run_id": run_id, "job_type": job_type, "recovered_runs": recovered,
                     "fetched": 0, "downloaded": 0, "new": 0, "changed": 0, "duplicate": 0,
                     "unchanged": 0, "invalid": 0, "missing": 0, "entry_errors": 0,
                     "source_errors": [], "config_problems": [], "not_modified_sources": 0}
            try:
                sources, problems = source_manager.load_sources(self.cfg.paths)
                stats["config_problems"] = problems
                for p in problems:
                    log.warning(p)
                self.db.sync_sources(sources)
                selected = [s for s in sources if s.get("enabled", True)]
                if source_keys:
                    selected = [s for s in selected if s["source_key"] in set(source_keys)]
                limits = {
                    "max_zip_mb": int(self.cfg.get("safety.max_zip_mb", 50)),
                    "max_zip_entries": int(self.cfg.get("safety.max_zip_entries", 5000)),
                }
                max_bytes = int(self.cfg.get("safety.max_file_mb", 2)) * 1024 * 1024

                for src in selected:
                    skey = src["source_key"]
                    manifest = self._load_manifest(skey)
                    try:
                        adapter = source_manager.load_adapter(src, self.http, self.cfg.paths.root, limits)
                        fetched = adapter.fetch_entries(manifest, force=force)
                    except Exception as e:
                        log.error("Source %s failed: %s", skey, e)
                        stats["source_errors"].append(f"{skey}: {e}")
                        self.db.mark_source_checked(skey, False, str(e))
                        continue
                    for w in fetched.warnings or []:
                        log.warning("[%s] %s", skey, w)
                    if fetched.etag:
                        manifest["etag"] = fetched.etag
                    if fetched.last_modified:
                        manifest["last_modified"] = fetched.last_modified
                    manifest["last_checked_at"] = now_iso()
                    if fetched.not_modified:
                        stats["not_modified_sources"] += 1
                        self._save_manifest(skey, manifest)
                        self.db.mark_source_checked(skey, True)
                        self._progress(source=skey, event="not_modified")
                        continue

                    stats["fetched"] += len(fetched.entries)
                    seen_identities = set()
                    for entry in fetched.entries:
                        identity_key = f"{skey}:{entry.identity}"
                        seen_identities.add(identity_key)
                        manifest_entry = (manifest.get("entries") or {}).get(entry.identity) or {}
                        self._progress(source=skey, identity=entry.identity, event="entry")

                        # unchanged by upfront hash (VPNGate inline configs)
                        if (not force and entry.content_sha256 and manifest_entry.get("sha256") == entry.content_sha256
                                and self.db.touch_sighting(entry.content_sha256, skey, identity_key, entry.identity)):
                            stats["unchanged"] += 1
                            continue
                        try:
                            downloaded = adapter.download(entry, manifest_entry)
                        except Exception as e:
                            log.warning("Entry %s from %s failed: %s", entry.identity, skey, e)
                            stats["entry_errors"] += 1
                            continue
                        if downloaded is None:  # 304 per-entry
                            old_sha = manifest_entry.get("sha256", "")
                            if old_sha and self.db.touch_sighting(old_sha, skey, identity_key, entry.identity):
                                stats["unchanged"] += 1
                            continue
                        data = downloaded.data
                        if data is None:
                            stats["entry_errors"] += 1
                            continue
                        stats["downloaded"] += 1
                        if len(data) > max_bytes:
                            log.warning("Entry %s exceeds max file size, skipped", entry.identity)
                            stats["entry_errors"] += 1
                            continue
                        validation = validate_bytes(
                            data, entry.filename,
                            sibling_files=set(entry.download_ref.get("siblings") or []),
                            max_bytes=max_bytes)
                        sha = sha256_bytes(data)
                        if (not force and manifest_entry.get("sha256") == sha
                                and self.db.touch_sighting(sha, skey, identity_key, entry.identity)):
                            stats["unchanged"] += 1
                            continue

                        category = categorize(
                            {"country_code": entry.country_code, "country_name": entry.country_name,
                             "provider": entry.provider},
                            src, entry.filename)
                        existing = self.db.get_by_hash(sha)
                        if existing and existing.get("archive_path") and (self.cfg.paths.root / existing["archive_path"]).exists():
                            archive_rel = existing["archive_path"]
                        else:
                            archive_rel = self._store_archive(skey, entry.filename, data, sha)
                        if validation.status == "invalid":
                            stats["invalid"] += 1
                            library_rel = existing.get("library_path", "") if existing else ""
                        elif existing and existing.get("library_path") and (self.cfg.paths.root / existing["library_path"]).exists():
                            library_rel = existing["library_path"]
                        else:
                            library_rel = self._store_library(category, data, sha)

                        record = {
                            "sha256": sha, "filename": entry.filename,
                            "country_code": category.country_code, "country_name": category.country_name,
                            "provider": category.provider, "source_key": skey,
                            "source_name": src.get("name", skey), "identity_key": identity_key,
                            "validation_status": validation.status,
                            "validation_messages": validation.messages,
                            "archive_path": archive_rel, "library_path": library_rel,
                            "ping": entry.ping, "speed": entry.speed, "file_size": len(data),
                        }
                        sighting = {"source_key": skey, "identity_key": identity_key,
                                    "server_name": entry.identity}
                        _cid, outcome = self.db.ingest(record, sighting)
                        stats[outcome] = stats.get(outcome, 0) + 1
                        manifest.setdefault("entries", {})[entry.identity] = {
                            "sha256": sha, "etag": downloaded.etag or manifest_entry.get("etag", ""),
                            "last_modified": downloaded.last_modified or manifest_entry.get("last_modified", "")}
                        self._progress(source=skey, identity=entry.identity, event=outcome)

                    # full listing received -> identities not seen are missing (files kept)
                    stats["missing"] += self.db.mark_missing_for_source(skey, seen_identities)
                    # prune manifest to seen identities so reappearing files re-download/check
                    manifest["entries"] = {
                        k: v for k, v in (manifest.get("entries") or {}).items()
                        if f"{skey}:{k}" in seen_identities}
                    self._save_manifest(skey, manifest)
                    self.db.mark_source_checked(skey, True)

                status = "partial" if (stats["source_errors"] or stats["entry_errors"]) else "success"
                self.db.finish_run(run_id, status, stats)
                stats["status"] = status
                self._progress(event="done", **{k: stats[k] for k in
                                                 ("new", "changed", "duplicate", "unchanged", "invalid", "missing")})
                return stats
            except Exception as e:
                log.exception("Collection failed")
                self.db.finish_run(run_id, "failed", stats, error=str(e))
                raise
