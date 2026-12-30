"""Direct downloadable .ovpn file or ZIP bundle from a single URL.

Used for 'direct bundle' sources and, via provider_download, for official
provider config download links that a provider publishes without login.
Nothing behind authentication is ever fetched.
"""
import io
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from adapters.base import AdapterError, BaseAdapter, DownloadResult, Entry, FetchResult


def _is_zip(url, cfg):
    if cfg.get("bundle") is not None:
        return bool(cfg["bundle"])
    return urlparse(url).path.lower().endswith(".zip")


def _safe_member(name):
    """Reject absolute/traversal zip members. Returns safe relative name or ''."""
    p = Path(name)
    if p.is_absolute() or ".." in p.parts:
        return ""
    return p.as_posix()


class DirectUrlAdapter(BaseAdapter):
    type_name = "direct_url"
    respect_robots_default = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._zip_data = None
        self._zip_members = {}

    def _url(self):
        url = (self.cfg.get("url") or "").strip()
        if not url:
            raise AdapterError("Source has no URL configured")
        if not url.lower().startswith("https://"):
            raise AdapterError(f"Refusing non-HTTPS source URL: {url}")
        return url

    def fetch_entries(self, manifest=None, force=False):
        manifest = manifest or {}
        url = self._url()
        if not self._robots_ok(url):
            raise AdapterError(f"robots.txt disallows fetching {url}")
        if _is_zip(url, self.cfg):
            return self._fetch_zip(url, manifest, force)
        filename = self.cfg.get("entry_name") or Path(unquote(urlparse(url).path)).name or "config.ovpn"
        entry = Entry(
            identity=filename, filename=filename,
            country_code=self.cfg.get("country_code", ""),
            country_name=self.cfg.get("country_name", ""),
            provider=self.cfg.get("provider", ""),
            download_ref={"url": url})
        return FetchResult(entries=[entry])

    def _fetch_zip(self, url, manifest, force):
        headers = {}
        if not force:
            if manifest.get("etag"):
                headers["If-None-Match"] = manifest["etag"]
            if manifest.get("last_modified"):
                headers["If-Modified-Since"] = manifest["last_modified"]
        result = self.http.get(url, headers=headers)
        if result.status == 304:
            return FetchResult(not_modified=True, etag=result.etag, last_modified=result.last_modified)
        if result.status != 200 or not result.content:
            raise AdapterError(f"Bundle download failed: HTTP {result.status}")
        max_zip = int(self.limits.get("max_zip_mb") or 50) * 1024 * 1024
        if len(result.content) > max_zip:
            raise AdapterError(f"Bundle exceeds size limit ({len(result.content)} > {max_zip} bytes)")
        max_entries = int(self.limits.get("max_zip_entries") or 5000)
        try:
            zf = zipfile.ZipFile(io.BytesIO(result.content))
        except Exception as e:
            raise AdapterError(f"Downloaded bundle is not a readable ZIP: {e}")
        names = zf.namelist()
        if len(names) > max_entries:
            raise AdapterError(f"Bundle has too many entries ({len(names)} > {max_entries})")
        bundle_name = Path(unquote(urlparse(url).path)).stem or "bundle"
        entries, warnings = [], []
        self._zip_data = result.content
        self._zip_members = {}
        for name in names:
            safe = _safe_member(name)
            if not safe:
                warnings.append(f"Skipped unsafe ZIP entry: {name}")
                continue
            if not safe.lower().endswith(".ovpn"):
                continue
            self._zip_members[safe] = name
            entries.append(Entry(
                identity=f"{bundle_name}!{safe}",
                filename=Path(safe).name,
                country_code=self.cfg.get("country_code", ""),
                country_name=self.cfg.get("country_name", ""),
                provider=self.cfg.get("provider", ""),
                download_ref={"zip_member": safe}))
        return FetchResult(entries=entries, etag=result.etag,
                           last_modified=result.last_modified, warnings=warnings)

    def download(self, entry, manifest_entry=None):
        url = entry.download_ref.get("url")
        if url:
            if not self._robots_ok(url):
                raise AdapterError(f"robots.txt disallows fetching {url}")
            headers = {}
            if manifest_entry and manifest_entry.get("etag"):
                headers["If-None-Match"] = manifest_entry["etag"]
            result = self.http.get(url, headers=headers)
            if result.status == 304:
                return None  # collector treats as unchanged
            if result.status != 200 or result.content is None:
                raise AdapterError(f"Download failed: HTTP {result.status}")
            return DownloadResult(data=result.content, etag=result.etag, last_modified=result.last_modified)
        member = entry.download_ref.get("zip_member")
        if member and self._zip_data is not None:
            zf = zipfile.ZipFile(io.BytesIO(self._zip_data))
            return DownloadResult(data=zf.read(self._zip_members.get(member, member)))
        raise AdapterError(f"Entry has no downloadable reference: {entry.identity}")
