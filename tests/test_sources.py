import json

from app import source_manager
from app.source_manager import HttpClient, load_sources, save_sources, upsert_source_list, validate_source


class FakeResp:
    def __init__(self, status_code=200, content=b"", headers=None, text=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}
        self.text = text if text is not None else content.decode("utf-8", "ignore")


class FakeSession:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append(url)
        return self.handler(url, headers or {}, len(self.calls))


def test_http_retry_with_backoff():
    delays = []

    def handler(url, headers, n):
        if n < 3:
            return FakeResp(503, b"busy")
        return FakeResp(200, b"ok", {"ETag": '"v1"'})

    client = HttpClient(max_retries=3, backoff_base_sec=0.5, session=FakeSession(handler),
                        sleep=lambda s: delays.append(s))
    r = client.get("https://example.com/x.ovpn")
    assert r.status == 200 and r.content == b"ok" and r.etag == '"v1"'
    assert delays == [0.5, 1.0]


def test_http_conditional_304_passthrough():
    client = HttpClient(session=FakeSession(lambda u, h, n: FakeResp(304)),
                        sleep=lambda s: None)
    r = client.get("https://example.com/x", headers={"If-None-Match": '"v1"'})
    assert r.status == 304


def test_robots_disallow_parsing():
    robots = "User-agent: *\nDisallow: /private/\nAllow: /public/\n"
    client = HttpClient(session=FakeSession(lambda u, h, n: FakeResp(200, robots.encode(), text=robots)),
                        sleep=lambda s: None)
    assert client.robots_allowed("https://example.com/private/x.ovpn") is False
    assert client.robots_allowed("https://example.com/public/x.ovpn") is True


def test_sources_json_roundtrip_and_toggle(project):
    sources, problems = load_sources(project.paths)
    assert problems == [] and any(s["source_key"] == "vpngate" for s in sources)
    sources = upsert_source_list(sources, {"name": "My GitHub", "type": "github_repo",
                                           "repo": "someone/configs", "enabled": True})
    save_sources(project.paths, sources)
    loaded, problems = load_sources(project.paths)
    assert problems == []
    gh = next(s for s in loaded if s["name"] == "My GitHub")
    assert gh["type"] == "github_repo" and gh["enabled"] is True
    raw = json.loads(project.paths.sources_file.read_text(encoding="utf-8"))
    assert "sources" in raw


def test_validate_source_rejects_bad_configs():
    assert validate_source({"name": "X", "type": "direct_url", "url": "http://insecure/x.ovpn"})
    assert validate_source({"name": "X", "type": "github_repo", "repo": "noslash"})
    assert validate_source({"name": "X", "type": "nope"})
    assert validate_source({"name": "P", "type": "provider_download", "url": "https://p.example/x.zip"})  # no provider label
    assert validate_source({"name": "OK", "type": "local_directory", "path": "import_local"}) == []
