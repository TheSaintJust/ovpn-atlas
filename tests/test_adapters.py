import base64
import io
import json
import zipfile

from conftest import VALID_CFG
from app import source_manager
from app.source_manager import HttpClient
from tests.test_sources import FakeResp, FakeSession


def _http(handler):
    return HttpClient(session=FakeSession(handler), sleep=lambda s: None)


def _vpngate_payload():
    b64 = base64.b64encode(VALID_CFG.encode()).decode()
    header = "#HostName,IP,Score,Ping,Speed,CountryLong,CountryShort,NumVpnSessions,Uptime,TotalUsers,TotalTraffic,LogType,Operator,Message,OpenVPN_ConfigData_Base64"
    row = f"public-vpn-1,192.0.2.1,100,12,9999,Japan,JP,1,1,1,1,2weeks,Operator One,msg,{b64}"
    return ("*vpn_servers\n" + header + "\n" + row + "\n*").encode()


def test_vpngate_adapter_parses_and_downloads(project):
    http = _http(lambda u, h, n: FakeResp(200, _vpngate_payload(), {"ETag": '"vg1"'}))
    adapter = source_manager.load_adapter(
        {"name": "VPNGate", "source_key": "vpngate", "type": "vpngate", "enabled": True},
        http, project.paths.root)
    result = adapter.fetch_entries({}, force=False)
    assert len(result.entries) == 1 and result.etag == '"vg1"'
    e = result.entries[0]
    assert e.identity == "public-vpn-1" and e.country_code == "JP"
    assert e.country_name == "Japan" and e.provider == "Operator One" and e.ping == 12
    assert e.content_sha256  # precomputed for incremental skip
    data = adapter.download(e).data.decode()
    assert "203.0.113.10" in data
    # conditional re-list -> 304
    http2 = _http(lambda u, h, n: FakeResp(304))
    adapter2 = source_manager.load_adapter(
        {"name": "VPNGate", "source_key": "vpngate", "type": "vpngate", "enabled": True},
        http2, project.paths.root)
    again = adapter2.fetch_entries({"etag": '"vg1"'})
    assert again.not_modified is True


def test_direct_zip_bundle_skips_unsafe_members(project):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("good.ovpn", VALID_CFG)
        zf.writestr("notes.txt", "ignore me")
        zf.writestr("../evil.ovpn", VALID_CFG)
        zf.writestr("sub/nested.ovpn", VALID_CFG.replace("1194", "1195"))
    payload = buf.getvalue()
    http = _http(lambda u, h, n: FakeResp(200, payload))
    adapter = source_manager.load_adapter(
        {"name": "Bundle", "source_key": "bundle", "type": "direct_url",
         "url": "https://example.com/configs.zip", "enabled": True},
        http, project.paths.root, limits={"max_zip_mb": 50, "max_zip_entries": 5000})
    result = adapter.fetch_entries({})
    identities = sorted(e.identity for e in result.entries)
    assert identities == ["configs!good.ovpn", "configs!sub/nested.ovpn"]
    assert any("unsafe" in w for w in result.warnings)
    member = next(e for e in result.entries if e.filename == "nested.ovpn")
    assert b"1195" in adapter.download(member).data


def test_direct_single_conditional_304(project):
    state = {"etag_sent": False}

    def handler(url, headers, n):
        if headers.get("If-None-Match") == '"one"':
            return FakeResp(304)
        return FakeResp(200, VALID_CFG.encode(), {"ETag": '"one"'})

    adapter = source_manager.load_adapter(
        {"name": "One", "source_key": "one", "type": "direct_url",
         "url": "https://example.com/one.ovpn", "enabled": True},
        _http(handler), project.paths.root)
    entries = adapter.fetch_entries({}).entries
    assert len(entries) == 1
    assert adapter.download(entries[0], {"etag": '"one"'}) is None


def test_github_adapter_tree_parsing(project):
    tree = {"tree": [
        {"path": "configs/us1.ovpn", "type": "blob"},
        {"path": "README.md", "type": "blob"},
        {"path": "configs", "type": "tree"},
    ]}

    def handler(url, headers, n):
        if "api.github.com" in url:
            return FakeResp(200, json.dumps(tree).encode(), {"ETag": '"gh1"'})
        return FakeResp(200, VALID_CFG.encode())

    adapter = source_manager.load_adapter(
        {"name": "GH", "source_key": "gh", "type": "github_repo", "repo": "owner/repo",
         "branch": "main", "enabled": True},
        _http(handler), project.paths.root)
    result = adapter.fetch_entries({})
    assert [e.identity for e in result.entries] == ["configs/us1.ovpn"]
    assert "raw.githubusercontent.com/owner/repo/main/configs/us1.ovpn" in result.entries[0].download_ref["url"]
    assert adapter.download(result.entries[0]).data == VALID_CFG.encode()
