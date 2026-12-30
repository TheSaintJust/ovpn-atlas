"""GitHub repository adapter for repositories of authorized .ovpn files.

Uses the public GitHub API (trees endpoint + raw downloads). No token is
required for public repos; if the user sets a GITHUB_TOKEN environment
variable it is sent as a bearer token and never stored in sources.json.
"""
import os
from urllib.parse import quote

from adapters.base import AdapterError, BaseAdapter, DownloadResult, Entry, FetchResult

API = "https://api.github.com"


class GithubRepoAdapter(BaseAdapter):
    type_name = "github_repo"

    def _repo(self):
        repo = (self.cfg.get("repo") or "").strip().strip("/")
        if not repo or repo.count("/") != 1:
            raise AdapterError(f"Invalid GitHub repo (expected owner/name): {repo!r}")
        return repo

    def _headers(self):
        h = {"Accept": "application/vnd.github+json", "User-Agent": "OVPN-Manager"}
        token = os.environ.get("GITHUB_TOKEN", "")
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def fetch_entries(self, manifest=None, force=False):
        manifest = manifest or {}
        repo = self._repo()
        branch = self.cfg.get("branch") or "HEAD"
        prefix = (self.cfg.get("path_prefix") or "").strip("/")
        url = f"{API}/repos/{repo}/git/trees/{quote(branch, safe='')}?recursive=1"
        headers = self._headers()
        if not force:
            if manifest.get("etag"):
                headers["If-None-Match"] = manifest["etag"]
            if manifest.get("last_modified"):
                headers["If-Modified-Since"] = manifest["last_modified"]
        result = self.http.get(url, headers=headers)
        if result.status == 304:
            return FetchResult(not_modified=True, etag=result.etag, last_modified=result.last_modified)
        if result.status == 403 and "rate limit" in (result.content or b"").decode("utf-8", "ignore").lower():
            raise AdapterError("GitHub API rate limit reached (unauthenticated: 60/hour). "
                               "Set a GITHUB_TOKEN environment variable to raise it.")
        if result.status != 200 or not result.content:
            raise AdapterError(f"GitHub tree request failed: HTTP {result.status}")
        import json as _json
        try:
            tree = _json.loads(result.content.decode("utf-8"))["tree"]
        except Exception as e:
            raise AdapterError(f"Unreadable GitHub tree response: {e}")
        warnings = []
        entries = []
        for item in tree:
            path = item.get("path", "")
            if item.get("type") != "blob" or not path.lower().endswith(".ovpn"):
                continue
            if prefix and not path.startswith(prefix):
                continue
            raw_url = (f"https://raw.githubusercontent.com/{repo}/{branch}/"
                       + quote(path))
            entries.append(Entry(
                identity=path, filename=path.split("/")[-1],
                country_code=self.cfg.get("country_code", ""),
                country_name=self.cfg.get("country_name", ""),
                provider=self.cfg.get("provider", ""),
                download_ref={"url": raw_url, "siblings_hint": path}))
        return FetchResult(entries=entries, etag=result.etag,
                           last_modified=result.last_modified, warnings=warnings)

    def download(self, entry, manifest_entry=None):
        url = entry.download_ref.get("url", "")
        if not url:
            raise AdapterError(f"GitHub entry has no URL: {entry.identity}")
        headers = self._headers()
        if manifest_entry and manifest_entry.get("etag"):
            headers["If-None-Match"] = manifest_entry["etag"]
        result = self.http.get(url, headers=headers)
        if result.status == 304:
            return None
        if result.status != 200 or result.content is None:
            raise AdapterError(f"GitHub raw download failed: HTTP {result.status}")
        return DownloadResult(data=result.content, etag=result.etag, last_modified=result.last_modified)
