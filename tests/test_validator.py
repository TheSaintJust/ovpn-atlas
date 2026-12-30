from conftest import VALID_CFG
from app.validator import validate_bytes, validate_text


def test_valid_config():
    r = validate_text(VALID_CFG, "good.ovpn")
    assert r.status == "valid", r.messages
    assert r.parsed["remotes"] == [{"host": "203.0.113.10", "port": "1194"}]
    assert r.parsed["proto"] == "udp"


def test_missing_remote_invalid():
    r = validate_text("client\ndev tun\n", "x.ovpn")
    assert r.status == "invalid" and any("remote" in e for e in r.errors)


def test_bad_extension_invalid():
    r = validate_text(VALID_CFG, "good.txt")
    assert r.status == "invalid"


def test_unclosed_block_invalid():
    r = validate_text(VALID_CFG + "\n<key>\nnever closed\n", "x.ovpn")
    assert r.status == "invalid" and any("Unclosed" in e for e in r.errors)


def test_external_ref_warning():
    cfg = VALID_CFG.replace("<cert>\n-----BEGIN CERTIFICATE-----\nFAKECERTDATA\n-----END CERTIFICATE-----\n</cert>\n",
                            "ca ca.crt\ncert client.crt\n")
    r = validate_text(cfg, "x.ovpn", sibling_files=set())
    assert r.status == "warning"
    assert any("ca.crt" in w for w in r.warnings)
    # with siblings present, no such warning
    r2 = validate_text(cfg, "x.ovpn", sibling_files={"ca.crt", "client.crt"})
    assert "ca.crt" not in " ".join(r2.warnings)


def test_script_directive_warning():
    r = validate_text(VALID_CFG + "\nup /tmp/evil.sh\n", "x.ovpn")
    assert r.status == "warning" and any("up" in w for w in r.warnings)


def test_empty_and_binary_invalid():
    assert validate_bytes(b"", "x.ovpn").status == "invalid"
    assert validate_bytes(b"\x00\x01\x02", "x.ovpn").status == "invalid"
