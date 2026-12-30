"""Local directory adapter: scans a folder the user points to.

Files are only ever read (copied by the collector) — never moved,
modified, or deleted.
"""
from pathlib import Path

from adapters.base import AdapterError, BaseAdapter, DownloadResult, Entry, FetchResult


class LocalDirectoryAdapter(BaseAdapter):
    type_name = "local_directory"

    def _folder(self):
        raw = self.cfg.get("path") or ""
        p = Path(raw)
        return p if p.is_absolute() else (self.root / p)

    def fetch_entries(self, manifest=None, force=False):
        folder = self._folder()
        if not folder.exists():
            return FetchResult(entries=[], warnings=[f"Local folder does not exist yet: {folder}"])
        if not folder.is_dir():
            raise AdapterError(f"Local source path is not a folder: {folder}")
        recursive = bool(self.cfg.get("recursive", True))
        pattern = "**/*.ovpn" if recursive else "*.ovpn"
        provider = self.cfg.get("provider") or folder.name
        entries = []
        for p in sorted(folder.glob(pattern)):
            if p.is_file():
                entries.append(Entry(
                    identity=p.relative_to(folder).as_posix(),
                    filename=p.name,
                    country_code=self.cfg.get("country_code", ""),
                    country_name=self.cfg.get("country_name", ""),
                    provider=provider,
                    download_ref={"path": str(p),
                                  "siblings": sorted(x.name for x in p.parent.iterdir() if x.is_file())}))
        return FetchResult(entries=entries)

    def download(self, entry, manifest_entry=None):
        path = Path(entry.download_ref.get("path", ""))
        if not path.is_file():
            raise AdapterError(f"Local file disappeared before download: {path}")
        return DownloadResult(data=path.read_bytes())
