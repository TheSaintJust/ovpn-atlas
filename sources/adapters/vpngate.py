"""VPNGate public server list (https://www.vpngate.net/api/iphone/).

No account, no login, no credentials. The whole list arrives in one
response containing base64 configs, so 'download' is just decoding.
"""
import base64
import csv
import io

from adapters.base import AdapterError, BaseAdapter, DownloadResult, Entry, FetchResult
from app.deduplicator import sha256_bytes

DEFAULT_URL = "https://www.vpngate.net/api/iphone/"


def parse_vpngate_text(text):
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("*")]
    if not lines:
        return []
    header = lines[0].lstrip("#").strip()
    reader = csv.DictReader(io.StringIO("\n".join([header] + lines[1:])))
    rows = []
    for row in reader:
        try:
            b64 = (row.get("OpenVPN_ConfigData_Base64") or "").strip()
            if not b64:
                continue
            cfg = base64.b64decode(b64).decode("utf-8", "ignore")
            if "remote " not in cfg or ("client" not in cfg and "dev tun" not in cfg):
                continue

            def _int(k):
                try:
                    return int(float(row.get(k) or 0))
                except Exception:
                    return 0

            code = (row.get("CountryShort") or "").strip().upper()
            rows.append({
                "identity": row.get("HostName") or row.get("IP") or "vpngate-server",
                "filename": f"{row.get('HostName') or 'vpngate'}.ovpn",
                "country_code": code,
                "country_name": (row.get("CountryLong") or "").strip(),
                "provider": (row.get("Operator") or "VPNGate").strip(),
                "ping": _int("Ping"),
                "speed": _int("Speed"),
                "config": cfg,
            })
        except Exception:
            continue
    return rows


class VpngateAdapter(BaseAdapter):
    type_name = "vpngate"

    def fetch_entries(self, manifest=None, force=False):
        manifest = manifest or {}
        url = self.cfg.get("url") or DEFAULT_URL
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
            raise AdapterError(f"VPNGate list request failed: HTTP {result.status}")
        text = result.content.decode("utf-8", "ignore")
        entries = []
        for r in parse_vpngate_text(text):
            data = r["config"].encode("utf-8")
            entries.append(Entry(
                identity=r["identity"], filename=r["filename"],
                country_code=r["country_code"], country_name=r["country_name"],
                provider=r["provider"], ping=r["ping"], speed=r["speed"],
                content_sha256=sha256_bytes(data),
                download_ref={"config_text": r["config"]}))
        return FetchResult(entries=entries, etag=result.etag, last_modified=result.last_modified)

    def download(self, entry, manifest_entry=None):
        text = entry.download_ref.get("config_text", "")
        return DownloadResult(data=text.encode("utf-8"))
