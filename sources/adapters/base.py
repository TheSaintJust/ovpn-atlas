"""Shared adapter interface. Adapters list entries and download bytes;
they never validate, hash, file, or delete anything (collector's job)."""
from dataclasses import dataclass, field


@dataclass
class Entry:
    identity: str                 # stable per-source id, e.g. HostName or repo path
    filename: str
    country_code: str = ""
    country_name: str = ""
    provider: str = ""
    ping: int = 0
    speed: int = 0
    content_sha256: str = ""      # known upfront only for inline-list sources (VPNGate)
    download_ref: dict = field(default_factory=dict)


@dataclass
class DownloadResult:
    data: bytes = None            # None means server said 304 Not Modified
    etag: str = ""
    last_modified: str = ""


@dataclass
class FetchResult:
    entries: list = field(default_factory=list)
    not_modified: bool = False
    etag: str = ""
    last_modified: str = ""
    warnings: list = field(default_factory=list)


class AdapterError(RuntimeError):
    pass


class BaseAdapter:
    type_name = "base"
    respect_robots_default = False

    def __init__(self, source_cfg, http, root, limits=None):
        self.cfg = source_cfg or {}
        self.http = http
        self.root = root
        self.limits = limits or {}
        self.source_key = self.cfg.get("source_key") or self.cfg.get("name") or self.type_name

    def fetch_entries(self, manifest=None, force=False):
        raise NotImplementedError

    def download(self, entry, manifest_entry=None):
        raise NotImplementedError

    def check(self, manifest=None):
        """Lightweight health check: list entries without downloading files."""
        result = self.fetch_entries(manifest or {}, force=True)
        return {"ok": True, "entries": len(result.entries),
                "not_modified": result.not_modified, "warnings": result.warnings}

    def _robots_ok(self, url):
        if not self.cfg.get("respect_robots", self.respect_robots_default):
            return True
        return self.http.robots_allowed(url, user_agent="OVPN-Manager")
