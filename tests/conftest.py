import shutil
import sys
from pathlib import Path

import pytest

REAL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REAL_ROOT))

from app.config import Config  # noqa: E402


@pytest.fixture()
def project(tmp_path):
    """An isolated OVPN Manager project root with real adapter code copied in."""
    root = tmp_path / "OVPN-Manager"
    adapters_dst = root / "sources" / "adapters"
    adapters_dst.mkdir(parents=True)
    for f in (REAL_ROOT / "sources" / "adapters").glob("*.py"):
        shutil.copy(f, adapters_dst / f.name)
    return Config(root=root)


VALID_CFG = """client
dev tun
proto udp
remote 203.0.113.10 1194
resolv-retry infinite
nobind
<cert>
-----BEGIN CERTIFICATE-----
FAKECERTDATA
-----END CERTIFICATE-----
</cert>
"""


def write_source_files(cfg, files, folder="import_local"):
    """files: {relative_name: bytes|str}. Returns {rel: sha256_before}."""
    import hashlib
    base = cfg.paths.root / folder
    hashes = {}
    for rel, content in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8") if isinstance(content, str) else content
        p.write_bytes(data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    return hashes
