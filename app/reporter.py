"""Reports, exports of metadata, cleanup, and dashboard statistics helpers.

Reports contain metadata only — never configuration contents, keys, or
credentials.
"""
import csv
import io
import json
import logging
import time
from datetime import datetime
from pathlib import Path

from app.config import now_iso

log = logging.getLogger("ovpn.reporter")

METADATA_FIELDS = ["id", "filename", "country_code", "country_name", "provider",
                   "source_name", "identity_key", "sha256", "validation_status",
                   "validation_messages", "archive_status", "archive_path",
                   "library_path", "ping", "speed", "file_size",
                   "first_seen_at", "last_seen_at"]


def prune_old_files(directory, days, patterns=("*.log", "*.md", "*.tmp")):
    directory = Path(directory)
    if not directory.exists() or days <= 0:
        return 0
    cutoff = time.time() - int(days) * 86400
    removed = 0
    for pat in patterns:
        for p in directory.glob(pat):
            try:
                if p.is_file() and p.stat().st_mtime < cutoff:
                    p.unlink()
                    removed += 1
            except Exception:
                pass
    return removed


def prune_backups(backups_dir, keep):
    backups_dir = Path(backups_dir)
    if keep <= 0 or not backups_dir.exists():
        return 0
    files = sorted(backups_dir.glob("ovpn-*.db"))
    removed = 0
    for old in files[:-keep] if len(files) > keep else []:
        try:
            old.unlink()
            removed += 1
        except Exception:
            pass
    return removed


def metadata_rows(configs):
    rows = []
    for c in configs:
        row = {}
        for f in METADATA_FIELDS:
            v = c.get(f, "")
            if f == "validation_messages" and isinstance(v, list):
                v = " | ".join(str(x) for x in v)
            row[f] = v
        rows.append(row)
    return rows


def export_metadata_csv(configs):
    rows = metadata_rows(configs)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=METADATA_FIELDS)
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def export_metadata_json(configs):
    return json.dumps(metadata_rows(configs), indent=2, ensure_ascii=False).encode("utf-8")


def generate_daily_report(config, db, extra=None):
    today = datetime.now().strftime("%Y-%m-%d")
    destination = Path(config.paths.reports_dir) / f"daily-{today}.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    stats = db.stats()
    runs = db.list_runs(limit=5)
    lines = [
        f"# OVPN Manager daily report — {today}",
        "",
        f"Generated: {now_iso()}",
        "",
        "## Totals",
        "",
    ]
    for k in ("total", "active", "missing", "superseded", "invalid", "warning",
              "new_last_7d", "duplicates", "duplicate_sightings", "enabled_sources",
              "countries", "unknown_country"):
        lines.append(f"- {k}: {stats.get(k)}")
    lines += ["", f"Last successful update: {stats.get('last_successful_update') or 'never'}", "",
              "## By country", ""]
    for k, v in db.by_country().items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## By provider", ""]
    for k, v in db.by_provider().items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Recent runs", ""]
    for r in runs:
        lines.append(f"- {r['started_at']} [{r['job_type']}] {r['status']} "
                     f"new={r['stats'].get('new', 0)} changed={r['stats'].get('changed', 0)} "
                     f"duplicate={r['stats'].get('duplicate', 0)} missing={r['stats'].get('missing', 0)}")
    if extra:
        lines += ["", "## Cleanup", ""]
        for k, v in extra.items():
            lines.append(f"- {k}: {v}")
    lines += ["", "Note: metadata only. No configuration contents, keys, or credentials are included.", ""]
    destination.write_text("\n".join(lines), encoding="utf-8")
    return destination


def daily_cleanup(config, db):
    """Database backup is done by the collector; here: integrity, pruning, report."""
    stats = {"integrity": db.integrity_check()}
    stats["pruned_logs"] = prune_old_files(config.paths.logs_dir, int(config.get("retention.logs_days", 30)))
    stats["pruned_reports"] = prune_old_files(config.paths.reports_dir, int(config.get("retention.reports_days", 90)))
    stats["pruned_backups"] = prune_backups(config.paths.backups_dir, int(config.get("retention.db_backups", 10)))
    report = generate_daily_report(config, db, extra=stats)
    stats["report"] = str(report)
    log.info("Daily cleanup: %s", stats)
    return stats
