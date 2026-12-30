import pytest

from conftest import VALID_CFG, write_source_files
from app.collector import CollectionEngine
from app.core.exceptions import ProfileNotFound
from app.core.models import ConnectionOutcome, PolicyDecision, ProfileState, TrustTier
from app.core.service_registry import create_services
from app.database import Database
from app.source_manager import load_sources, save_sources


EXEC_CFG = VALID_CFG + "\nup /tmp/evil.sh\n"


def _collected_services(project, files):
    sources, _ = load_sources(project.paths)
    save_sources(project.paths, [s for s in sources if s["source_key"] != "vpngate"])
    write_source_files(project, files)
    db = Database(project.paths.db_file)
    CollectionEngine(project, db).collect()
    return db, create_services(project, db)


def test_lifecycle_and_eligibility(project):
    db, svc = _collected_services(project, {
        "good.ovpn": VALID_CFG,
        "bad.ovpn": "client\ndev tun\n",
    })
    rows, _ = db.search_configs()
    by_name = {r["filename"]: r["id"] for r in rows}
    good = svc.profiles.get(by_name["good.ovpn"])
    bad = svc.profiles.get(by_name["bad.ovpn"])
    assert good.lifecycle is ProfileState.VALIDATED
    assert bad.lifecycle is ProfileState.DOWNLOADED

    report = svc.profiles.evaluate_eligibility(good.config_id, svc.security)
    assert report.decision is PolicyDecision.ALLOW
    assert svc.profiles.get(good.config_id).lifecycle is ProfileState.ELIGIBLE

    report_bad = svc.profiles.evaluate_eligibility(bad.config_id, svc.security)
    assert report_bad.decision is PolicyDecision.BLOCK
    assert svc.profiles.get(bad.config_id).lifecycle is ProfileState.DOWNLOADED
    svc.close()


def test_exec_directive_requires_sha_bound_confirmation(project):
    db, svc = _collected_services(project, {"evil.ovpn": EXEC_CFG})
    rows, _ = db.search_configs()
    cid = rows[0]["id"]
    report = svc.profiles.evaluate_eligibility(cid, svc.security)
    assert report.decision is PolicyDecision.BLOCK
    svc.profiles.confirm_warning(cid, note="test confirmation")
    report2 = svc.profiles.evaluate_eligibility(cid, svc.security)
    assert report2.decision is PolicyDecision.ALLOW
    assert svc.profiles.get(cid).lifecycle is ProfileState.ELIGIBLE
    svc.close()


def test_trust_outcomes_and_missing_file(project):
    db, svc = _collected_services(project, {"good.ovpn": VALID_CFG})
    rows, _ = db.search_configs()
    cid = rows[0]["id"]
    svc.profiles.set_trust(cid, TrustTier.USER_TRUSTED)
    assert svc.profiles.get(cid).trust is TrustTier.USER_TRUSTED

    svc.profiles.record_connection_outcome(cid, ConnectionOutcome.FAILED, error="timeout")
    svc.profiles.record_connection_outcome(cid, ConnectionOutcome.CONNECTED, external_ip="203.0.113.5")
    after = svc.profiles.get(cid)
    assert after.connection_failures == 1 and after.connection_successes == 1
    assert after.last_connection_at and after.lifecycle is ProfileState.ELIGIBLE
    history = svc.profiles.connection_history(cid)
    assert len(history) == 2 and history[0]["outcome"] == "connected"

    with pytest.raises(ProfileNotFound):
        svc.profiles.current_file(999999)
    svc.close()


def test_expiry_blocks_eligibility(project):
    db, svc = _collected_services(project, {"good.ovpn": VALID_CFG})
    rows, _ = db.search_configs()
    cid = rows[0]["id"]
    project.set("profiles.max_age_days", 1)
    db.conn.execute("UPDATE configurations SET last_seen_at='2020-01-01T00:00:00Z' WHERE id=?", (cid,))
    db.conn.commit()
    report = svc.profiles.evaluate_eligibility(cid, svc.security)
    assert report.decision is PolicyDecision.BLOCK
    assert any("expired" in r.lower() for r in report.reasons)
    svc.close()
