"""Project paths and settings for OVPN Manager.

All runtime state lives under the project root (default: the folder this
code lives in, normally D:\\OVPN-Manager). Tests can point Config at a
temporary root, or set the OVPN_MANAGER_ROOT environment variable.
"""
import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def resolve_root(explicit=None):
    if explicit:
        return Path(explicit)
    env = os.environ.get("OVPN_MANAGER_ROOT")
    return Path(env) if env else PROJECT_ROOT


DEFAULT_SETTINGS = {
    "schedule": {
        "incremental_interval_hours": 6,
        "daily_time": "03:00",
        "weekly_day": "SUN",
        "weekly_time": "04:00",
        "in_app_auto_update": True,
    },
    "retention": {"db_backups": 10, "logs_days": 30, "reports_days": 90},
    "http": {"timeout_sec": 30, "max_retries": 3, "backoff_base_sec": 1.0},
    "safety": {"max_file_mb": 2, "max_zip_mb": 50, "max_zip_entries": 5000},
    "dashboard": {"page_title": "OVPN Manager", "page_size": 50},
    "export": {"default_folder": "exports"},
    "profiles": {"max_age_days": 0},
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class ProjectPaths:
    def __init__(self, root):
        self.root = Path(root)
        self.app_dir = self.root / "app"
        self.config_dir = self.root / "config"
        self.settings_file = self.config_dir / "settings.json"
        self.sources_file = self.root / "sources" / "sources.json"
        self.adapters_dir = self.root / "sources" / "adapters"
        self.database_dir = self.root / "database"
        self.db_file = self.database_dir / "ovpn.db"
        self.configurations_dir = self.database_dir / "configurations"
        self.metadata_dir = self.database_dir / "metadata"
        self.manifests_dir = self.metadata_dir / "manifests"
        self.backups_dir = self.database_dir / "backups"
        self.archive_dir = self.root / "archive"
        self.logs_dir = self.root / "logs"
        self.reports_dir = self.root / "reports"
        self.scripts_dir = self.root / "scripts"
        self.lock_file = self.database_dir / "collector.lock"

    def ensure_dirs(self):
        for d in (self.config_dir, self.database_dir, self.configurations_dir,
                  self.metadata_dir, self.manifests_dir, self.backups_dir,
                  self.archive_dir, self.logs_dir, self.reports_dir,
                  self.sources_file.parent, self.adapters_dir, self.scripts_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self


class Config:
    def __init__(self, root=None):
        self.paths = ProjectPaths(resolve_root(root))
        self.paths.ensure_dirs()
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        if self.paths.settings_file.exists():
            try:
                loaded = json.loads(self.paths.settings_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data = _deep_merge(self.data, loaded)
            except Exception:
                pass
        else:
            self.save()

    def get(self, dotted, default=None):
        cur = self.data
        for part in str(dotted).split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, dotted, value):
        parts = str(dotted).split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value

    def save(self):
        self.paths.config_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.paths.settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.paths.settings_file)

    def export_default_dir(self):
        raw = self.get("export.default_folder", "exports") or "exports"
        p = Path(raw)
        return p if p.is_absolute() else self.paths.root / p
