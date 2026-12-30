"""SHA256 hashing and duplicate handling. Never overwrites existing files."""
import hashlib
import re
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path, chunk_size=1024 * 256) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def is_duplicate(sha256: str, existing_hashes) -> bool:
    return sha256 in set(existing_hashes or [])


def archive_filename(original_name: str, sha256: str) -> str:
    """Collision-proof archive name: <name>.<sha8>.ovpn"""
    p = Path(original_name or "config.ovpn")
    stem = p.stem or "config"
    return f"{stem}.{sha256[:8]}.ovpn"


def collision_safe_name(filename: str, sha256: str, exists) -> str:
    """Return filename if free, else filename with hash suffix appended.

    `exists(name)` is a predicate on candidate file names in the target dir.
    An existing file is never reused for different content by this helper;
    callers that already know content matches a file should skip copying.
    """
    if not exists(filename):
        return filename
    p = Path(filename)
    return f"{p.stem}.{sha256[:8]}{p.suffix or '.ovpn'}"


def safe_stem(name: str) -> str:
    stem = Path(name or "config").stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-.")
    return stem or "config"
