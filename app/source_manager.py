"""Source configuration (sources/sources.json) and HTTP plumbing.

Sources are plain JSON so they can be edited by hand or from the
dashboard. No credentials are ever stored here; a GitHub token, if the
user wants one, comes from the GITHUB_TOKEN environment variable only.
"""
import importlib
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import requests

ADAPTER_TYPES = {
    "vpngate": ("vpngate", "VpngateAdapter"),
    "local_directory": ("local_directory", "LocalDirectoryAdapter"),
    "direct_url": ("direct_url", "DirectUrlAdapter"),
    "provider_download": ("provider_download", "ProviderDownloadAdapter"),
    "github_repo": ("github_repo", "GithubRepoAdapter"),
}


class SourceConfigError(ValueError):
    pass


class HttpError(RuntimeError):
    pass


@dataclass
class HttpResult:
    status: int = 0
    content: bytes = None
    etag: str = ""
    last_modified: str = ""
    headers: dict = field(default_factory=dict)
    error: str = ""


class HttpClient:
    def __init__(self, timeout_sec=30, max_retries=3, backoff_base_sec=1.0, session=None, sleep=time.sleep):
        self.timeout = timeout_sec
        self.max_retries = max_retries
        self.backoff_base = backoff_base_sec
        self.session = session or requests.Session()
        try:
            self.session.headers.setdefault("User-Agent", "OVPN-Manager/1.0")
        except Exception:
            pass  # test doubles may not expose .headers
        self._sleep = sleep
        self._robots_cache = {}

    def get(self, url, headers=None, timeout=None):
        """GET with exponential-backoff retries on network errors, 429 and 5xx."""
        hdrs = dict(headers or {})
        last_error = ""
        result = HttpResult()
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.get(url, headers=hdrs, timeout=timeout or self.timeout)
            except Exception as e:
                last_error = str(e)
                if attempt < self.max_retries:
                    self._sleep(min(60, self.backoff_base * (2 ** attempt)))
                    continue
                result.error = last_error
                return result
            result = HttpResult(
                status=resp.status_code, content=resp.content,
                etag=resp.headers.get("ETag", ""), last_modified=resp.headers.get("Last-Modified", ""),
                headers=dict(resp.headers))
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                retry_after = resp.headers.get("Retry-After", "")
                try:
                    wait = min(60, float(retry_after))
                except Exception:
                    wait = min(60, self.backoff_base * (2 ** attempt))
                self._sleep(wait)
                continue
            return result
        result.error = last_error
        return result

    def robots_allowed(self, url, user_agent="OVPN-Manager"):
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            disallows = []
            try:
                resp = self.session.get(f"{origin}/robots.txt", timeout=min(10, self.timeout))
                text = resp.text if resp.status_code == 200 else ""
                current_agents, in_star = [], False
                for line in text.splitlines():
                    line = line.split("#")[0].strip()
                    if not line:
                        continue
                    if ":" not in line:
                        continue
                    key, val = [p.strip() for p in line.split(":", 1)]
                    if key.lower() == "user-agent":
                        if current_agents and not in_star:
                            break
                        in_star = val == "*"
                        current_agents.append(val.lower())
                    elif key.lower() == "disallow" and in_star and val:
                        disallows.append(val)
            except Exception:
                disallows = []
            self._robots_cache[origin] = disallows
        path = parsed.path or "/"
        return not any(path.startswith(d) for d in self._robots_cache[origin])


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-") or "source"


def normalize_source(cfg):
    cfg = dict(cfg or {})
    cfg["name"] = str(cfg.get("name") or cfg.get("source_key") or "Unnamed source").strip()
    cfg["source_key"] = str(cfg.get("source_key") or _slug(cfg["name"])).strip()
    cfg["type"] = str(cfg.get("type") or "").strip()
    cfg["enabled"] = bool(cfg.get("enabled", True))
    return cfg


def validate_source(cfg):
    cfg = normalize_source(cfg)
    errors = []
    if not cfg["name"]:
        errors.append("Source needs a name")
    if cfg["type"] not in ADAPTER_TYPES:
        errors.append(f"Unknown source type '{cfg['type']}' (expected one of {sorted(ADAPTER_TYPES)})")
        return errors
    if cfg["type"] in ("direct_url", "provider_download"):
        url = str(cfg.get("url") or "")
        if not url.lower().startswith("https://"):
            errors.append("Direct/provider sources need an https:// URL")
        if cfg["type"] == "provider_download" and not cfg.get("provider"):
            errors.append("Provider downloads need a 'provider' label")
    if cfg["type"] == "local_directory" and not str(cfg.get("path") or "").strip():
        errors.append("Local directory sources need a 'path'")
    if cfg["type"] == "github_repo":
        repo = str(cfg.get("repo") or "").strip().strip("/")
        if repo.count("/") != 1:
            errors.append("GitHub sources need 'repo' as owner/name")
    if cfg["type"] == "vpngate" and cfg.get("url") and not str(cfg["url"]).lower().startswith("https://"):
        errors.append("VPNGate URL must be https://")
    return errors


def default_sources(cfg=None):
    return [
        normalize_source({
            "name": "VPNGate public list", "source_key": "vpngate", "type": "vpngate",
            "url": "https://www.vpngate.net/api/iphone/", "enabled": True,
        }),
        normalize_source({
            "name": "Local import folder", "source_key": "local-import",
            "type": "local_directory", "path": "import_local", "enabled": True,
        }),
    ]


def load_sources(paths):
    """Returns (sources, problems). Invalid entries are skipped with a problem note."""
    f = Path(paths.sources_file)
    if not f.exists():
        sources = default_sources()
        save_sources(paths, sources)
        return sources, []
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
    except Exception as e:
        return [], [f"sources.json is unreadable: {e}"]
    entries = raw.get("sources") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return [], ["sources.json must contain a list under 'sources'"]
    sources, problems = [], []
    seen = set()
    for entry in entries:
        cfg = normalize_source(entry if isinstance(entry, dict) else {})
        errs = validate_source(cfg)
        if errs:
            problems.append(f"Skipped source '{cfg.get('name', '?')}': {'; '.join(errs)}")
            continue
        if cfg["source_key"] in seen:
            problems.append(f"Skipped duplicate source_key '{cfg['source_key']}'")
            continue
        seen.add(cfg["source_key"])
        sources.append(cfg)
    return sources, problems


def save_sources(paths, sources):
    clean = []
    for s in sources:
        cfg = normalize_source(s)
        errs = validate_source(cfg)
        if errs:
            raise SourceConfigError(f"Invalid source '{cfg.get('name')}': {'; '.join(errs)}")
        clean.append(cfg)
    f = Path(paths.sources_file)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sources": clean}, indent=2), encoding="utf-8")
    tmp.replace(f)
    return clean


def upsert_source_list(sources, cfg):
    cfg = normalize_source(cfg)
    out = [s for s in sources if normalize_source(s)["source_key"] != cfg["source_key"]]
    out.append(cfg)
    return out


def remove_source_list(sources, source_key):
    return [s for s in sources if normalize_source(s)["source_key"] != source_key]


def load_adapter(source_cfg, http, root, limits=None):
    cfg = normalize_source(source_cfg)
    type_name = cfg["type"]
    if type_name not in ADAPTER_TYPES:
        raise SourceConfigError(f"No adapter for source type '{type_name}'")
    module_name, class_name = ADAPTER_TYPES[type_name]
    sources_dir = str(Path(root) / "sources")
    if sources_dir not in sys.path:
        sys.path.insert(0, sources_dir)
    mod = importlib.import_module(f"adapters.{module_name}")
    cls = getattr(mod, class_name)
    return cls(cfg, http, Path(root), limits=limits or {})
