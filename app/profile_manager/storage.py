"""Archive/library file storage (extracted from collector, TD-02).

Archive files are immutable and hash-named; library files are never
overwritten with different content. Behaviour is identical to the
collector's original inline helpers (covered by the collector tests).
"""
from pathlib import Path

from app.categorizer import sanitize_component
from app.deduplicator import archive_filename, collision_safe_name, sha256_file


class ArchiveStore:
    def __init__(self, paths):
        self.root = Path(paths.root)
        self.archive_dir = Path(paths.archive_dir)
        self.configurations_dir = Path(paths.configurations_dir)

    @staticmethod
    def _store_bytes(target: Path, data: bytes):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)

    def store_archive(self, source_key, filename, data, sha):
        directory = self.archive_dir / sanitize_component(source_key, "source")
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / archive_filename(filename, sha)
        if target.exists():
            if sha256_file(target) == sha:
                return target.relative_to(self.root).as_posix()
            target = directory / f"{target.stem}.{sha[:16]}.ovpn"
            if target.exists() and sha256_file(target) == sha:
                return target.relative_to(self.root).as_posix()
        self._store_bytes(target, data)
        return target.relative_to(self.root).as_posix()

    def store_library(self, category, data, sha):
        target = self.configurations_dir / category.library_relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if sha256_file(target) == sha:
                return target.relative_to(self.root).as_posix()
            name = collision_safe_name(target.name, sha, lambda n: (target.parent / n).exists())
            target = target.parent / name
            if target.exists() and sha256_file(target) == sha:
                return target.relative_to(self.root).as_posix()
        self._store_bytes(target, data)
        return target.relative_to(self.root).as_posix()
