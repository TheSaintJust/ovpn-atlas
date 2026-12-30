from conftest import VALID_CFG, write_source_files
from app.collector import CollectionEngine
from app.core.models import PolicyDecision
from app.core.service_registry import create_services
from app.database import Database
from app.source_manager import load_sources, save_sources


def _services_with(project, files):
    sources, _ = load_sources(project.paths)
    save_sources(project.paths, [s for s in sources if s["source_key"] != "vpngate"])
    write_source_files(project, files)
    db = Database(project.paths.db_file)
    CollectionEngine(project, db).collect()
    return create_services(project, db)


def test_policy_decisions(project):
    svc = _services_with(project, {
        "good.ovpn": VALID_CFG,
        "auth.ovpn": VALID_CFG + "\nauth-user-pass\n",
        "ext.ovpn": VALID_CFG.replace(
            "<cert>\n-----BEGIN CERTIFICATE-----\nFAKECERTDATA\n-----END CERTIFICATE-----\n</cert>\n",
            "ca ca.crt\n"),
    })
    db = svc.db
    rows, _ = db.search_configs()
    by_name = {r["filename"]: svc.profiles.get(r["id"]) for r in rows}

    good = by_name["good.ovpn"]
    assert svc.security.inspect(good, VALID_CFG.encode()).decision is PolicyDecision.ALLOW

    auth = by_name["auth.ovpn"]
    r = svc.security.inspect(auth, (VALID_CFG + "\nauth-user-pass\n").encode())
    assert r.decision is PolicyDecision.WARN and any("auth-user-pass" in x for x in r.reasons)

    ext = by_name["ext.ovpn"]
    r2 = svc.security.inspect(ext, (VALID_CFG.replace(
        "<cert>\n-----BEGIN CERTIFICATE-----\nFAKECERTDATA\n-----END CERTIFICATE-----\n</cert>\n",
        "ca ca.crt\n")).encode())
    assert r2.decision is PolicyDecision.WARN and any("ca.crt" in x for x in r2.reasons)

    # invalid syntax blocks outright
    r3 = svc.security.inspect(good, b"client\ndev tun\n")
    assert r3.decision is PolicyDecision.BLOCK
    svc.close()
